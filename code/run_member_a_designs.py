"""Prepare or solve five isolated course-benchmark designs with field exports.

python code/run_member_a_designs.py --prepare-only
python code/run_member_a_designs.py --run
"""
from __future__ import annotations
import argparse
import csv
import hashlib
import json
import math
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from build_femm_model import MODEL_REVISION
from em_model import TransformerDesign
from run_batch import build_command, read_csv, write_results

ROOT = Path(__file__).resolve().parents[1]


def validate_input(config, samples):
    if config["model_revision"] != MODEL_REVISION:
        raise ValueError("unsupported model revision")
    if config["frequency_Hz"] != 50 or config["stack_depth_m"] != .12:
        raise ValueError("solver defaults do not match the requested benchmark")
    if config["mesh"] != "medium" or config["secondary_current_ratio"] != 0:
        raise ValueError("this entry point requires medium mesh and an open secondary")
    if config["thermal_feedback_enabled"] or config["core_loss_calibration"] is not None:
        raise ValueError("thermal feedback/calibrated core loss needs a separate workflow")
    ids = [s["sample_id"] for s in samples]
    if len(set(ids)) != len(ids) or ids != config["sample_ids"]:
        raise ValueError("sample IDs/order differ from the frozen benchmark")
    for s in samples:
        d = TransformerDesign(core_w=float(s["core_w"]), window_h=float(s["window_h"]),
            turns=int(s["turns"]), wire_r=float(s["wire_r"]), h_conv=float(s["h_conv"]),
            mmf_rms=config["mmf_rms_Aturn"])
        d.validate()
        if not math.isclose(d.core_h, float(s["core_h"]), rel_tol=1e-9):
            raise ValueError(f"{s['sample_id']}: core_h is inconsistent with derived geometry")


