"""整理 Pareto15 冻结 V1 热场结果的轻量交付表（供 C 同学核对预测/实算误差）。

输入：
  results/thermal_pareto15_v1/summary.csv
  results/thermal_pareto15_v1/<sid>/field.npz
  results/pareto15_em_handoff_v1/power_handoff.csv
  results/pareto15_em_handoff_v1/em_sources/<sid>_MODEL_ESTIMATE.json

输出：
  data/member_b_pareto15_v1_delivery/v1_pareto15_summary.csv
  data/member_b_pareto15_v1_delivery/v1_pareto15_run_manifest.csv
  data/member_b_pareto15_v1_delivery/output_checksums_sha256.txt

口径：COURSE_EM_LOSS50_ASSUMED_V1 冻结单向稳态，2 mm 细网格，无 Picard 反馈。
P_total_model_W 为总损耗（铁损 + 全部铜损，含端部）；
P_loaded_2d_W 为二维热场实际加载功率（铁损 + 二维域内有效铜损）。
"""
from pathlib import Path
import csv
import json
import shutil

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
THERMAL = ROOT / "results/thermal_pareto15_v1"
HANDOFF = ROOT / "results/pareto15_em_handoff_v1"
OUT = ROOT / "data/member_b_pareto15_v1_delivery"

AMBIENT_C = 20.0


def read_csv(path):
    with Path(path).open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def write_csv(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def winding_mean_rise(sid):
    with np.load(THERMAL / sid / "field.npz") as z:
        x, y = z["x_m"], z["y_m"]
        rise, region = z["rise_K"], z["region"]
    weights = np.diff(y)[:, None] * np.diff(x)[None, :]
    mask = region >= 2
    return float(np.average(rise[mask], weights=weights[mask]))


def main():
    summary = {r["sample_id"]: r for r in read_csv(THERMAL / "summary.csv")}
    handoff = {r["sample_id"]: r for r in read_csv(HANDOFF / "power_handoff.csv")}
    ids = sorted(summary)
    assert len(ids) == 15, f"expect 15 samples, got {len(ids)}"

    summary_rows, manifest_rows = [], []
    for sid in ids:
        row, src = summary[sid], handoff[sid]
        p_total = float(src["P_total_model_W"])
        p_loaded = float(src["P_loaded_2d_W"])
        q_loaded = float(row["Q_loaded_W"])
        if abs(q_loaded - p_loaded) > 1e-9 * max(1.0, p_loaded):
            raise ValueError(f"{sid}: Q_loaded_W {q_loaded} != P_loaded_2d_W {p_loaded}")
        w_mean = winding_mean_rise(sid)
        summary_rows.append({
            "sample_id": sid,
            "P_total_model_W": p_total,
            "P_loaded_2d_W": p_loaded,
            "max_rise_K": row["max_rise_K"],
            "conditional_T_max_C": row["conditional_T_max_C"],
            "T_winding_mean_C": AMBIENT_C + w_mean,
            "T_core_mean_C": AMBIENT_C + float(row["core_mean_rise_K"]),
            "h_conv_W_m2K": row["h_outer_W_m2K"],
            "energy_relative_error": row["energy_relative_error"],
            "linear_relative_residual": row["linear_relative_residual"],
            "medium_fine_max_rise_delta_pct": row["medium_fine_max_rise_delta_pct"],
            "mesh_1pct_criterion_passed": row["mesh_1pct_criterion_passed"],
            "acceptance_status": row["acceptance_status"],
        })
        em_json = HANDOFF / "em_sources" / f"{sid}_MODEL_ESTIMATE.json"
        manifest = json.loads((THERMAL / sid / "run_manifest.json").read_text(encoding="utf-8"))
        manifest_rows.append({
            "sample_id": sid,
            "acceptance_status": row["acceptance_status"],
            "model_revision": manifest["model_revision"],
            "solver_sha256": manifest["solver_sha256"],
            "source_em_json": em_json.relative_to(ROOT).as_posix(),
            "source_copper_json": (HANDOFF / "copper" / f"{sid}.json").relative_to(ROOT).as_posix(),
            "run_manifest_json": (THERMAL / sid / "run_manifest.json").relative_to(ROOT).as_posix(),
            "summary_csv": (THERMAL / "summary.csv").relative_to(ROOT).as_posix(),
            "output_checksums_sha256_file": (THERMAL / "output_checksums_sha256.txt").relative_to(ROOT).as_posix(),
            "course_model_version": row["course_model_version"],
            "data_origin": row["data_origin"],
            "temperature_feedback_enabled": False,
            "usable_for_physical_temperature_prediction": False,
            "physical_validation_passed": False,
            "complete_training_label_available": False,
        })

    write_csv(OUT / "v1_pareto15_summary.csv", summary_rows)
    write_csv(OUT / "v1_pareto15_run_manifest.csv", manifest_rows)
    shutil.copyfile(THERMAL / "output_checksums_sha256.txt", OUT / "output_checksums_sha256.txt")

    rises = [float(r["max_rise_K"]) for r in summary_rows]
    print(f"rows={len(summary_rows)} PASS={sum(r['acceptance_status'] == 'PASS' for r in summary_rows)}")
    print(f"rise={min(rises):.2f}..{max(rises):.2f} K")
    print(f"max energy_err={max(float(r['energy_relative_error']) for r in summary_rows):.2e}")
    print(f"max resid={max(float(r['linear_relative_residual']) for r in summary_rows):.2e}")
    print(f"max mesh_delta={max(float(r['medium_fine_max_rise_delta_pct']) for r in summary_rows):.4f}%")
    print(f"-> {OUT}")


if __name__ == "__main__":
    main()
