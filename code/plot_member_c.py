"""Generate Member C figures for LHS coverage, surrogate comparison, and Pareto optimization.

Requires matplotlib. When plotting synthetic pipeline-test outputs, all titles carry
an explicit ``SYNTHETIC PIPELINE TEST (NOT FEM/FVM)`` banner and outputs go to the
specified outdir (never overwriting validated ``figures/`` assets).
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from em_model import TransformerDesign


plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def plot_lhs_distribution(lhs_csv: Path, out_path: Path, banner: str = "") -> None:
    rows = _read_csv(lhs_csv)
    core_w = np.array([float(r["core_w"]) * 1000.0 for r in rows])
    window_h = np.array([float(r["window_h"]) * 1000.0 for r in rows])
    turns = np.array([int(r["turns"]) for r in rows])
    wire_r = np.array([float(r["wire_r"]) * 1000.0 for r in rows])
    h_conv = np.array([float(r["h_conv"]) for r in rows])

    margins = []
    for r in rows:
        d = TransformerDesign(
            float(r["core_w"]), float(r["window_h"]), int(r["turns"]), float(r["wire_r"]), float(r["h_conv"])
        )
        margins.append((d.side_radial_build - d.wire_pack_thickness) * 1000.0)
    margins_arr = np.asarray(margins)

    fig, axes = plt.subplots(1, 3, figsize=(13.5, 4.2), layout="constrained")
    sc0 = axes[0].scatter(core_w, window_h, c=margins_arr, cmap="viridis", s=34, edgecolor="k", linewidth=0.3)
    axes[0].set(xlabel="core_w (mm)", ylabel="window_h (mm)", title="Core & Window LHS Coverage")
    fig.colorbar(sc0, ax=axes[0], label="Slot margin (mm)")

    axes[1].scatter(turns, wire_r, c=h_conv, cmap="plasma", s=34, edgecolor="k", linewidth=0.3)
    axes[1].set(xlabel="turns (-)", ylabel="wire_r (mm)", title="Winding Variables (color: h_conv)")

    axes[2].hist(h_conv, bins=12, color="#3b6e8c", edgecolor="white")
    axes[2].set(xlabel="h_conv (W/(m^2*K))", ylabel="Sample count", title="Convection Coefficient Strata")

    title = f"120 LHS Candidate Designs (seed=42, 100% feasible){banner}"
    fig.suptitle(title, fontsize=11.5)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=180)
    plt.close(fig)


def plot_surrogate_comparison(surrogate_dir: Path, out_path: Path, banner: str = "") -> None:
    preds = _read_csv(surrogate_dir / "test_predictions.csv")
    report = json.loads((surrogate_dir / "surrogate_report.json").read_text(encoding="utf-8"))

    p_true = np.array([float(r["P_total_true"]) for r in preds])
    p_pure = np.array([float(r["P_total_pure_mlp"]) for r in preds])
    p_phys = np.array([float(r["P_total_physics_mlp"]) for r in preds])
    dt_true = np.array([float(r["delta_T_max_true"]) for r in preds])
    dt_pure = np.array([float(r["delta_T_max_pure_mlp"]) for r in preds])
    dt_phys = np.array([float(r["delta_T_max_physics_mlp"]) for r in preds])

    fig, axes = plt.subplots(1, 3, figsize=(14.0, 4.3), layout="constrained")

    # Panel 1: P_total parity
    axes[0].scatter(p_true, p_pure, label="Pure-Data MLP", marker="o", alpha=0.8)
    axes[0].scatter(p_true, p_phys, label="Physics-Constrained MLP", marker="^", alpha=0.85)
    lo, hi = min(p_true.min(), p_pure.min(), p_phys.min()), max(p_true.max(), p_pure.max(), p_phys.max())
    axes[0].plot([lo, hi], [lo, hi], "k--", linewidth=1.0)
    axes[0].set(xlabel="True P_total (W)", ylabel="Predicted P_total (W)", title="Total Loss Parity (Test)")
    axes[0].legend(frameon=False, fontsize=8.5)

    # Panel 2: delta_T_max parity
    axes[1].scatter(dt_true, dt_pure, label="Pure-Data MLP", marker="o", alpha=0.8)
    axes[1].scatter(dt_true, dt_phys, label="Physics-Constrained MLP", marker="^", alpha=0.85)
    lo2, hi2 = min(dt_true.min(), dt_pure.min(), dt_phys.min()), max(dt_true.max(), dt_pure.max(), dt_phys.max())
    axes[1].plot([lo2, hi2], [lo2, hi2], "k--", linewidth=1.0)
    axes[1].set(xlabel="True delta_T_max (K)", ylabel="Predicted delta_T_max (K)", title="Max Rise Parity (Test)")
    axes[1].legend(frameon=False, fontsize=8.5)

    # Panel 3: Test MAPE comparison
    m_pure = report["models"]["pure_data"]["test"]
    m_phys = report["models"]["physics_constrained"]["test"]
    labels = ["P_total MAPE", "delta_T_max MAPE", "P_total MaxRE", "delta_T_max MaxRE"]
    pure_vals = [m_pure["P_total"]["MAPE_pct"], m_pure["delta_T_max"]["MAPE_pct"],
                 m_pure["P_total"]["MaxRE_pct"], m_pure["delta_T_max"]["MaxRE_pct"]]
    phys_vals = [m_phys["P_total"]["MAPE_pct"], m_phys["delta_T_max"]["MAPE_pct"],
                 m_phys["P_total"]["MaxRE_pct"], m_phys["delta_T_max"]["MaxRE_pct"]]
    x = np.arange(len(labels))
    w = 0.35
    axes[2].bar(x - w / 2, pure_vals, width=w, label="Pure-Data MLP")
    axes[2].bar(x + w / 2, phys_vals, width=w, label="Physics-Constrained MLP")
    axes[2].set_xticks(x, labels, rotation=20, ha="right", fontsize=8.5)
    axes[2].set(ylabel="Relative Error (%)", title="Test Error Comparison")
    axes[2].legend(frameon=False, fontsize=8.5)

    fig.suptitle(f"Pure-Data MLP vs Physics-Constrained MLP (18 Test Samples){banner}", fontsize=11.5)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=180)
    plt.close(fig)


def plot_pareto_and_backsub(opt_dir: Path, out_pareto: Path, out_err: Path, banner: str = "") -> None:
    pareto_rows = _read_csv(opt_dir / "pareto_points.csv")
    rep_rows = _read_csv(opt_dir / "pareto_representative_predictions.csv")
    back_rows = _read_csv(opt_dir / "backsub_comparison.csv")
    back_rep = json.loads((opt_dir / "backsub_report.json").read_text(encoding="utf-8"))

    p_all = np.array([float(r["P_total"]) for r in pareto_rows])
    dt_all = np.array([float(r["delta_T_max"]) for r in pareto_rows])
    p_rep = np.array([float(r["P_total_pred"]) for r in rep_rows])
    dt_rep = np.array([float(r["delta_T_max_pred"]) for r in rep_rows])
    p_true = np.array([float(r["P_total_true"]) for r in back_rows])
    dt_true = np.array([float(r["delta_T_max_true"]) for r in back_rows])

    fig, ax = plt.subplots(figsize=(7.2, 4.8), layout="constrained")
    ax.plot(p_all, dt_all, "-", color="#2c5f8a", linewidth=1.6, label="NSGA-II Pareto Front (80 pts)")
    ax.scatter(p_rep, dt_rep, color="#d95f02", s=42, zorder=4, label="15 Representative (Surrogate)")
    ax.scatter(p_true, dt_true, color="#1b9e77", marker="x", s=50, zorder=5, label="15 Verification Truth")
    ax.set(xlabel="Total Loss P_total (W)", ylabel="Max Temperature Rise delta_T_max (K)")
    ax.set_title(f"NSGA-II Pareto Front & Back-Substitution Points{banner}")
    ax.grid(alpha=0.25)
    ax.legend(frameon=False)
    out_pareto.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_pareto, dpi=180)
    plt.close(fig)

    # Error & speedup figure
    sids = [r["sample_id"] for r in back_rows]
    e_p = [float(r["P_total_rel_err_pct"]) for r in back_rows]
    e_dt = [float(r["delta_T_max_rel_err_pct"]) for r in back_rows]
    eff = back_rep["efficiency_comparison"]

    fig2, axes = plt.subplots(1, 2, figsize=(12.2, 4.2), layout="constrained")
    x = np.arange(len(sids))
    w = 0.38
    axes[0].bar(x - w / 2, e_p, width=w, label="P_total Rel Err (%)")
    axes[0].bar(x + w / 2, e_dt, width=w, label="delta_T_max Rel Err (%)")
    axes[0].set_xticks(x, sids, rotation=35, ha="right", fontsize=8)
    axes[0].set(ylabel="Relative Error (%)", title="Back-Substitution Relative Error (15 Points)")
    axes[0].legend(frameon=False)

    names = ["Surrogate NSGA-II\n(6480 evals)", "Est. Direct FEM+FVM\n(6480 evals)"]
    times_s = [eff["surrogate_nsga2_wall_s"], eff["estimated_direct_fem_nsga2_s"]]
    axes[1].bar(names, times_s, color=["#1b9e77", "#7570b3"])
    axes[1].set_yscale("log")
    axes[1].set(ylabel="Wall-Clock Time (s, log scale)", title=f"Search-Phase Speedup: {eff['search_phase_speedup']:.0f}x")
    for idx, val in enumerate(times_s):
        axes[1].text(idx, val * 1.15, f"{val:.2f} s", ha="center", va="bottom", fontsize=9)

    fig2.suptitle(f"Pareto Back-Substitution Accuracy & Optimization Efficiency{banner}", fontsize=11.5)
    fig2.savefig(out_err, dpi=180)
    plt.close(fig2)


def main() -> None:
    repo = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lhs-csv", type=Path, default=repo / "data/design_samples_lhs.csv")
    parser.add_argument("--surrogate-dir", type=Path, required=True)
    parser.add_argument("--opt-dir", type=Path, required=True)
    parser.add_argument("--fig-dir", type=Path, required=True)
    parser.add_argument("--synthetic-banner", action="store_true")
    args = parser.parse_args()

    banner = "\n[SYNTHETIC PIPELINE TEST — NOT FEM/FVM]" if args.synthetic_banner else ""
    suffix = "_SYNTHETIC" if args.synthetic_banner else ""
    plot_lhs_distribution(args.lhs_csv, args.fig_dir / f"fig_06_01_lhs_distribution{suffix}.png", banner)
    plot_surrogate_comparison(args.surrogate_dir, args.fig_dir / f"fig_06_02_surrogate_comparison{suffix}.png", banner)
    plot_pareto_and_backsub(
        args.opt_dir,
        args.fig_dir / f"fig_07_01_pareto_front{suffix}.png",
        args.fig_dir / f"fig_07_02_backsub_errors{suffix}.png",
        banner,
    )
    print(f"Generated 4 Member C figures in {args.fig_dir}")


if __name__ == "__main__":
    main()
