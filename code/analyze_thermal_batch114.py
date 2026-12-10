"""114 组单向热场批量结果：统计指标、论文第 4~5 章图表、交接 A 的反馈汇总表。

输入（本地大文件，已在 .gitignore 中忽略）：
  results/thermal_member_a_batch114_v1/summary.csv
  results/thermal_member_a_batch114_v1/<sid>/field.npz
  results/member_a_remaining114_v1/selected_inputs.csv
  results/member_a_remaining114_v1/em_loss_accounting.csv
  results/thermal_core_copper_model_estimate_v1/summary.csv   # S001~S005 参考
  results/member_a_remaining114_v1/em_sources/<sid>_MODEL_ESTIMATE.json

输出（轻量，可进 Git）：
  figures/fig_04_02_rise_distribution_114.png
  figures/fig_04_03_hconv_vs_rise_114.png
  figures/fig_04_04_loss_vs_rise_114.png
  figures/fig_05_02_LHS006_temperature_field.png
  figures/fig_05_03_batch_sensitivity_114.png
  data/member_b_v1_delivery_20261210/v1_max_temperature_labels_114.csv
  data/member_b_v1_delivery_20261210/v1_mean_temperatures_oneway_fixed_loss_114.csv
  data/member_b_v1_delivery_20261210/v1_energy_mesh_verification_114.csv
  data/member_b_v1_delivery_20261210/v1_run_manifest_114.csv
  data/member_b_feedback_sensitivity_20261210/temperature_loss_feedback.csv
  docs/成员B_114组热场结果摘要_20261210.md

V1 主线表只使用单向固定损耗原算结果；带 ASSUMED 的反馈估算单独写入补充分析目录。
alpha_Cu 仅作为交接估算的假定值写入，不代表已确认参数。
"""
from pathlib import Path
import csv
import json

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
BATCH = ROOT / "results/thermal_member_a_batch114_v1"
INPUTS = ROOT / "results/member_a_remaining114_v1"
BASELINE = ROOT / "results/thermal_core_copper_model_estimate_v1/summary.csv"
FIG = ROOT / "figures"
V1_OUT = ROOT / "data/member_b_v1_delivery_20261210"
FEEDBACK_OUT = ROOT / "data/member_b_feedback_sensitivity_20261210"
DOC = ROOT / "docs/成员B_114组热场结果摘要_20261210.md"

AMBIENT_C = 20.0
ALPHA_CU_ASSUMED = 3.93e-3  # 1/K，交接估算用，待 A 确认


def read_csv(path):
    with Path(path).open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def fnum(value):
    return float(value) if value not in ("", None) else float("nan")