def check_solved(case, sample, config):
    meta = json.loads((case/"design.json").read_text(encoding="utf-8"))
    d = {r["quantity"]: r["value"] for r in read_csv(case/"diagnostics.csv")}
    if meta["model_revision"] != MODEL_REVISION or meta["sample_id"] != sample["sample_id"] or d["sample_id"] != sample["sample_id"]:
        raise ValueError("source revision/sample mismatch")
    if meta["mesh_level"] != config["mesh"] or d["mesh_level"] != config["mesh"]:
        raise ValueError("mesh mismatch")
    for k in ("core_w", "window_h", "turns", "wire_r", "h_conv"):
        if not math.isclose(meta["design"][k], float(sample[k]), rel_tol=1e-9):
            raise ValueError("design mismatch: " + k)
    mmf, n = config["mmf_rms_Aturn"], float(sample["turns"])
    for key, target in {"specified_mmf_rms_Aturn": mmf, "turns_each_cross_section": n,
        "circuit_current_peak_A": math.sqrt(2)*mmf/n,
        "primary_left_current_abs": math.sqrt(2)*mmf/n,
        "primary_right_current_abs": math.sqrt(2)*mmf/n,
        "solver_frequency_hz": config["frequency_Hz"]}.items():
        if not math.isclose(float(d[key]), target, rel_tol=1e-7, abs_tol=1e-10):
            raise ValueError("excitation mismatch: " + key)
    values = {k: float(d[k]) for k in ("B_max_T", "B_rms_T", "P_cu_W", "core_volume_m3")}
    if any(not math.isfinite(v) or v <= 0 for v in values.values()):
        raise ValueError("nonfinite or nonpositive results")
    if values["B_rms_T"] > values["B_max_T"] * (1+1e-7):
        raise ValueError("spatial RMS exceeds maximum")
    if float(d["valid"]) != 0 or any(not math.isnan(float(d[k])) for k in ("P_hyst_W", "P_eddy_W", "P_total_W")):
        raise ValueError("unexpected loss-calibration state")
    rows = read_csv(case/"fem_results.csv")
    if len(rows) != 1 or rows[0]["sample_id"] != sample["sample_id"]:
        raise ValueError("invalid result row")
    row = rows[0]
    for result_key, diag_key in (("B_max", "B_max_T"), ("P_cu", "P_cu_W")):
        if not math.isclose(float(row[result_key]), values[diag_key], rel_tol=1e-9):
            raise ValueError("result and diagnostics differ")
    if row["T_max"] or row["T_avg"]:
        raise ValueError("unexpected temperature in uncoupled EM results")
    if any(not math.isnan(float(row[k])) for k in ("P_core", "P_eddy", "P_total")) or float(row["valid"]) != 0:
        raise ValueError("result loss state differs from diagnostics")
    # Parse the actual solution header, not just the existence of a file.
    lines = (case/"model.ans").read_text(errors="replace").splitlines()
    i = lines.index("[Solution]"); nodes = int(lines[i+1]); elements = int(lines[i+2+nodes])
    if nodes <= 0 or elements <= 0:
        raise ValueError("empty FEMM solution")
    for name in ("fields.csv", "mesh_nodes.csv", "mesh_elements.csv"):
        with (case/"export"/name).open(encoding="utf-8-sig") as f:
            reader = csv.reader(f)
            next(reader); next(reader)  # Require a header and at least one data row.
    return row, dict(sample_id=sample["sample_id"], **values, nodes=nodes, elements=elements,
                     status="solved_fields_exported_loss_uncalibrated")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--run", action="store_true"); mode.add_argument("--prepare-only", action="store_true")
    p.add_argument("--config", type=Path, default=ROOT/"data/benchmark_conditions.json")
    p.add_argument("--outdir", type=Path)
    a = p.parse_args()
    config_bytes = a.config.read_bytes(); config = json.loads(config_bytes)
    sample_path = ROOT/config["samples_file"]; samples = read_csv(sample_path)
    validate_input(config, samples)
    if a.run:
        if sys.platform != "win32": p.error("actual FEMM solve requires Windows")
        try: import win32com.client  # noqa: F401
        except ImportError: p.error("install dependencies with python -m pip install -r requirements.txt")
    out = (a.outdir or ROOT/"results/member_a_designs_50"/datetime.now().strftime("%Y%m%d_%H%M%S_%f")).resolve()
    out.mkdir(parents=True, exist_ok=False)
    (out/"benchmark_conditions.json").write_bytes(config_bytes)
    (out/"design_samples.csv").write_bytes(sample_path.read_bytes())
    status = dict(benchmark_id=config["benchmark_id"], model_revision=MODEL_REVISION,
        config_sha256=hashlib.sha256(config_bytes).hexdigest(), samples_sha256=hashlib.sha256(sample_path.read_bytes()).hexdigest(),
        mode="solve" if a.run else "prepare_only", completed_cases=[], overall="in_progress",
        core_loss_calibrated=False, thermal_solved=False)
    report = out/"run_status.json"
    def save(): report.write_text(json.dumps(status, indent=2), encoding="utf-8")
    save(); result_rows=[]; summary=[]
    print("Output:", out, flush=True)
    for index, sample in enumerate(samples, 1):
        sid = sample["sample_id"]
        command = build_command(sample, ROOT/"code/build_femm_model.py", out, config["mesh"], None, True, mmf=config["mmf_rms_Aturn"])
        if not a.run: command.remove("--run")
        print(f"[{index}/{len(samples)}] {sid}: {'solving and exporting fields' if a.run else 'preparing only'}", flush=True)
        try:
            with (out/(sid+".log")).open("w", encoding="utf-8") as log:
                subprocess.run(command, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, check=True)
            if a.run:
                row, stats = check_solved(out/sid, sample, config)
                result_rows.append(row); summary.append(stats)
                write_results(out/"fem_results.csv", result_rows)
            status["completed_cases"].append(sid); save()
        except (OSError, ValueError, KeyError, StopIteration, subprocess.CalledProcessError) as exc:
            status.update(overall="failed", failed_case=sid, error=str(exc)); save()
            print(f"FAILED: {sid}. Read {out/(sid+'.log')} and {report}", file=sys.stderr)
            return 1
    if a.run:
        with (out/"diagnostics_summary.csv").open("w", newline="", encoding="utf-8") as f:
            w=csv.DictWriter(f, fieldnames=list(summary[0])); w.writeheader(); w.writerows(summary)
    status["overall"] = "solved_fields_exported_loss_uncalibrated" if a.run else "prepared_not_solved"
    save(); print("Finished:", status["overall"])
    print("Share this complete run directory. No rated-output, calibrated core loss or temperature result is claimed.")
    return 0


if __name__ == "__main__": raise SystemExit(main())
