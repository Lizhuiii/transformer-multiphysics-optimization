#!/usr/bin/env python3
"""Build Member C's 15-point Pareto back-substitution delivery (2026-12-19).

Inputs
------
- C predictions: data/member_c_v1_delivery_20261218/pareto_representative_predictions.csv
- A EM back-substitution: data/member_a_pareto15_delivery_20261218/power_handoff.csv
- B thermal back-substitution: data/member_b_pareto15_v1_delivery/v1_pareto15_summary.csv
- C optimization run summary: data/member_c_v1_delivery_20261218/optimize_summary.json

Outputs
-------
data/member_c_pareto15_backsub_20261219/
    pareto15_truth.csv       merged A/B truth used by optimize.py verify
    backsub_comparison.csv   per-point back-substitution error table (15 rows)
    backsub_report.json      aggregate metrics and efficiency comparison
    dominance_check.json     non-dominance check on actual back-substitution values
    input_consistency.json   ID/power identity checks and input file hashes

The numeric work reuses ``code/optimize.py:verify_backsubstitution`` so the
delivery follows the same metric definitions as the rest of the project.
"""

from __future__ import annotations

import csv
import hashlib
import json
import sys
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[1]
if str(REPO / "code") not in sys.path:
    sys.path.insert(0, str(REPO / "code"))

from optimize import verify_backsubstitution  # noqa: E402

C_DIR = REPO / "data" / "member_c_v1_delivery_20261218"
A_DIR = REPO / "data" / "member_a_pareto15_delivery_20261218"
B_DIR = REPO / "data" / "member_b_pareto15_v1_delivery"
OUT = REPO / "data" / "member_c_pareto15_backsub_20261219"


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def dominates(a: tuple[float, float], b: tuple[float, float]) -> bool:
    """Return True if a Pareto-dominates b (both objectives minimized)."""
    return all(x <= y for x, y in zip(a, b)) and any(x < y for x, y in zip(a, b))


def rankdata(values: list[float]) -> np.ndarray:
    order = np.argsort(np.asarray(values, dtype=float), kind="mergesort")
    ranks = np.empty(len(values), dtype=float)
    ranks[order] = np.arange(1, len(values) + 1, dtype=float)
    return ranks


def spearman(x: list[float], y: list[float]) -> float:
    rx = rankdata(x)
    ry = rankdata(y)
    return float(np.corrcoef(rx, ry)[0, 1])