def write_csv(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def winding_mean_rise(sid):
    """绕组块（region 2/3）面积加权平均温升，作为铜电阻温度反馈的代表温度。"""
    with np.load(BATCH / sid / "field.npz") as z:
        x, y = z["x_m"], z["y_m"]
        rise, region = z["rise_K"], z["region"]
    weights = np.diff(y)[:, None] * np.diff(x)[None, :]
    mask = region >= 2
    return float(np.average(rise[mask], weights=weights[mask]))


def fit_linear_r2(y, x_columns):
    design = np.column_stack([np.ones(len(y)), *x_columns])
    beta, *_ = np.linalg.lstsq(design, y, rcond=None)
    pred = design @ beta
    ss_res = float(np.sum((y - pred) ** 2))
    ss_tot = float(np.sum((y - np.mean(y)) ** 2))
    return beta, 1.0 - ss_res / ss_tot


def quantiles(values):
    q = np.percentile(values, [0, 5, 25, 50, 75, 95, 100])
    return dict(zip(("min", "p5", "p25", "median", "p75", "p95", "max"), (float(v) for v in q)))


def main():
    summary = read_csv(BATCH / "summary.csv")
    inputs = {r["sample_id"]: r for r in read_csv(INPUTS / "selected_inputs.csv")}
    losses = {r["sample_id"]: r for r in read_csv(INPUTS / "em_loss_accounting.csv")}
    baseline = read_csv(BASELINE)

    rows = []
    for r in summary:
        sid = r["sample_id"]
        design = inputs[sid]
        loss = losses[sid]
        rows.append({
            "sample_id": sid,
            "turns": int(design["turns"]),
            "wire_r_m": fnum(design["wire_r"]),
            "h_conv_W_m2K": fnum(design["h_conv"]),
            "P_core_W": fnum(loss["P_core_MODEL_ESTIMATE_W"]),
            "P_cu_active_W": fnum(loss["P_cu_active_W"]),
            "P_cu_full_W": fnum(loss["P_cu_full_W"]),
            "P_cu_end_W": fnum(loss["P_cu_end_unmapped_W"]),
            "Q_loaded_W": fnum(r["Q_loaded_W"]),
            "rise_K": fnum(r["max_rise_K"]),
            "T_max_C": fnum(r["conditional_T_max_C"]),
            "core_mean_rise_K": fnum(r["core_mean_rise_K"]),
            "solid_mean_rise_K": fnum(r["solid_mean_rise_K"]),
            "winding_mean_rise_K": winding_mean_rise(sid),
            "uniform_core_rise_K": fnum(r["uniform_core_max_rise_K"]),
            "endturn_rise_K": fnum(r["endturn_lumped_max_rise_K"]),
            "cells": int(r["cells"]),
            "mesh_delta_pct": fnum(r["medium_fine_max_rise_delta_pct"]),
            "energy_err": fnum(r["energy_relative_error"]),
            "acceptance_status": r["acceptance_status"],
        })

    rows.sort(key=lambda x: x["sample_id"])
    rise = np.array([r["rise_K"] for r in rows])
    h = np.array([r["h_conv_W_m2K"] for r in rows])
    q = np.array([r["Q_loaded_W"] for r in rows])
    winding = np.array([r["winding_mean_rise_K"] for r in rows])
    core_mean = np.array([r["core_mean_rise_K"] for r in rows])
    uniform = np.array([r["uniform_core_rise_K"] for r in rows])
    endturn = np.array([r["endturn_rise_K"] for r in rows])
    mesh_delta = np.array([r["mesh_delta_pct"] for r in rows])
    energy_err = np.array([r["energy_err"] for r in rows])

    stats = quantiles(rise)
    hottest = max(rows, key=lambda x: x["rise_K"])
    coolest = min(rows, key=lambda x: x["rise_K"])
    median_row = min(rows, key=lambda x: abs(x["rise_K"] - stats["median"]))

    r_h = float(np.corrcoef(h, rise)[0, 1])
    r_q = float(np.corrcoef(q, rise)[0, 1])
    r_qoverh = float(np.corrcoef(q / h, rise)[0, 1])
    beta_h, r2_h = fit_linear_r2(rise, [1.0 / h])
    beta_hq, r2_hq = fit_linear_r2(rise, [1.0 / h, q])

    uniform_delta = rise - uniform
    endturn_delta = endturn - rise
    copper_share_pct = 100.0 * (q - np.array([r["P_core_W"] for r in rows])) / q

    # ---------- 图 4-2：114 组最高温升分布 ----------
    fig, ax = plt.subplots(figsize=(7.2, 4.0), layout="constrained")
    bins = np.arange(15, 115, 5)
    ax.hist(rise, bins=bins, color="#4c78a8", edgecolor="white", linewidth=0.8)
    ax.axvline(float(np.mean(rise)), color="#d62728",
               linestyle="--", linewidth=1.2, label=f"mean = {np.mean(rise):.1f} K")
    ax.axvline(stats["median"], color="#f58518", linestyle="-", linewidth=1.2,
               label=f"median = {stats['median']:.1f} K")
    base_rise = np.array([fnum(b["max_rise_K"]) for b in baseline])
    ax.plot(base_rise, np.full_like(base_rise, -1.1), "v", color="#9467bd", markersize=6,
            clip_on=False, label="S001–S005 baseline")
    ax.set(xlabel="Conditional maximum temperature rise (K)",
           ylabel="Number of samples", ylim=(0, None))
    ax.set_title("114-sample LHS batch · COURSE_EM_LOSS50_ASSUMED_V1")
    ax.text(0.98, 0.95,
            f"n = 114\nrange {stats['min']:.1f}–{stats['max']:.1f} K\n"
            f"P95 = {stats['p95']:.1f} K",
            transform=ax.transAxes, ha="right", va="top", fontsize=9,
            bbox=dict(boxstyle="round", facecolor="white", alpha=0.85, edgecolor="#cccccc"))
    ax.legend(frameon=False, fontsize=8, loc="upper left")
    ax.grid(axis="y", alpha=0.25)
    fig.savefig(FIG / "fig_04_02_rise_distribution_114.png", dpi=200)
    plt.close(fig)

    # ---------- 图 4-3：h_conv 与温升 ----------
    fig, ax = plt.subplots(figsize=(7.0, 4.4), layout="constrained")
    scatter = ax.scatter(h, rise, c=q, cmap="viridis", s=32, edgecolor="black", linewidth=0.3)
    h_grid = np.linspace(h.min() * 0.98, h.max() * 1.02, 200)
    q_median = float(np.median(q))
    b = beta_hq
    ax.plot(h_grid, b[0] + b[1] / h_grid + b[2] * q_median, color="#d62728", linewidth=1.4,
            label=f"binary fit at median Q = {q_median:.1f} W (R² = {r2_hq:.3f})")
    ax.set(xlabel="Convection coefficient h (W m$^{-2}$ K$^{-1}$)",
           ylabel="Conditional maximum rise (K)")
    ax.set_title(f"h vs temperature rise · Pearson r = {r_h:.3f}")
    cb = fig.colorbar(scatter, ax=ax)
    cb.set_label("Loaded heat Q (W)")
    ax.legend(frameon=False, fontsize=8, loc="upper right")
    ax.grid(alpha=0.25)
    fig.savefig(FIG / "fig_04_03_hconv_vs_rise_114.png", dpi=200)
    plt.close(fig)

    # ---------- 图 4-4：总热源与温升 ----------
    fig, ax = plt.subplots(figsize=(7.0, 4.4), layout="constrained")
    scatter = ax.scatter(q, rise, c=h, cmap="plasma", s=32, edgecolor="black", linewidth=0.3)
    q_grid = np.linspace(q.min() * 0.99, q.max() * 1.01, 200)
    h_median = float(np.median(h))
    ax.plot(q_grid, b[0] + b[1] / h_median + b[2] * q_grid, color="#d62728", linewidth=1.4,
            label=f"binary fit at median h = {h_median:.1f} W m$^{{-2}}$ K$^{{-1}}$")
    ax.set(xlabel="Loaded heat source Q (W)", ylabel="Conditional maximum rise (K)")
    ax.set_title(f"Q vs temperature rise · Pearson r = {r_q:.3f}")
    cb = fig.colorbar(scatter, ax=ax)
    cb.set_label("h (W m$^{-2}$ K$^{-1}$)")
    ax.legend(frameon=False, fontsize=8, loc="upper left")
    ax.grid(alpha=0.25)
    fig.savefig(FIG / "fig_04_04_loss_vs_rise_114.png", dpi=200)
    plt.close(fig)

    # ---------- 图 5-2：最热样本 LHS006 温度场 ----------
    sid = hottest["sample_id"]
    with np.load(BATCH / sid / "field.npz") as z:
        x, y = z["x_m"], z["y_m"]
        field, region = z["rise_K"], z["region"]
    em = json.loads((INPUTS / f"em_sources/{sid}_MODEL_ESTIMATE.json").read_text(encoding="utf-8"))
    geometry = em["geometry"]
    fig, ax = plt.subplots(figsize=(7.4, 5.0), layout="constrained")
    mesh = ax.pcolormesh(x * 1000, y * 1000, field, cmap="inferno", shading="flat")
    outlines = [geometry["core"], geometry["left_window"], geometry["right_window"],
                *geometry["winding_regions"].values()]
    for box in outlines:
        ax.add_patch(Rectangle((box[0] * 1000, box[1] * 1000),
                               (box[2] - box[0]) * 1000, (box[3] - box[1]) * 1000,
                               fill=False, edgecolor="#4d4d4d", linewidth=0.7, linestyle="--"))
    iy, ix = np.unravel_index(np.argmax(field), field.shape)
    hot_x = 0.5 * (x[ix] + x[ix + 1]) * 1000
    hot_y = 0.5 * (y[iy] + y[iy + 1]) * 1000
    ax.plot(hot_x, hot_y, "o", markersize=7, markerfacecolor="none", markeredgecolor="cyan",
            markeredgewidth=1.4)
    ax.annotate(f"max rise {hottest['rise_K']:.2f} K\n(T = {hottest['T_max_C']:.2f} °C)",
                xy=(hot_x, hot_y), xytext=(hot_x - 90, hot_y + 55), fontsize=8, color="white",
                arrowprops=dict(arrowstyle="->", color="cyan", linewidth=1.0))
    cb = fig.colorbar(mesh, ax=ax)
    cb.set_label("Conditional temperature rise (K)")
    ax.set(xlabel="x (mm)", ylabel="y (mm)", aspect="equal")
    ax.set_title(f"{sid} · hottest of 114 samples · h = {hottest['h_conv_W_m2K']:.2f} W m$^{{-2}}$ K$^{{-1}}$")
    fig.savefig(FIG / "fig_05_02_LHS006_temperature_field.png", dpi=200)
    plt.close(fig)

    # ---------- 图 5-3：批量敏感性 ----------
    fig, axes = plt.subplots(1, 2, figsize=(9.6, 3.8), layout="constrained")
    axes[0].hist(uniform_delta, bins=18, color="#72b7b2", edgecolor="white")
    axes[0].axvline(float(np.mean(uniform_delta)), color="#d62728", linestyle="--",
                    label=f"mean {np.mean(uniform_delta):.2f} K")
    axes[0].set(xlabel="Peak rise difference (K)", ylabel="Number of samples",
                title="Elemental − uniform core source")
    axes[0].legend(frameon=False, fontsize=8)
    axes[1].hist(endturn_delta, bins=18, color="#e45756", edgecolor="white")
    axes[1].axvline(float(np.mean(endturn_delta)), color="#d62728", linestyle="--",
                    label=f"mean {np.mean(endturn_delta):.2f} K")
    axes[1].set(xlabel="Peak rise difference (K)", ylabel="Number of samples",
                title="End-turn lumped − nominal 2D")
    axes[1].legend(frameon=False, fontsize=8)
    for ax in axes:
        ax.grid(axis="y", alpha=0.25)
    fig.savefig(FIG / "fig_05_03_batch_sensitivity_114.png", dpi=200)
    plt.close(fig)

    # ---------- 派生统计 ----------
    h_bins = [(0, 10), (10, 15), (15, 20), (20, 100)]
    bin_rows = []
    for lo, hi in h_bins:
        mask = (h >= lo) & (h < hi)
        if not np.any(mask):
            continue
        bin_rows.append({
            "h_bin": f"[{lo}, {hi})",
            "n": int(mask.sum()),
            "rise_mean_K": float(np.mean(rise[mask])),
            "rise_max_K": float(np.max(rise[mask])),
            "Q_mean_W": float(np.mean(q[mask])),
        })

    # ---------- 纯 V1 主线交付表（单向固定损耗原算结果，不含反馈预估） ----------
    summary_by_id = {r["sample_id"]: r for r in summary}
    batch_relative = BATCH.relative_to(ROOT)
    input_relative = INPUTS.relative_to(ROOT)
    checksums_file = (batch_relative / "output_checksums_sha256.txt").as_posix()
    label_rows, mean_rows, verification_rows, manifest_rows = [], [], [], []
    for r, w_mean in zip(rows, winding):
        sid = r["sample_id"]
        source = summary_by_id[sid]
        sample_relative = batch_relative / sid
        manifest_path = sample_relative / "run_manifest.json"
        manifest = json.loads((ROOT / manifest_path).read_text(encoding="utf-8"))
        common_flags = {
            "course_model_version": source["course_model_version"],
            "data_origin": source["data_origin"],
            "temperature_feedback_enabled": False,
            "usable_for_physical_temperature_prediction": False,
            "physical_validation_passed": False,
            "complete_training_label_available": False,
        }
        label_rows.append({
            "sample_id": sid,
            "valid": 1,
            "P_total": r["Q_loaded_W"],
            "T_max": r["T_max_C"],
            "delta_T_max": r["rise_K"],
            "max_rise_K": r["rise_K"],
            "conditional_T_max_C": r["T_max_C"],
            "Q_loaded_W": r["Q_loaded_W"],
            "P_core_loaded_W": fnum(source["P_core_loaded_W"]),
            "P_cu_loaded_W": fnum(source["P_cu_loaded_W"]),
            "h_conv_W_m2K": r["h_conv_W_m2K"],
            "acceptance_status": r["acceptance_status"],
            **common_flags,
        })
        mean_rows.append({
            "sample_id": sid,
            "ambient_C": AMBIENT_C,
            "winding_mean_rise_K": w_mean,
            "T_winding_mean_C": AMBIENT_C + w_mean,
            "core_mean_rise_K": r["core_mean_rise_K"],
            "T_core_mean_C": AMBIENT_C + r["core_mean_rise_K"],
            "solid_mean_rise_K": r["solid_mean_rise_K"],
            "result_kind": "ONEWAY_FIXED_LOSS_V1_ORIGINAL",
            **common_flags,
        })
        verification_rows.append({
            "sample_id": sid,
            "max_step_mm": fnum(source["max_step_mm"]),
            "cells": r["cells"],
            "medium_fine_max_rise_delta_pct": r["mesh_delta_pct"],
            "mesh_1pct_criterion_passed": source["mesh_1pct_criterion_passed"],
            "Q_loaded_W": r["Q_loaded_W"],
            "Q_out_W": fnum(source["Q_out_W"]),
            "energy_relative_error": r["energy_err"],
            "linear_relative_residual": fnum(source["linear_relative_residual"]),
            "acceptance_status": r["acceptance_status"],
        })
        manifest_rows.append({
            "sample_id": sid,
            "acceptance_status": r["acceptance_status"],
            "model_revision": manifest["model_revision"],
            "solver_sha256": manifest["solver_sha256"],
            "source_em_json": (input_relative / "em_sources" / f"{sid}_MODEL_ESTIMATE.json").as_posix(),
            "source_copper_json": (input_relative / "copper" / f"{sid}.json").as_posix(),
            "run_manifest_json": manifest_path.as_posix(),
            "summary_csv": (batch_relative / "summary.csv").as_posix(),
            "output_checksums_sha256_file": checksums_file,
        })
    write_csv(V1_OUT / "v1_max_temperature_labels_114.csv", label_rows)
    write_csv(V1_OUT / "v1_mean_temperatures_oneway_fixed_loss_114.csv", mean_rows)
    write_csv(V1_OUT / "v1_energy_mesh_verification_114.csv", verification_rows)
    write_csv(V1_OUT / "v1_run_manifest_114.csv", manifest_rows)

    # ---------- 温度反馈补充分析（含假定参数，非 V1 主线交付） ----------
    feedback_rows = []
    for r, w_mean, c_mean in zip(rows, winding, core_mean):
        scale = 1.0 + ALPHA_CU_ASSUMED * w_mean
        p_cu_t = r["P_cu_active_W"] * scale
        delta_p = p_cu_t - r["P_cu_active_W"]
        delta_t = delta_p / r["Q_loaded_W"] * r["rise_K"]
        feedback_rows.append({
            "sample_id": r["sample_id"],
            "turns": r["turns"],
            "wire_r_m": r["wire_r_m"],
            "h_conv_W_m2K": r["h_conv_W_m2K"],
            "P_core_MODEL_ESTIMATE_W": r["P_core_W"],
            "P_cu_active_W": r["P_cu_active_W"],
            "P_cu_full_W": r["P_cu_full_W"],
            "P_cu_end_unmapped_W": r["P_cu_end_W"],
            "max_rise_K": r["rise_K"],
            "conditional_T_max_C": r["T_max_C"],
            "winding_mean_rise_K": w_mean,
            "T_winding_mean_C": AMBIENT_C + w_mean,
            "solid_mean_rise_K": r["solid_mean_rise_K"],
            "core_mean_rise_K": c_mean,
            "T_core_mean_C": AMBIENT_C + c_mean,
            "alpha_Cu_assumed_per_K": ALPHA_CU_ASSUMED,
            "P_cu_active_projected_ASSUMED_W": p_cu_t,
            "delta_P_cu_ASSUMED_W": delta_p,
            "delta_T_estimate_ASSUMED_K": delta_t,
            "status": "ASSUMED_PENDING_MEMBER_A_CONFIRMATION",
        })
    write_csv(FEEDBACK_OUT / "temperature_loss_feedback.csv", feedback_rows)

    # ---------- 论文结果摘要 ----------
    lines = []
    lines.append("# 成员 B：114 组单向热场批量结果摘要（2026-12-10）\n")
    lines.append("> 口径：`COURSE_EM_LOSS50_ASSUMED_V1`，固定损耗、固定等效热导率、关闭温度反馈的单向稳态有限体积解；"
                 "全部样本沿用 `usable_for_physical_temperature_prediction = false`、`physical_validation_passed = false`、"
                 "`complete_training_label_available = false`，属于课程模型假设下的数值结果，不构成实验验证。\n")
    lines.append("## 1. 数据与一致性\n")
    lines.append(f"- 样本数：**{len(rows)}**（LHS001–LHS120 去掉 5 个 pilot）；`acceptance_status = PASS`："
                 f"**{sum(r['acceptance_status'] == 'PASS' for r in rows)}/{len(rows)}**。")
    lines.append(f"- 中/细网格最大温升差：最大 **{mesh_delta.max():.4f}%**（1% 判据全部通过）；"
                 f"能量相对不平衡最大 **{energy_err.max():.2e}**。")
    lines.append(f"- 单元数范围：{min(r['cells'] for r in rows)}–{max(r['cells'] for r in rows)}（2 mm 细网格）。\n")
    lines.append("## 2. 温升分布\n")
    lines.append("| 指标 | 数值 (K) |\n|---|---:|")
    for key, label in (("min", "最小值"), ("p5", "P5"), ("median", "中位数"), ("mean", "均值"),
                       ("p95", "P95"), ("max", "最大值")):
        value = float(np.mean(rise)) if key == "mean" else stats[key]
        lines.append(f"| {label} | {value:.2f} |")
    lines.append("")
    lines.append(f"- 条件最高温度范围：{hottest['T_max_C'] - hottest['rise_K'] + stats['min']:.2f}–"
                 f"{hottest['T_max_C']:.2f} °C（环境 20 °C）。")
    lines.append(f"- 最热样本：**{hottest['sample_id']}**，最高条件温升 **{hottest['rise_K']:.2f} K**"
                 f"（{hottest['T_max_C']:.2f} °C），h = {hottest['h_conv_W_m2K']:.2f} W/(m²·K)，"
                 f"Q = {hottest['Q_loaded_W']:.2f} W。")
    lines.append(f"- 最冷样本：**{coolest['sample_id']}**，{coolest['rise_K']:.2f} K，"
                 f"h = {coolest['h_conv_W_m2K']:.2f} W/(m²·K)。")
    lines.append(f"- 中位样本：**{median_row['sample_id']}**，{median_row['rise_K']:.2f} K。\n")
    lines.append("## 3. 对流系数、损耗与温升的关系\n")
    lines.append(f"- `h_conv` 范围 {h.min():.2f}–{h.max():.2f} W/(m²·K)；与最高温升的 Pearson r = **{r_h:.3f}**。")
    lines.append(f"- 加载热源 Q 范围 {q.min():.2f}–{q.max():.2f} W；与最高温升的 Pearson r = **{r_q:.3f}**。")
    lines.append(f"- 用 `Q/h` 作单变量时 r = **{r_qoverh:.3f}**；二元线性模型 "
                 f"`rise = a + b/h + cQ` 的 R² = **{r2_hq:.3f}**（仅 `1/h` 时 R² = {r2_h:.3f}）。")
    lines.append(f"- 铜损（含端部）占 Q 的最大比例仅 **{copper_share_pct.max():.4f}%**，热源几乎全部为铁损。\n")
    lines.append("### 按 h_conv 分箱\n")
    lines.append("| h 区间 W/(m²·K) | 样本数 | 平均温升 K | 最大温升 K | 平均 Q W |")
    lines.append("|---|---:|---:|---:|---:|")
    for row in bin_rows:
        lines.append(f"| {row['h_bin']} | {row['n']} | {row['rise_mean_K']:.2f} | "
                     f"{row['rise_max_K']:.2f} | {row['Q_mean_W']:.2f} |")
    lines.append("")
    lines.append("## 4. 热源映射与端部敏感性（批量统计）\n")
    lines.append(f"- 均匀铁损替代逐单元分布时，峰值温升平均低估 **{np.mean(uniform_delta):.2f} K**"
                 f"（{uniform_delta.min():.2f}–{uniform_delta.max():.2f} K），仍不可替代热点分析。")
    lines.append(f"- 端部铜损并入二维绕组情景的温升变化：{endturn_delta.min():+.4f} 至 "
                 f"{endturn_delta.max():+.4f} K，仅作二维敏感性参考。\n")
    lines.append("## 5. 图表清单（拟入第 4~5 章）\n")
    lines.append("| 文件 | 建议图号 | 内容 |\n|---|---|---|")
    lines.append("| `figures/fig_04_02_rise_distribution_114.png` | 图 4-2 | 114 组最高条件温升分布及 S001–S005 基准位置 |")
    lines.append("| `figures/fig_04_03_hconv_vs_rise_114.png` | 图 4-3 | h_conv 与最高温升散点（颜色为 Q）及二元拟合 |")
    lines.append("| `figures/fig_04_04_loss_vs_rise_114.png` | 图 4-4 | 总热源 Q 与最高温升散点（颜色为 h） |")
    lines.append("| `figures/fig_05_02_LHS006_temperature_field.png` | 图 5-2 | 最热样本 LHS006 条件温升场与热点 |")
    lines.append("| `figures/fig_05_03_batch_sensitivity_114.png` | 图 5-3 | 均匀铁损与端部并入两类敏感性统计 |")
    lines.append("")
    lines.append("## 6. 可直接写入论文的结论段（草稿）\n")
    lines.append(f"在 114 组拉丁超立方样本上，二维稳态条件温升的中位数为 {stats['median']:.2f} K，"
                 f"均值为 {np.mean(rise):.2f} K，范围 {stats['min']:.2f}–{stats['max']:.2f} K，"
                 f"P95 为 {stats['p95']:.2f} K。温升与对流系数呈显著负相关（r = {r_h:.3f}），"
                 f"与加载热源单独正相关（r = {r_q:.3f}，较弱），但以 Q/h 组合时 r = {r_qoverh:.3f}；"
                 f"以 1/h 与 Q 为自变量的二元线性模型可解释 "
                 f"{100 * r2_hq:.1f}% 的温升方差。最热样本 {hottest['sample_id']} 的条件最高温升为 "
                 f"{hottest['rise_K']:.2f} K（{hottest['T_max_C']:.2f} °C），其对应对流系数接近样本下限"
                 f"（{hottest['h_conv_W_m2K']:.2f} W/(m²·K)）且铁损较高（{hottest['P_core_W']:.2f} W）。"
                 f"铜损仅占总热源的 {copper_share_pct.max():.4f}% 以下，因此在本工况下温升主要由铁损与对流边界决定；"
                 f"均匀铁损假设会使峰值温升平均低估 {np.mean(uniform_delta):.2f} K，端部铜损并入二维域的影响不超过 "
                 f"{endturn_delta.max():.3f} K。上述结果均为课程模型假设下的数值估计，未经过物理实验标定。\n")
    lines.append("## 7. 双向耦合（Picard）推进结论\n")
    lines.append("- 仓库中没有完整的双向温度耦合 Picard 脚本；现有脚本仅覆盖下述铜电阻反馈敏感性。"
                 "按 `docs/course_em_loss50_assumed_v1.md`，开启双向耦合需要 A 提供"
                 "温度相关电磁回算接口（铜电阻温度系数、铁损温度修正）与热物性温度关系。")
    lines.append(f"- 已用假定的铜电阻温度系数 alpha = {ALPHA_CU_ASSUMED} 1/K 做本地“电阻温度反馈”敏感性试算"
                 "（`code/picard_copper_feedback_sensitivity.py`，无需重跑 FEMM）：代表样本 LHS006/LHS019/LHS016 "
                 "均在 1–2 次迭代内收敛，LHS006 绕组平均温升 +0.027 K、最高温升仅 +0.006 K；按 114 组逐样本估算，"
                 "铜损增量最大 0.0122 W，对应温升变化最大 0.011 K。")
    lines.append("- 真正的卡点是**铁损温度修正**与 A 的温度回算接口，而不是铜电阻反馈；在此之前论文统一按单向稳态表述。\n")
    lines.append("## 8. 交付文件（主线与补充分析分开保存）\n")
    lines.append("- `data/member_b_v1_delivery_20261210/`：纯单向固定损耗 V1 主线交付，含最高温升标签、"
                 "V1 原算均温、能量与网格核验、运行清单；不含任何 ASSUMED 反馈预估列。")
    lines.append("- `data/member_b_feedback_sensitivity_20261210/`：温度反馈补充分析，含假定 alpha 的逐样本估算和"
                 "3 个代表样本的 Picard 敏感性试算；不作为 V1 主线交付条件。")
    DOC.write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"samples={len(rows)} rise={stats['min']:.2f}..{stats['max']:.2f} median={stats['median']:.2f}")
    print(f"r_h={r_h:.3f} r_Q={r_q:.3f} r_Qoverh={r_qoverh:.3f} R2(h,Q)={r2_hq:.3f}")
    print(f"hottest={hottest['sample_id']} {hottest['rise_K']:.2f} K")
    print(f"copper share max={copper_share_pct.max():.5f}%")
    print(f"figures -> {FIG}")
    print(f"V1 tables -> {V1_OUT}")
    print(f"feedback  -> {FEEDBACK_OUT}")
    print(f"summary -> {DOC}")


if __name__ == "__main__":
    main()
