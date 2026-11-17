"""Run an isolated corrected MMF sweep; never treat generated Lua as a solve."""
from __future__ import annotations

import argparse
import csv
import json
import math
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from build_femm_model import MODEL_REVISION

ROOT = Path(__file__).resolve().parents[1]
MMFS = (25, 50, 100, 200, 400, 600, 800, 1500)


def check_case(case: Path, mmf: float) -> dict:
    """Reject absent solves, legacy metadata, or inconsistent excitation."""
    meta = json.loads((case / "design.json").read_text(encoding="utf-8"))
    if meta.get("model_revision") != MODEL_REVISION:
        raise ValueError("model revision does not match corrected solver")
    with (case / "diagnostics.csv").open(newline="", encoding="utf-8-sig") as f:
        d = {r["quantity"]: r["value"] for r in csv.DictReader(f)}
    sample_id = f"M{int(mmf):04d}"
    if meta["sample_id"] != sample_id or d["sample_id"] != sample_id:
        raise ValueError("sample ID mismatch")
    if meta["mesh_level"] != "coarse" or d["mesh_level"] != "coarse":
        raise ValueError("sweep requires coarse mesh")
    n = meta["design"]["turns"]
    expected = {
        "specified_mmf_rms_Aturn": mmf,
        "circuit_current_peak_A": math.sqrt(2) * mmf / n,
        "turns_each_cross_section": n,
        "solver_frequency_hz": meta["design"]["frequency"],
    }
    if not math.isclose(meta["design"]["mmf_rms"], mmf, rel_tol=1e-7):
        raise ValueError("metadata MMF mismatch")
    for key, value in expected.items():
        if not math.isclose(float(d[key]), value, rel_tol=1e-7, abs_tol=1e-9):
            raise ValueError(f"excitation mismatch: {key}")
    values = {k: float(d[k]) for k in ("B_max_T", "B_rms_T", "P_cu_W", "core_volume_m3")}
    if any(not math.isfinite(v) or v <= 0 for v in values.values()):
        raise ValueError("field/copper/volume diagnostics must be finite and positive")
    if values["B_rms_T"] > values["B_max_T"] * (1 + 1e-7):
        raise ValueError("spatial RMS exceeds maximum")
    # This entry point intentionally does not provide a core-loss calibration.
    if float(d["valid"]) != 0 or any(not math.isnan(float(d[k])) for k in
                                              ("P_hyst_W", "P_eddy_W", "P_total_W")):
        raise ValueError("unexpected calibrated-loss state; review configuration")
    return {"sample_id": sample_id, "mmf_rms_Aturn": mmf, **values,
            "status": "solved_excitation_checked_loss_uncalibrated"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--run", action="store_true")
    mode.add_argument("--prepare-only", action="store_true")
    parser.add_argument("--outdir", type=Path)
    args = parser.parse_args()
    if args.run:
        if sys.platform != "win32":
            parser.error("actual solves require Windows with FEMM 4.2 and pywin32")
        try:
            import win32com.client  # noqa: F401
        except ImportError:
            parser.error("pywin32 missing: run python -m pip install -r requirements.txt")
    out = args.outdir or ROOT / "results/member_a_sweeps" / datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    out = out.resolve()
    out.mkdir(parents=True, exist_ok=False)  # Never accept a stale result directory.
    rows = []
    status = {"model_revision": MODEL_REVISION, "mode": "solve" if args.run else "prepare_only",
              "completed_cases": [], "overall": "in_progress"}
    report = out / "run_status.json"
    report.write_text(json.dumps(status, indent=2), encoding="utf-8")
    print(f"Output directory: {out}", flush=True)
    for mmf in MMFS:
        sid = f"M{mmf:04d}"
        command = [sys.executable, str(ROOT / "code/build_femm_model.py"),
                   "--sample-id", sid, "--mmf", str(mmf), "--mesh", "coarse",
                   "--outdir", str(out)]
        if args.run:
            command.append("--run")
        print(f"{sid}: {'solving' if args.run else 'preparing'} ({len(rows)+1}/{len(MMFS)})", flush=True)
        try:
            with (out / f"{sid}.log").open("w", encoding="utf-8") as log:
                subprocess.run(command, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, check=True)
            if args.run:
                row = check_case(out / sid, mmf)
            else:
                row = {"sample_id": sid, "mmf_rms_Aturn": mmf, "status": "prepared_not_solved"}
            rows.append(row)
            status["completed_cases"].append(sid)
        except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as exc:
            status.update(overall="failed", failed_case=sid, error=str(exc))
            report.write_text(json.dumps(status, indent=2), encoding="utf-8")
            print(f"FAILED: {sid}. See {out / (sid + '.log')} and {report}", file=sys.stderr)
            return 1
        report.write_text(json.dumps(status, indent=2), encoding="utf-8")
    with (out / "sweep_summary.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    status["overall"] = "solved_excitation_checked" if args.run else "prepared_not_solved"
    report.write_text(json.dumps(status, indent=2), encoding="utf-8")
    print(f"Finished: {status['overall']}. Share the complete output directory.")
    print("No working point selected; no calibrated core losses or thermal results produced.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