def main() -> None:
    pred_path = C_DIR / "pareto_representative_predictions.csv"
    a_path = A_DIR / "power_handoff.csv"
    b_path = B_DIR / "v1_pareto15_summary.csv"
    opt_path = C_DIR / "optimize_summary.json"

    preds = read_csv(pred_path)
    a_rows = {r["sample_id"]: r for r in read_csv(a_path)}
    b_rows = {r["sample_id"]: r for r in read_csv(b_path)}
    opt = json.loads(opt_path.read_text(encoding="utf-8"))

    ids = [r["sample_id"] for r in preds]
    if len(ids) != 15 or len(set(ids)) != 15:
        raise SystemExit("Expected 15 unique representative points")
    if set(ids) != set(a_rows) or set(ids) != set(b_rows):
        raise SystemExit("Representative IDs do not match A/B back-substitution tables")

    OUT.mkdir(parents=True, exist_ok=True)

    truth_rows: list[dict[str, str]] = []
    checks = {
        "sample_count": 15,
        "ids_match_across_A_B_C": True,
    }
    max_p_total_ab = 0.0
    max_p_loaded_ab = 0.0
    max_p_total_identity = 0.0
    max_p_loaded_identity = 0.0
    max_p_total_split_identity = 0.0
    max_tmax_identity = 0.0
    max_energy_err = 0.0
    max_linear_res = 0.0

    for row in preds:
        sid = row["sample_id"]
        a = a_rows[sid]
        b = b_rows[sid]

        p_total = float(a["P_total_model_W"])
        p_loaded = float(a["P_loaded_2d_W"])
        p_core = float(a["P_core_model_W"])
        p_cu_full = float(a["P_cu_full_W"])
        p_cu_active = float(a["P_cu_active_W"])
        p_cu_end = float(a["P_cu_end_W"])
        dt_max = float(b["max_rise_K"])

        max_p_total_ab = max(max_p_total_ab, abs(p_total - float(b["P_total_model_W"])))
        max_p_loaded_ab = max(max_p_loaded_ab, abs(p_loaded - float(b["P_loaded_2d_W"])))
        max_p_total_identity = max(max_p_total_identity, abs(p_total - (p_core + p_cu_full)))
        max_p_loaded_identity = max(max_p_loaded_identity, abs(p_loaded - (p_core + p_cu_active)))
        max_p_total_split_identity = max(
            max_p_total_split_identity, abs(p_total - (p_loaded + p_cu_end))
        )
        max_tmax_identity = max(
            max_tmax_identity, abs(float(b["conditional_T_max_C"]) - (20.0 + dt_max))
        )
        max_energy_err = max(max_energy_err, float(b["energy_relative_error"]))
        max_linear_res = max(max_linear_res, float(b["linear_relative_residual"]))

        truth_rows.append(
            {
                "sample_id": sid,
                "valid": "1",
                "P_total": f"{p_total:.12f}",
                "delta_T_max": f"{dt_max:.12f}",
                "P_loaded_2d_W": a["P_loaded_2d_W"],
                "P_core_model_W": a["P_core_model_W"],
                "P_cu_full_W": a["P_cu_full_W"],
                "P_cu_active_W": a["P_cu_active_W"],
                "P_cu_end_W": a["P_cu_end_W"],
                "T_max_cross_section_C": b["conditional_T_max_C"],
                "thermal_acceptance_status": b["acceptance_status"],
                "data_origin": "DECLARED_COURSE_MODEL_ESTIMATE",
                "source": "A EM power_handoff P_total_model_W + B frozen V1 thermal max_rise_K",
            }
        )

    truth_path = OUT / "pareto15_truth.csv"
    with truth_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(truth_rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(truth_rows)

    report = verify_backsubstitution(
        pred_path,
        truth_path,
        ambient_c=20.0,
        outdir=OUT,
        surrogate_opt_time_s=float(opt["elapsed_s"]),
        total_opt_evals=int(opt["evaluations"]),
        single_fem_seconds=120.0,
    )

    checks.update(
        {
            "P_total_max_abs_diff_A_vs_B_W": max_p_total_ab,
            "P_loaded_2d_max_abs_diff_A_vs_B_W": max_p_loaded_ab,
            "P_total_identity_max_abs_residual_W": max_p_total_identity,
            "P_loaded_2d_identity_max_abs_residual_W": max_p_loaded_identity,
            "P_total_equals_loaded_plus_end_max_abs_residual_W": max_p_total_split_identity,
            "T_max_equals_20_plus_rise_max_abs_residual_K": max_tmax_identity,
            "thermal_energy_relative_error_max": max_energy_err,
            "thermal_linear_relative_residual_max": max_linear_res,
            "thermal_acceptance_all_pass": all(
                b_rows[r["sample_id"]]["acceptance_status"] == "PASS" for r in preds
            ),
            "thermal_mesh_criterion_all_pass": all(
                b_rows[r["sample_id"]]["mesh_1pct_criterion_passed"] == "True" for r in preds
            ),
            "inputs_sha256": {
                "predictions": sha256(pred_path),
                "a_power_handoff": sha256(a_path),
                "b_v1_pareto15_summary": sha256(b_path),
                "optimize_summary": sha256(opt_path),
            },
        }
    )
    write_json(OUT / "input_consistency.json", checks)

    # Dominance check on actual back-substitution values among the 15 representatives.
    rows = read_csv(OUT / "backsub_comparison.csv")
    actual = [
        (r["sample_id"], float(r["P_total_true"]), float(r["delta_T_max_true"])) for r in rows
    ]
    actual_by_id = {sid: (p, dt) for sid, p, dt in actual}
    dominated = []
    for sid, p, dt in actual:
        for other_id, op, odt in actual:
            if other_id != sid and dominates((op, odt), (p, dt)):
                dominated.append({"sample_id": sid, "dominated_by": other_id})
                break

    ordered = sorted(actual, key=lambda t: t[0])
    p_true = [t[1] for t in ordered]
    dt_true = [t[2] for t in ordered]
    pred_by_id = {r["sample_id"]: r for r in rows}
    p_pred = [float(pred_by_id[t[0]]["P_total_pred"]) for t in ordered]
    dt_pred = [float(pred_by_id[t[0]]["delta_T_max_pred"]) for t in ordered]

    dominance = {
        "checked_points": 15,
        "objective_definition": "minimize (P_total_true [W], delta_T_max_true [K])",
        "non_dominated_after_backsub": 15 - len(dominated),
        "dominated_points": dominated,
        "ordering_preserved": {
            "P_total_true_strictly_increasing_by_sample_id": all(
                p_true[i] < p_true[i + 1] for i in range(len(p_true) - 1)
            ),
            "delta_T_max_true_strictly_decreasing_by_sample_id": all(
                dt_true[i] > dt_true[i + 1] for i in range(len(dt_true) - 1)
            ),
        },
        "spearman_rank_prediction_vs_actual": {
            "P_total": spearman(p_pred, p_true),
            "delta_T_max": spearman(dt_pred, dt_true),
        },
        "note": (
            "Dominance is checked only among the 15 representative points on their actual "
            "back-substitution objectives. Comparisons across different h_conv scenarios are "
            "not valid dominance tests (the 114-sample training pool varies h_conv)."
        ),
    }
    write_json(OUT / "dominance_check.json", dominance)

    print("Delivered to:", OUT)
    for name in sorted(p.name for p in OUT.iterdir()):
        print(" -", name)
    print(json.dumps(report["metrics"], ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
