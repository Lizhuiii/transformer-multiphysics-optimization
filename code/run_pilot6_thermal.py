"""Run 6-sample pilot coupled core + active-copper thermal solve (no-epsilon frozen grid).

Designed for member A's 6-case pilot package (LHS082, LHS009, LHS086, LHS095,
LHS114, LHS083) containing `em_sources/` and `copper/` subdirectories.
Uses the frozen no-epsilon aligned_axis (no 1e-12 offset), runs 8/4/2 mm meshes,
checks 4/2 mm max-rise delta <= 1%, records output SHA-256 checksums, and keeps
all unvalidated / course-model-estimate flags intact.
"""
import argparse
import csv
import hashlib
import json
import platform
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Patch
import numpy as np
import scipy
from scipy.sparse import coo_matrix
from scipy.sparse.linalg import spsolve


PILOT_SAMPLES = ["LHS082", "LHS009", "LHS086", "LHS095", "LHS114", "LHS083"]
COURSE_MODEL_VERSION = "COURSE_EM_LOSS50_ASSUMED_V1"
ENDTURN_TREATMENT = "excluded_from_2d_cross_section_tracked_separately"


def sha256_file(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_csv(path, rows):
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def inside(x, y, box):
    return (x > box[0]) & (x < box[2]) & (y > box[1]) & (y < box[3])


def aligned_axis(edges, max_step):
    """Frozen protocol no-epsilon grid alignment."""
    edges = np.unique(edges)
    segments = [
        np.linspace(a, b, max(1, int(np.ceil((b - a) / max_step))) + 1)[:-1]
        for a, b in zip(edges, edges[1:])
    ]
    return np.concatenate([*segments, edges[-1:]])


def load_case_inputs(em_json_path, copper_dir, conditions_path):
    em_data = json.loads(em_json_path.read_text(encoding="utf-8"))
    if em_data["interface_version"] != "course-em-core-copper-v1":
        raise ValueError(f"Unsupported interface_version: {em_data['interface_version']}")

    sid = em_data["sample_id"]
    conditions = json.loads(conditions_path.read_text(encoding="utf-8"))

    copper_path = copper_dir / f"{sid}.json"
    extra_hashes = {}
    if copper_path.exists():
        if "copper_original_sha256" in em_data and sha256_file(copper_path) != em_data["copper_original_sha256"]:
            raise ValueError(f"Copper JSON SHA-256 mismatch for {sid}")
        copper_data = json.loads(copper_path.read_text(encoding="utf-8"))
        if "thermal_conditions" in copper_data and "h_conv_scenario_W_m2K" in copper_data["thermal_conditions"]:
            conditions["h_outer_W_m2K"] = copper_data["thermal_conditions"]["h_conv_scenario_W_m2K"]
        elif "design" in copper_data and "h_conv" in copper_data["design"]:
            conditions["h_outer_W_m2K"] = copper_data["design"]["h_conv"]
        else:
            raise FileNotFoundError(f"Missing convection coefficient h in copper JSON for {sid}")
        extra_hashes[f"copper/{copper_path.name}"] = sha256_file(copper_path)
    elif "thermal_conditions" in em_data and "h_conv_scenario_W_m2K" in em_data["thermal_conditions"]:
        conditions["h_outer_W_m2K"] = em_data["thermal_conditions"]["h_conv_scenario_W_m2K"]
    elif "h_conv_W_m2K" in em_data:
        conditions["h_outer_W_m2K"] = em_data["h_conv_W_m2K"]
    else:
        raise FileNotFoundError(f"Missing convection coefficient h for {sid}")

    for key in ("k_core_W_mK", "k_winding_W_mK", "k_window_W_mK", "h_outer_W_m2K"):
        if not np.isfinite(conditions[key]) or conditions[key] <= 0:
            raise ValueError(f"Invalid thermal coefficient: {key}")
    if not np.isfinite(conditions["ambient_C"]):
        raise ValueError("Invalid ambient temperature")
    if conditions["temperature_feedback_enabled"] or conditions["radiation_enabled"]:
        raise ValueError("This solver implements fixed source and convection")
    if conditions["convection_surfaces"] != "four_outer_sides_of_core_rectangle":
        raise ValueError("Unsupported convection surface")
    if conditions["front_back"] != "adiabatic" or conditions["window_model"] != "stationary_conduction":
        raise ValueError("Unsupported thermal model")
    if conditions["thermal_contact"] != "perfect_temperature_and_flux_continuity":
        raise ValueError("Unsupported interface condition")

    core_npz_path = em_json_path.parent / em_data["core_field_file"]
    with np.load(core_npz_path, allow_pickle=False) as z:
        core_fields = {
            "centroid_m": np.array(z["centroid_m"], dtype=float),
            "volume_m3": np.array(z["volume_m3"], dtype=float),
            "allocated_core_power_W": np.array(z["allocated_core_power_W"], dtype=float),
        }

    return em_data, conditions, core_npz_path, extra_hashes, core_fields


def map_core_triangles_to_grid(x, y, window, core_fields):
    nx, ny = len(x) - 1, len(y) - 1
    cx = core_fields["centroid_m"][:, 0]
    cy = core_fields["centroid_m"][:, 1]
    ix = np.clip(np.searchsorted(x, cx, side="right") - 1, 0, nx - 1)
    jy = np.clip(np.searchsorted(y, cy, side="right") - 1, 0, ny - 1)

    in_window = window[jy, ix]
    if np.any(in_window):
        core_j, core_i = np.where(~window)
        for idx in np.flatnonzero(in_window):
            dist2 = (core_i - ix[idx]) ** 2 + (core_j - jy[idx]) ** 2
            nearest = int(np.argmin(dist2))
            jy[idx] = core_j[nearest]
            ix[idx] = core_i[nearest]

    core_heat = np.zeros((ny, nx), dtype=float)
    np.add.at(core_heat, (jy, ix), core_fields["allocated_core_power_W"])
    return core_heat


def solve_coupled(em_data, conditions, core_fields, max_step, core_mode="elemental", endturn_scale=1.0):
    geometry = em_data["geometry"]
    boxes = [
        geometry["core"],
        geometry["left_window"],
        geometry["right_window"],
        *geometry["winding_regions"].values(),
    ]
    x = aligned_axis([v for box in boxes for v in (box[0], box[2])], max_step)
    y = aligned_axis([v for box in boxes for v in (box[1], box[3])], max_step)
    dx, dy = np.diff(x), np.diff(y)
    xx, yy = np.meshgrid((x[:-1] + x[1:]) / 2, (y[:-1] + y[1:]) / 2)
    window = inside(xx, yy, geometry["left_window"]) | inside(xx, yy, geometry["right_window"])
    regions = np.where(window, 1, 0)

    copper_regions = em_data["copper_regions"]
    depth = float(copper_regions[0]["depth_m"])
    volume = dy[:, None] * dx[None, :] * depth

    copper_heat = np.zeros_like(xx)
    occupied = np.zeros_like(xx, dtype=bool)
    for row in copper_regions:
        mask = inside(xx, yy, geometry["winding_regions"][row["region"]])
        if np.any(mask & occupied) or np.any(mask & ~window):
            raise ValueError("Winding overlap or winding outside window")
        occupied |= mask
        regions[mask] = 2 if row["region"].startswith("primary") else 3
        copper_heat[mask] = float(row["q_W_m3"]) * endturn_scale * volume[mask]

    expected_cu = float(em_data["source_accounting"]["P_cu_active_W"]) * endturn_scale
    if not np.isclose(copper_heat.sum(), expected_cu, rtol=1e-10, atol=1e-15):
        raise ValueError("Copper-source integral mismatch")

    expected_core = float(em_data["source_accounting"]["P_core_MODEL_ESTIMATE_W"])
    if core_mode == "elemental":
        core_heat = map_core_triangles_to_grid(x, y, window, core_fields)
    elif core_mode == "uniform":
        core_vol = float(volume[~window].sum())
        core_heat = np.where(~window, (expected_core / core_vol) * volume, 0.0)
    else:
        raise ValueError(f"Unknown core_mode: {core_mode}")

    if not np.isclose(core_heat.sum(), expected_core, rtol=1e-10, atol=1e-15):
        raise ValueError("Core-source integral mismatch")

    heat = core_heat + copper_heat
    winding = occupied
    k = np.where(
        winding,
        conditions["k_winding_W_mK"],
        np.where(window, conditions["k_window_W_mK"], conditions["k_core_W_mK"]),
    )

    nx, ny = len(dx), len(dy)
    rows, cols, entries = [], [], []
    boundary = np.zeros_like(k)
    for j in range(ny):
        for i in range(nx):
            cell = j * nx + i
            diagonal = 0.0
            for di, dj in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                ni, nj = i + di, j + dj
                area = depth * (dy[j] if di else dx[i])
                distance = dx[i] if di else dy[j]
                resistance = distance / (2 * k[j, i])
                if 0 <= ni < nx and 0 <= nj < ny:
                    adjacent = dx[ni] if di else dy[nj]
                    conductance = area / (resistance + adjacent / (2 * k[nj, ni]))
                    rows.append(cell)
                    cols.append(nj * nx + ni)
                    entries.append(-conductance)
                else:
                    conductance = area / (resistance + 1 / conditions["h_outer_W_m2K"])
                    boundary[j, i] += conductance
                diagonal += conductance
            rows.append(cell)
            cols.append(cell)
            entries.append(diagonal)

    matrix = coo_matrix((entries, (rows, cols)), shape=(nx * ny, nx * ny)).tocsc()
    rise = spsolve(matrix, heat.ravel()).reshape(k.shape)
    rejected = float(np.sum(boundary * rise))
    generated = float(heat.sum())
    if not np.isclose(generated, rejected, rtol=1e-8, atol=1e-8):
        raise RuntimeError("Heat generation and rejection do not balance")

    relative_residual = float(
        np.linalg.norm(matrix @ rise.ravel() - heat.ravel()) / np.linalg.norm(heat.ravel())
    )
    if relative_residual > 1e-7:
        raise RuntimeError("Excessive linear residual")

    solid_mask = (~window) | winding
    solid_mean_rise = float(np.average(rise[solid_mask], weights=volume[solid_mask]))
    core_mean_rise = float(np.average(rise[~window], weights=volume[~window]))
    summary = {
        "sample_id": em_data["sample_id"],
        "max_step_mm": max_step * 1000,
        "cells": nx * ny,
        "core_mode": core_mode,
        "endturn_scale": endturn_scale,
        "h_outer_W_m2K": conditions["h_outer_W_m2K"],
        "P_core_loaded_W": float(core_heat.sum()),
        "P_cu_loaded_W": float(copper_heat.sum()),
        "Q_loaded_W": generated,
        "Q_out_W": rejected,
        "energy_relative_error": abs(generated - rejected) / generated,
        "linear_relative_residual": relative_residual,
        "max_rise_K": float(rise.max()),
        "core_max_rise_K": float(rise[~window].max()),
        "core_mean_rise_K": core_mean_rise,
        "solid_mean_rise_K": solid_mean_rise,
        "conditional_T_max_C": float(conditions["ambient_C"] + rise.max()),
        "grid_rounding_mode": "frozen_no_epsilon",
        "course_model_version": COURSE_MODEL_VERSION,
        "data_origin": "DECLARED_COURSE_MODEL_ESTIMATE",
        "endturn_treatment": ENDTURN_TREATMENT,
        "usable_for_physical_temperature_prediction": False,
        "physical_validation_passed": False,
        "complete_training_label_available": False,
    }
    return summary, x, y, rise, regions


def run_case(em_json_path, copper_dir, conditions_path, output_dir, command_str, script_sha):
    em_data, conditions, core_npz_path, extra_hashes, core_fields = load_case_inputs(
        em_json_path, copper_dir, conditions_path
    )
    summaries = []
    for step in (0.008, 0.004, 0.002):
        summary, x, y, rise, regions = solve_coupled(
            em_data, conditions, core_fields, step, core_mode="elemental", endturn_scale=1.0
        )
        summaries.append(summary)

    output_dir.mkdir(parents=True, exist_ok=True)
    write_csv(output_dir / "mesh_and_energy.csv", summaries)
    np.savez_compressed(output_dir / "field.npz", x_m=x, y_m=y, rise_K=rise, region=regions)

    uniform_summary, *_ = solve_coupled(
        em_data, conditions, core_fields, 0.002, core_mode="uniform", endturn_scale=1.0
    )
    write_csv(output_dir / "core_distribution_sensitivity.csv", [summaries[-1], uniform_summary])

    acct = em_data["source_accounting"]
    endturn_factor = acct["P_cu_full_W"] / acct["P_cu_active_W"] if acct["P_cu_active_W"] > 0 else 1.0
    endturn_bound_summary, *_ = solve_coupled(
        em_data, conditions, core_fields, 0.002, core_mode="elemental", endturn_scale=endturn_factor
    )
    write_csv(output_dir / "endturn_sensitivity.csv", [summaries[-1], endturn_bound_summary])

    fig, axes = plt.subplots(1, 2, figsize=(10, 4.5), layout="constrained")
    colors = ["#596c7a", "#e2e8ef", "#a95027", "#dca35e"]
    axes[0].pcolormesh(
        x * 1000, y * 1000, regions,
        cmap=matplotlib.colors.ListedColormap(colors), vmin=-0.5, vmax=3.5,
    )
    axes[0].legend(
        handles=[Patch(color=c, label=lbl) for c, lbl in zip(colors, ["Core", "Window", "Primary", "Secondary"])],
        loc="upper center", bbox_to_anchor=(0.5, -0.17), ncol=2, frameon=False,
    )
    axes[0].set_title("Geometry")
    field = axes[1].pcolormesh(x * 1000, y * 1000, rise, cmap="inferno")
    axes[1].set_title("Core + active copper · COURSE_MODEL_ESTIMATE")
    fig.colorbar(field, ax=axes[1], label="Conditional temperature rise (K)")
    for ax in axes:
        ax.set(xlabel="x (mm)", ylabel="y (mm)", aspect="equal")
    fig.savefig(output_dir / "geometry_and_rise.png", dpi=180)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(6, 3.5), layout="constrained")
    ax.plot([r["max_step_mm"] for r in summaries], [r["max_rise_K"] for r in summaries], "o-")
    ax.set(xlabel="Maximum cell size (mm)", ylabel="Conditional maximum rise (K)")
    ax.set_title(f"{em_data['sample_id']} mesh refinement (COURSE_MODEL_ESTIMATE)")
    ax.invert_xaxis()
    fig.savefig(output_dir / "mesh_refinement.png", dpi=180)
    plt.close(fig)

    fine = summaries[-1]
    delta_pct = 100.0 * abs(summaries[1]["max_rise_K"] - fine["max_rise_K"]) / fine["max_rise_K"]
    mesh_ok = delta_pct <= 1.0
    energy_ok = fine["energy_relative_error"] <= 1e-8
    resid_ok = fine["linear_relative_residual"] <= 1e-7
    accepted = mesh_ok and energy_ok and resid_ok

    output_sha256 = {}
    for fname in (
        "field.npz",
        "mesh_and_energy.csv",
        "core_distribution_sensitivity.csv",
        "endturn_sensitivity.csv",
        "geometry_and_rise.png",
        "mesh_refinement.png",
    ):
        output_sha256[fname] = sha256_file(output_dir / fname)

    manifest = {
        "case_id": em_data["sample_id"],
        "model_revision": em_data["model_revision"],
        "course_model_version": COURSE_MODEL_VERSION,
        "data_origin": "DECLARED_COURSE_MODEL_ESTIMATE",
        "grid_rounding_mode": "frozen_no_epsilon",
        "command": command_str,
        "solver_sha256": script_sha,
        "conditions": conditions,
        "source_accounting": acct,
        "endturn_treatment": {
            "scheme": ENDTURN_TREATMENT,
            "P_cu_end_unmapped_W": acct["P_cu_end_unmapped_W"],
            "note": "End-turn copper loss is outside the 2D planar active cross-section and excluded from the nominal 2D solve; 2D sensitivity scenario recorded in endturn_sensitivity.csv.",
        },
        "checks": {
            "medium_fine_max_rise_delta_pct": delta_pct,
            "mesh_1pct_criterion_passed": mesh_ok,
            "energy_balance_passed": energy_ok,
            "linear_residual_passed": resid_ok,
            "acceptance_status": "PASS" if accepted else "FAIL",
        },
        "thermal_solved": True,
        "usable_for_physical_temperature_prediction": False,
        "physical_validation_passed": False,
        "complete_training_label_available": False,
        "input_sha256": {
            f"em_sources/{em_json_path.name}": sha256_file(em_json_path),
            f"em_sources/{em_data['core_field_file']}": sha256_file(core_npz_path),
            conditions_path.name: sha256_file(conditions_path),
            **extra_hashes,
        },
        "output_sha256": output_sha256,
        "software": {
            "python": platform.python_version(),
            "numpy": np.__version__,
            "scipy": scipy.__version__,
            "matplotlib": matplotlib.__version__,
        },
    }
    (output_dir / "run_manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
        encoding="utf-8",
    )

    fine["medium_fine_max_rise_delta_pct"] = delta_pct
    fine["mesh_1pct_criterion_passed"] = mesh_ok
    fine["acceptance_status"] = "PASS" if accepted else "FAIL"
    fine["failure_reason"] = "" if accepted else (
        f"mesh_delta={delta_pct:.4f}% (<=1%: {mesh_ok}), "
        f"energy_err={fine['energy_relative_error']:.2e}, resid={fine['linear_relative_residual']:.2e}"
    )
    fine["P_cu_end_unmapped_W"] = acct["P_cu_end_unmapped_W"]
    fine["uniform_core_max_rise_K"] = uniform_summary["max_rise_K"]
    fine["endturn_lumped_max_rise_K"] = endturn_bound_summary["max_rise_K"]
    return fine


