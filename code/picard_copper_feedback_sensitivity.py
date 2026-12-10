"""铜电阻温度反馈的 Picard 敏感性试算（不重跑 FEMM）。

只更新铜损 P_cu(T) = P_cu(20°C) * (1 + alpha * (T_winding - 20))，铁损保持固定。
alpha = 3.93e-3 1/K 为铜的常用温度系数，本轮仅为交接估算的**假定值**，未经 A 确认；
铁损温度修正与热物性温度关系未纳入，因此结果只能作为“电阻温度反馈”敏感性，
不能表述为已完成双向耦合。

取 3 个代表样本（最热、中位、最冷），复用 code/run_pilot6_thermal.py 的单向求解器。

输出：data/member_b_feedback_sensitivity_20261210/picard_copper_only_sensitivity.csv
"""
from pathlib import Path
import csv
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from run_pilot6_thermal import load_case_inputs, solve_coupled  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
BATCH = ROOT / "results/thermal_member_a_batch114_v1"
INPUTS = ROOT / "results/member_a_remaining114_v1"
OUT = ROOT / "data/member_b_feedback_sensitivity_20261210/picard_copper_only_sensitivity.csv"
CONDITIONS = ROOT / "data/thermal_test_conditions.json"

ALPHA_CU_ASSUMED = 3.93e-3
AMBIENT_C = 20.0
TOLERANCE_K = 0.01
MAX_ITER = 6


def winding_mean(rise, region, x, y, depth):
    volume = np.diff(y)[:, None] * np.diff(x)[None, :] * depth
    mask = region >= 2
    return float(np.average(rise[mask], weights=volume[mask]))


def pick_samples():
    with (BATCH / "summary.csv").open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    rises = [(float(r["max_rise_K"]), r["sample_id"]) for r in rows]
    rises.sort()
    median_target = float(np.median([v for v, _ in rises]))
    median_id = min(rises, key=lambda p: abs(p[0] - median_target))[1]
    return [rises[-1][1], median_id, rises[0][1]]


def run_sample(sid):
    em_json = INPUTS / f"em_sources/{sid}_MODEL_ESTIMATE.json"
    em_data, conditions, core_npz, _extra, core_fields = load_case_inputs(
        em_json, INPUTS / "copper", CONDITIONS
    )
    depth = float(em_data["copper_regions"][0]["depth_m"])

    summary0, x, y, rise0, region = solve_coupled(
        em_data, conditions, core_fields, 0.002, core_mode="elemental", endturn_scale=1.0
    )
    t_winding = winding_mean(rise0, region, x, y, depth)
    max_rise = summary0["max_rise_K"]
    initial = (max_rise, t_winding)
    iterations = 0
    scale = 1.0
    converged = False
    while iterations < MAX_ITER:
        iterations += 1
        scale = 1.0 + ALPHA_CU_ASSUMED * t_winding
        summary, x, y, rise, region = solve_coupled(
            em_data, conditions, core_fields, 0.002, core_mode="elemental", endturn_scale=scale
        )
        new_t = winding_mean(rise, region, x, y, depth)
        if abs(new_t - t_winding) < TOLERANCE_K:
            t_winding = new_t
            max_rise = summary["max_rise_K"]
            converged = True
            break
        t_winding = new_t
        max_rise = summary["max_rise_K"]
    return {
        "sample_id": sid,
        "alpha_Cu_assumed_per_K": ALPHA_CU_ASSUMED,
        "iterations": iterations,
        "converged": converged,
        "copper_scale_final": scale,
        "max_rise_initial_K": initial[0],
        "max_rise_picard_K": max_rise,
        "delta_max_rise_K": max_rise - initial[0],
        "winding_mean_rise_initial_K": initial[1],
        "winding_mean_rise_picard_K": t_winding,
        "delta_winding_mean_rise_K": t_winding - initial[1],
        "core_loss_temperature_correction_included": False,
        "status": "ASSUMED_RESISTANCE_FEEDBACK_ONLY_NOT_VALIDATED",
    }


def main():
    samples = pick_samples()
    rows = [run_sample(sid) for sid in samples]
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    for row in rows:
        print(
            f"{row['sample_id']}: iterations={row['iterations']} converged={row['converged']} "
            f"dT_winding={row['delta_winding_mean_rise_K']:+.4f} K "
            f"dT_max={row['delta_max_rise_K']:+.4f} K scale={row['copper_scale_final']:.4f}"
        )
    print(f"-> {OUT}")


if __name__ == "__main__":
    main()
