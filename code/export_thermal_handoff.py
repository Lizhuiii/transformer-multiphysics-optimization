"""Export a copper-only thermal interface from one verified mesh-check ZIP.

Example: python code/export_thermal_handoff.py --zip mesh_check_50.zip --outdir data/thermal_handoff_50
This does not solve a temperature field or fill missing iron losses.
"""
from __future__ import annotations
import argparse
import csv
import hashlib
import io
import json
import math
from pathlib import Path
from zipfile import ZipFile

REVISION = "em-v2-peak-full-turns"
REGIONS = ("primary_left", "primary_right", "secondary_left", "secondary_right")


def copper_regions(geometry, depth, p_cu):
    if not math.isfinite(depth) or depth <= 0 or not math.isfinite(p_cu) or p_cu < 0:
        raise ValueError("depth and copper power must be valid")
    rows = []
    for name in REGIONS:
        x0, y0, x1, y1 = geometry["winding_regions"][name]
        volume = (x1-x0) * (y1-y0) * depth
        if not math.isfinite(volume) or volume <= 0:
            raise ValueError("invalid winding block volume")
        power = p_cu / 4
        rows.append(dict(region=name, x_min_m=x0, y_min_m=y0, x_max_m=x1,
                         y_max_m=y1, depth_m=depth, region_volume_m3=volume,
                         allocated_power_W=power, q_W_m3=power / volume,
                         distribution="uniform_over_homogenized_winding_block"))
    recovered = math.fsum(r["q_W_m3"] * r["region_volume_m3"] for r in rows)
    if not math.isclose(recovered, p_cu, rel_tol=1e-12, abs_tol=1e-14):
        raise ValueError("copper mapping is not power-conservative")
    return rows


def export(zip_path, outdir, mmf=50, mesh="medium"):
    zip_path, outdir = Path(zip_path), Path(outdir)
    with ZipFile(zip_path) as z:
        suffix = f"/{mesh}/S001/design.json"
        matches = [n for n in z.namelist() if n.endswith(suffix)]
        if len(matches) != 1:
            raise ValueError("expected exactly one S001 case for selected mesh")
        prefix = matches[0].removesuffix("design.json")
        meta = json.loads(z.read(prefix + "design.json"))
        diag = {r["quantity"]: r["value"] for r in csv.DictReader(
            io.StringIO(z.read(prefix + "diagnostics.csv").decode("utf-8-sig")))}
        if meta["model_revision"] != REVISION or meta["mesh_level"] != mesh or diag["mesh_level"] != mesh:
            raise ValueError("model revision or mesh mismatch")
        design = meta["design"]
        for actual, expected in [(design["mmf_rms"], mmf),
            (diag["specified_mmf_rms_Aturn"], mmf),
            (diag["turns_each_cross_section"], design["turns"]),
            (diag["circuit_current_peak_A"], math.sqrt(2)*mmf/design["turns"])]:
            if not math.isclose(float(actual), expected, rel_tol=1e-7):
                raise ValueError("excitation mismatch")
        if design["secondary_current_ratio"] != 0:
            raise ValueError("this handoff expects an open secondary EM subproblem")
        if any(not math.isnan(float(diag[k])) for k in ("P_hyst_W", "P_eddy_W", "P_total_W")):
            raise ValueError("calibrated loss requires a different complete-source handoff")
        ans = z.read(prefix + "model.ans").decode(errors="replace").splitlines()
        i = ans.index("[Solution]")
        nodes = int(ans[i+1])
        elements = int(ans[i+2+nodes])
        p_cu = float(diag["P_cu_W"])
        rows = copper_regions(meta["geometry"], design["stack_depth"], p_cu)
    outdir.mkdir(parents=True, exist_ok=False)
    with (outdir/"copper_heat_regions.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader(); w.writerows(rows)
    manifest = {
        "interface_version": "thermal-handoff-v1", "case_id": f"S001_INTERFACE_{mmf:g}_{mesh.upper()}",
        "purpose": "copper_only_mapping_test_not_rated_operation", "model_revision": REVISION,
        "source": {"zip_filename": zip_path.name, "zip_sha256": hashlib.sha256(zip_path.read_bytes()).hexdigest(),
                   "internal_case_path": prefix, "nodes": nodes, "elements": elements},
        "units": {"length": "m", "power": "W", "volume_heat_source": "W/m^3", "volume": "m^3"},
        "design": design, "geometry": meta["geometry"],
        "excitation": {"frequency_Hz": design["frequency"], "mmf_rms_Aturn": mmf,
            "current_rms_A": mmf/design["turns"], "current_peak_A": float(diag["circuit_current_peak_A"]),
            "secondary_EM_current_ratio": 0},
        "field": {"B_max_T": float(diag["B_max_T"]), "B_spatial_rms_T": float(diag["B_rms_T"])},
        "heat_source": {"P_cu_formula_W": p_cu, "P_hyst_W": None, "P_eddy_W": None,
            "P_total_W": None, "core_volume_m3": float(diag["core_volume_m3"]),
            "core_heat_available": False, "complete_transformer_heat_available": False,
            "copper_mapping_integral_W": math.fsum(r["q_W_m3"]*r["region_volume_m3"] for r in rows),
            "copper_mapping_assumption": "two_equal_turn_windings_equal_RMS_load_estimates_split_each_into_two_blocks",
            "volume_basis": "homogenized_winding_blocks_not_bare_copper"},
        "thermal_conditions": {"ambient_temperature_C": None, "material_conductivity_W_mK": None,
            "h_conv_from_design_W_m2K": design["h_conv"], "convection_surfaces": None,
            "copper_resistivity_reference_temperature_C": None, "temperature_feedback_enabled": False},
        "validity": {"EM_loss_complete_flag": int(float(diag["valid"])),
            "mapping_complete": True, "thermal_solved": False, "rated_operation_validated": False},
        "limitations": ["No zero substitution for missing iron losses.",
            "Uniform winding-block source is a homogenized approximation.",
            "Copper length and reference temperature need independent checking.",
            "Magnetic air truncation boundary is not a thermal convection boundary.",
            "This export is not a complete electrical load model or temperature prediction."]}
    (outdir/"thermal_handoff.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    return manifest


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--zip", required=True, type=Path)
    p.add_argument("--outdir", required=True, type=Path)
    p.add_argument("--mmf", type=float, default=50)
    p.add_argument("--mesh", choices=("coarse", "medium", "fine"), default="medium")
    a = p.parse_args()
    m = export(a.zip, a.outdir, a.mmf, a.mesh)
    print("Copper-only interface exported; integral =", m["heat_source"]["copper_mapping_integral_W"], "W")
    print("Missing core heat is null, not zero. No temperature field was solved.")