def main():
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--pilot-dir",
        type=Path,
        required=True,
        help="Path to unzipped pilot package containing em_sources/ and copper/",
    )
    parser.add_argument("--conditions", type=Path, default=root / "data/thermal_test_conditions.json")
    parser.add_argument("--out", type=Path, default=root / "results/thermal_pilot6_model_estimate_v1")
    parser.add_argument("--samples", nargs="+", default=PILOT_SAMPLES)
    args = parser.parse_args()

    em_dir = args.pilot_dir / "em_sources"
    copper_dir = args.pilot_dir / "copper"
    if not em_dir.exists():
        raise FileNotFoundError(f"Missing em_sources directory inside {args.pilot_dir}")

    script_path = Path(__file__).resolve()
    script_sha = sha256_file(script_path)
    command_str = " ".join(sys.argv)

    results = []
    for sid in args.samples:
        em_json = em_dir / f"{sid}_MODEL_ESTIMATE.json"
        try:
            row = run_case(em_json, copper_dir, args.conditions, args.out / sid, command_str, script_sha)
            print(
                f"[PASS] {sid}: max_rise={row['max_rise_K']:.4f} K, T_max={row['conditional_T_max_C']:.4f} C, "
                f"4/2mm_delta={row['medium_fine_max_rise_delta_pct']:.4f}% ({row['acceptance_status']})"
            )
        except Exception as exc:
            row = {
                "sample_id": sid,
                "max_step_mm": 2.0,
                "cells": "",
                "core_mode": "elemental",
                "endturn_scale": 1.0,
                "h_outer_W_m2K": "",
                "P_core_loaded_W": "",
                "P_cu_loaded_W": "",
                "Q_loaded_W": "",
                "Q_out_W": "",
                "energy_relative_error": "",
                "linear_relative_residual": "",
                "max_rise_K": "",
                "core_max_rise_K": "",
                "core_mean_rise_K": "",
                "solid_mean_rise_K": "",
                "conditional_T_max_C": "",
                "grid_rounding_mode": "frozen_no_epsilon",
                "course_model_version": COURSE_MODEL_VERSION,
                "data_origin": "DECLARED_COURSE_MODEL_ESTIMATE",
                "endturn_treatment": ENDTURN_TREATMENT,
                "usable_for_physical_temperature_prediction": False,
                "physical_validation_passed": False,
                "complete_training_label_available": False,
                "medium_fine_max_rise_delta_pct": "",
                "mesh_1pct_criterion_passed": False,
                "acceptance_status": "FAIL",
                "failure_reason": f"{type(exc).__name__}: {exc}",
                "P_cu_end_unmapped_W": "",
                "uniform_core_max_rise_K": "",
                "endturn_lumped_max_rise_K": "",
            }
            print(f"[FAIL] {sid}: {row['failure_reason']}")
        results.append(row)

    args.out.mkdir(parents=True, exist_ok=True)
    write_csv(args.out / "summary.csv", results)

    checksum_lines = [f"{script_sha}  {script_path.name}"]
    for p in sorted(args.out.rglob("*")):
        if p.is_file() and p.name != "output_checksums_sha256.txt":
            checksum_lines.append(f"{sha256_file(p)}  {p.relative_to(args.out).as_posix()}")
    (args.out / "output_checksums_sha256.txt").write_text("\n".join(checksum_lines) + "\n", encoding="utf-8")
    print(f"Summary written to {args.out / 'summary.csv'}")
    print(f"Checksums written to {args.out / 'output_checksums_sha256.txt'}")


if __name__ == "__main__":
    main()