"""Import verified member A ZIPs, or redraw figures from committed summaries.

python code/summarize_v2_results.py --import-zips SWEEP.zip MESH25.zip MESH50.zip MESH100.zip
python code/summarize_v2_results.py
No FEMM solve is performed. ZIPs remain external to the repository.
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

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]
REVISION = "em-v2-peak-full-turns"
MMFS = (25, 50, 100, 200, 400, 600, 800, 1500)


def write_csv(path, rows):
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def read_case(z, prefix, mmf, mesh):
    meta = json.loads(z.read(prefix + "design.json"))
    d = {r["quantity"]: r["value"] for r in csv.DictReader(
        io.StringIO(z.read(prefix + "diagnostics.csv").decode("utf-8-sig")))}
    if meta["model_revision"] != REVISION or meta["mesh_level"] != mesh or d["mesh_level"] != mesh:
        raise ValueError("revision or mesh mismatch")
    if d["sample_id"] != meta["sample_id"]:
        raise ValueError("sample ID mismatch")
    n = meta["design"]["turns"]
    for actual, expected in [(meta["design"]["mmf_rms"], mmf),
        (d["specified_mmf_rms_Aturn"], mmf), (d["turns_each_cross_section"], n),
        (d["circuit_current_peak_A"], math.sqrt(2) * mmf / n),
        (d["primary_left_current_abs"], math.sqrt(2) * mmf / n),
        (d["primary_right_current_abs"], math.sqrt(2) * mmf / n),
        (d["solver_frequency_hz"], 50)]:
        if not math.isclose(float(actual), expected, rel_tol=1e-7, abs_tol=1e-10):
            raise ValueError("excitation mismatch")
    result = next(csv.DictReader(io.StringIO(z.read(prefix + "fem_results.csv").decode("utf-8-sig"))))
    for result_key, diag_key in [("B_max", "B_max_T"), ("P_cu", "P_cu_W")]:
        if not math.isclose(float(result[result_key]), float(d[diag_key]), rel_tol=1e-9):
            raise ValueError("CSV and diagnostics disagree")
    if any(not math.isnan(float(d[k])) for k in ("P_hyst_W", "P_eddy_W", "P_total_W")) or float(d["valid"]) != 0:
        raise ValueError("unexpected calibrated loss state")
    lines = z.read(prefix + "model.ans").decode(errors="replace").splitlines()
    i = lines.index("[Solution]")
    nodes = int(lines[i+1])
    elements = int(lines[i+2+nodes])
    values = {k: float(d[k]) for k in ("B_max_T", "B_rms_T", "P_cu_W", "core_volume_m3")}
    if any(not math.isfinite(v) or v <= 0 for v in values.values()):
        raise ValueError("nonpositive or nonfinite result")
    return {"mmf_rms_Aturn": mmf, "mesh": mesh, "nodes": nodes, "elements": elements,
            **values, "valid": 0}, meta["design"]


def import_sources(paths):
    sweep = []
    mesh_rows = []
    provenance = []
    for idx, path in enumerate(paths):
        path = Path(path)
        with ZipFile(path) as z:
            roots = {n.split("/")[0] for n in z.namelist() if "/" in n}
            if len(roots) != 1:
                raise ValueError("expected one root directory per ZIP")
            base = roots.pop() + "/"
            provenance.append({"filename": path.name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                               "root": base})
            if idx == 0:
                for mmf in MMFS:
                    row, _ = read_case(z, base + f"M{mmf:04d}/", mmf, "coarse")
                    sweep.append(row)
            else:
                mmf = (25, 50, 100)[idx-1]
                designs = []
                cases = []
                for mesh in ("coarse", "medium", "fine"):
                    row, design = read_case(z, base + mesh + "/S001/", mmf, mesh)
                    cases.append(row)
                    designs.append(design)
                if not designs[0] == designs[1] == designs[2]:
                    raise ValueError("geometry differs between meshes")
                if not cases[0]["nodes"] < cases[1]["nodes"] < cases[2]["nodes"]:
                    raise ValueError("meshes did not refine")
                for row in cases:
                    for key in ("B_max_T", "B_rms_T"):
                        row[key + "_error_pct"] = 100 * abs(row[key] - cases[2][key]) / abs(cases[2][key])
                original = next(r for r in sweep if r["mmf_rms_Aturn"] == mmf)
                if not math.isclose(original["B_max_T"], cases[0]["B_max_T"], rel_tol=1e-9):
                    raise ValueError("sweep and mesh coarse results disagree")
                mesh_rows.extend(cases)
    write_csv(ROOT / "data/mmf_sweep_v2_checked.csv", sweep)
    write_csv(ROOT / "data/mesh_v2_checked.csv", mesh_rows)
    (ROOT / "data/v2_result_sources.json").write_text(json.dumps({"model_revision": REVISION,
        "sources": provenance, "loss_status": "uncalibrated", "working_point": "not_selected",
        "error_reference": "abs(Q_mesh-Q_fine)/abs(Q_fine)*100"}, indent=2), encoding="utf-8")


def plot():
    with (ROOT / "data/mmf_sweep_v2_checked.csv").open() as f:
        sweep = list(csv.DictReader(f))
    with (ROOT / "data/mesh_v2_checked.csv").open() as f:
        mesh = list(csv.DictReader(f))
    plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False})
    fig, axes = plt.subplots(1, 2, figsize=(9, 3.5), layout="constrained")
    x = [float(r["mmf_rms_Aturn"]) for r in sweep]
    for ax in axes:
        ax.plot(x, [float(r["B_max_T"]) for r in sweep], "o-", label="Maximum phasor magnitude")
        ax.plot(x, [float(r["B_rms_T"]) for r in sweep], "s-", label="Spatial RMS of phasor magnitudes")
        ax.set(xlabel="Specified RMS MMF (A turn)", ylabel="Flux density (T)")
        ax.grid(alpha=.2)
    axes[0].set_title("Corrected model: coarse-mesh sweep")
    axes[1].set(xlim=(20, 105), title="Low-MMF detail")
    axes[0].legend(fontsize=8, loc="lower right")
    fig.savefig(ROOT / "figures/fig_03_08_mmf_sweep_v2.png", dpi=220)
    plt.close(fig)
    fig, axes = plt.subplots(1, 2, figsize=(9, 3.4), layout="constrained")
    medium = [r for r in mesh if r["mesh"] == "medium"]
    x = [str(r["mmf_rms_Aturn"]) for r in medium]
    for ax, key, title in zip(axes, ["B_max_T", "B_rms_T"], ["Maximum phasor magnitude", "Spatial RMS of phasor magnitudes"]):
        y = [float(r[key + "_error_pct"]) for r in medium]
        ax.bar(x, y, color="#32658a", width=.55)
        ax.axhline(3, color="#a44832", linestyle="--", label="3% comparison criterion")
        for i, value in enumerate(y):
            ax.text(i, value + .07, f"{value:.3f}%", ha="center", fontsize=9)
        ax.set(xlabel="Specified RMS MMF (A turn)", ylabel="Difference from fine mesh (%)",
               title=title, ylim=(0, 3.55))
        ax.grid(axis="y", alpha=.2)
    axes[0].legend(fontsize=8, loc="upper left")
    fig.savefig(ROOT / "figures/fig_03_09_mesh_v2.png", dpi=220)
    plt.close(fig)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--import-zips", nargs=4, metavar=("SWEEP", "MESH25", "MESH50", "MESH100"))
    args = p.parse_args()
    if args.import_zips:
        import_sources(args.import_zips)
    plot()
