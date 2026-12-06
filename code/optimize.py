"""NSGA-II multi-objective optimization and Pareto back-substitution for Member C.

Optimizes:
    min [P_total(x), delta_T_max(x)]
subject to:
    - Variable bounds from data/design_space.csv (turns integer)
    - Winding slot & window clearance constraints from em_model.TransformerDesign
    - Optional current-density and temperature-rise limits (--j-lim, --dt-lim)
    - Optional fixed cooling scenario (--fix-h-conv)

Also selects 10-20 representative Pareto points, exports FEM-ready back-substitution
design tables, and provides ``verify`` to compute back-substitution errors and
surrogate-vs-FEM efficiency comparisons.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import time
from pathlib import Path
from typing import Any

import numpy as np

from check_design_space import read_space
from em_model import TransformerDesign
from member_c_physics import (
    SYNTHETIC_DATA_ORIGIN,
    evaluate_synthetic_benchmark_model,
)
from prepare_samples import DESIGN_FIELDS, VARIABLES
from surrogate import SurrogateMLP, regression_metrics


def evaluate_constraint_violation(
    x_raw: np.ndarray,
    bounds_low: np.ndarray,
    bounds_high: np.ndarray,
    j_lim: float | None = None,
    dt_lim: float | None = None,
    pred_f: np.ndarray | None = None,
) -> np.ndarray:
    """Compute total normalized constraint violation (>= 0; 0 means feasible)."""
    arr = np.asarray(x_raw, dtype=float)
    n = arr.shape[0]
    viol = np.zeros(n, dtype=float)

    # Box bounds violation
    for j in range(5):
        span = max(bounds_high[j] - bounds_low[j], 1e-12)
        viol += np.maximum(0.0, bounds_low[j] - arr[:, j]) / span
        viol += np.maximum(0.0, arr[:, j] - bounds_high[j]) / span

    for i in range(n):
        d = TransformerDesign(
            core_w=float(arr[i, 0]),
            window_h=float(arr[i, 1]),
            turns=int(round(float(arr[i, 2]))),
            wire_r=float(arr[i, 3]),
            h_conv=float(arr[i, 4]),
            mmf_rms=50.0,
            secondary_current_ratio=0.0,
        )
        # Normalized packing constraint: wire_pack_thickness <= side_radial_build
        pack_excess = max(0.0, d.wire_pack_thickness - d.side_radial_build)
        viol[i] += pack_excess / max(d.side_radial_build, 1e-9)
        # Normalized window clearance constraint
        win_excess = max(0.0, d.radial_build + 2.0 * d.clearance - d.window_w)
        viol[i] += win_excess / max(d.window_w, 1e-9)
        if j_lim is not None:
            j_excess = max(0.0, d.current_density - j_lim)
            viol[i] += j_excess / max(j_lim, 1e-9)

    if dt_lim is not None and pred_f is not None:
        viol += np.maximum(0.0, pred_f[:, 1] - dt_lim) / max(dt_lim, 1e-9)

    return viol


def dominates(f_a: np.ndarray, cv_a: float, f_b: np.ndarray, cv_b: float) -> bool:
    """Deb's constrained-domination operator (minimization)."""
    if cv_a <= 0.0 and cv_b > 0.0:
        return True
    if cv_a > 0.0 and cv_b <= 0.0:
        return False
    if cv_a > 0.0 and cv_b > 0.0:
        return cv_a < cv_b
    return bool(np.all(f_a <= f_b) and np.any(f_a < f_b))


def fast_non_dominated_sort(f: np.ndarray, cv: np.ndarray) -> tuple[list[list[int]], np.ndarray]:
    """Return Pareto fronts (list of index lists) and rank array."""
    n = f.shape[0]
    dom_sets: list[list[int]] = [[] for _ in range(n)]
    dom_counts = np.zeros(n, dtype=int)
    ranks = np.full(n, n, dtype=int)
    fronts: list[list[int]] = [[]]

    for p in range(n):
        for q in range(p + 1, n):
            if dominates(f[p], float(cv[p]), f[q], float(cv[q])):
                dom_sets[p].append(q)
                dom_counts[q] += 1
            elif dominates(f[q], float(cv[q]), f[p], float(cv[p])):
                dom_sets[q].append(p)
                dom_counts[p] += 1
        if dom_counts[p] == 0:
            ranks[p] = 0
            fronts[0].append(p)

    i = 0
    while fronts[i]:
        next_front: list[int] = []
        for p in fronts[i]:
            for q in dom_sets[p]:
                dom_counts[q] -= 1
                if dom_counts[q] == 0:
                    ranks[q] = i + 1
                    next_front.append(q)
        i += 1
        fronts.append(next_front)

    if not fronts[-1]:
        fronts.pop()
    return fronts, ranks


def crowding_distance(f: np.ndarray, front: list[int]) -> dict[int, float]:
    """Compute crowding distance for individuals in a single front."""
    dist = {idx: 0.0 for idx in front}
    if len(front) <= 2:
        for idx in front:
            dist[idx] = float("inf")
        return dist

    m_obj = f.shape[1]
    for m in range(m_obj):
        sorted_idx = sorted(front, key=lambda idx: float(f[idx, m]))
        dist[sorted_idx[0]] = float("inf")
        dist[sorted_idx[-1]] = float("inf")
        f_min = float(f[sorted_idx[0], m])
        f_max = float(f[sorted_idx[-1], m])
        span = f_max - f_min
        if span <= 1e-15:
            continue
        for k in range(1, len(sorted_idx) - 1):
            if math.isinf(dist[sorted_idx[k]]):
                continue
            prev_val = float(f[sorted_idx[k - 1], m])
            next_val = float(f[sorted_idx[k + 1], m])
            dist[sorted_idx[k]] += (next_val - prev_val) / span
    return dist


def _sbx_and_mutation(
    p1: np.ndarray,
    p2: np.ndarray,
    low: np.ndarray,
    high: np.ndarray,
    rng: np.random.Generator,
    eta_c: float = 15.0,
    eta_m: float = 20.0,
    pc: float = 0.9,
    pm: float = 0.2,
    fixed_mask: np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    c1, c2 = p1.copy(), p2.copy()
    dim = len(low)
    if rng.random() < pc:
        for j in range(dim):
            if fixed_mask is not None and fixed_mask[j]:
                continue
            if abs(p1[j] - p2[j]) <= 1e-14:
                continue
            if rng.random() <= 0.5:
                y1 = min(p1[j], p2[j])
                y2 = max(p1[j], p2[j])
                u = rng.random()
                beta = 1.0 + (2.0 * (y1 - low[j]) / (y2 - y1))
                alpha = 2.0 - beta ** (-(eta_c + 1.0))
                if u <= 1.0 / alpha:
                    betaq = (u * alpha) ** (1.0 / (eta_c + 1.0))
                else:
                    betaq = (1.0 / (2.0 - u * alpha)) ** (1.0 / (eta_c + 1.0))
                ch1 = 0.5 * ((y1 + y2) - betaq * (y2 - y1))

                beta = 1.0 + (2.0 * (high[j] - y2) / (y2 - y1))
                alpha = 2.0 - beta ** (-(eta_c + 1.0))
                if u <= 1.0 / alpha:
                    betaq = (u * alpha) ** (1.0 / (eta_c + 1.0))
                else:
                    betaq = (1.0 / (2.0 - u * alpha)) ** (1.0 / (eta_c + 1.0))
                ch2 = 0.5 * ((y1 + y2) + betaq * (y2 - y1))

                if p1[j] <= p2[j]:
                    c1[j], c2[j] = ch1, ch2
                else:
                    c1[j], c2[j] = ch2, ch1

    for child in (c1, c2):
        for j in range(dim):
            if fixed_mask is not None and fixed_mask[j]:
                continue
            if rng.random() < pm:
                span = high[j] - low[j]
                if span <= 1e-14:
                    continue
                delta1 = (child[j] - low[j]) / span
                delta2 = (high[j] - child[j]) / span
                u = rng.random()
                mut_pow = 1.0 / (eta_m + 1.0)
                if u < 0.5:
                    xy = 1.0 - delta1
                    val = 2.0 * u + (1.0 - 2.0 * u) * (xy ** (eta_m + 1.0))
                    deltaq = val ** mut_pow - 1.0
                else:
                    xy = 1.0 - delta2
                    val = 2.0 * (1.0 - u) + 2.0 * (u - 0.5) * (xy ** (eta_m + 1.0))
                    deltaq = 1.0 - val ** mut_pow
                child[j] = child[j] + deltaq * span
        np.clip(child, low, high, out=child)
        child[2] = float(int(round(child[2])))
    return c1, c2


def run_nsga2(
    model: SurrogateMLP,
    space: dict[str, tuple[float, float]],
    pop_size: int = 80,
    generations: int = 80,
    seed: int = 42,
    fixed_h_conv: float | None = None,
    j_lim: float | None = None,
    dt_lim: float | None = None,
) -> dict[str, Any]:
    """Run constrained NSGA-II using a trained SurrogateMLP."""
    t0 = time.perf_counter()
    rng = np.random.default_rng(seed)

    low = np.array([space[v][0] for v in VARIABLES], dtype=float)
    high = np.array([space[v][1] for v in VARIABLES], dtype=float)
    fixed_mask = np.zeros(5, dtype=bool)
    if fixed_h_conv is not None:
        low[4] = fixed_h_conv
        high[4] = fixed_h_conv
        fixed_mask[4] = True

    # Initialize population within bounds (LHS-like stratified start for diversity)
    pop = np.zeros((pop_size, 5), dtype=float)
    for j in range(5):
        if fixed_mask[j]:
            pop[:, j] = fixed_h_conv
        else:
            perm = rng.permutation(pop_size)
            u = (perm + rng.random(pop_size)) / pop_size
            pop[:, j] = low[j] + u * (high[j] - low[j])
    pop[:, 2] = np.round(pop[:, 2])

    f_pop = model.predict(pop)
    cv_pop = evaluate_constraint_violation(pop, low, high, j_lim=j_lim, dt_lim=dt_lim, pred_f=f_pop)
    fronts, ranks = fast_non_dominated_sort(f_pop, cv_pop)
    crowd = {}
    for fr in fronts:
        crowd.update(crowding_distance(f_pop, fr))

    for _gen in range(generations):
        # Binary tournament selection
        def _select_one() -> int:
            a, b = int(rng.integers(0, pop_size)), int(rng.integers(0, pop_size))
            if ranks[a] < ranks[b]:
                return a
            if ranks[b] < ranks[a]:
                return b
            return a if crowd.get(a, 0.0) >= crowd.get(b, 0.0) else b

        offspring = []
        while len(offspring) < pop_size:
            i1, i2 = _select_one(), _select_one()
            c1, c2 = _sbx_and_mutation(
                pop[i1], pop[i2], low, high, rng, fixed_mask=fixed_mask
            )
            offspring.append(c1)
            if len(offspring) < pop_size:
                offspring.append(c2)
        off_arr = np.asarray(offspring, dtype=float)

        combined_x = np.vstack([pop, off_arr])
        combined_f = model.predict(combined_x)
        combined_cv = evaluate_constraint_violation(
            combined_x, low, high, j_lim=j_lim, dt_lim=dt_lim, pred_f=combined_f
        )
        comb_fronts, _ = fast_non_dominated_sort(combined_f, combined_cv)

        next_idx: list[int] = []
        for fr in comb_fronts:
            if len(next_idx) + len(fr) <= pop_size:
                next_idx.extend(fr)
            else:
                cd = crowding_distance(combined_f, fr)
                fr_sorted = sorted(fr, key=lambda idx: cd[idx], reverse=True)
                next_idx.extend(fr_sorted[: pop_size - len(next_idx)])
                break

        pop = combined_x[next_idx]
        f_pop = combined_f[next_idx]
        cv_pop = combined_cv[next_idx]
        fronts, ranks = fast_non_dominated_sort(f_pop, cv_pop)
        crowd = {}
        for fr in fronts:
            crowd.update(crowding_distance(f_pop, fr))

    elapsed_s = time.perf_counter() - t0
    feasible_mask = cv_pop <= 0.0
    front0 = [idx for idx in fronts[0] if feasible_mask[idx]]
    if not front0:
        raise RuntimeError("No feasible Pareto solutions found; relax optional limits or increase generations")

    # Sort front0 by P_total ascending and deduplicate nearly identical decision vectors
    front0_sorted = sorted(front0, key=lambda idx: float(f_pop[idx, 0]))
    pareto_x = pop[front0_sorted]
    pareto_f = f_pop[front0_sorted]

    # Verify every Pareto point passes TransformerDesign.validate()
    for row in pareto_x:
        TransformerDesign(
            core_w=float(row[0]),
            window_h=float(row[1]),
            turns=int(round(float(row[2]))),
            wire_r=float(row[3]),
            h_conv=float(row[4]),
            mmf_rms=50.0,
            secondary_current_ratio=0.0,
        ).validate()

    return {
        "pareto_x": pareto_x,
        "pareto_f": pareto_f,
        "population_x": pop,
        "population_f": f_pop,
        "population_feasible": feasible_mask,
        "elapsed_s": elapsed_s,
        "evaluations": pop_size * (generations + 1),
    }


def select_representative_pareto(
    pareto_x: np.ndarray,
    pareto_f: np.ndarray,
    count: int = 15,
) -> tuple[np.ndarray, np.ndarray]:
    """Select ``count`` evenly spaced representative points along the Pareto front."""
    n = pareto_f.shape[0]
    if n <= count:
        return pareto_x.copy(), pareto_f.copy()

    # Normalized arc-length along the sorted Pareto front
    f_min = np.min(pareto_f, axis=0)
    f_max = np.max(pareto_f, axis=0)
    span = np.where((f_max - f_min) > 1e-12, f_max - f_min, 1.0)
    f_norm = (pareto_f - f_min) / span
    diffs = np.linalg.norm(np.diff(f_norm, axis=0), axis=1)
    arc = np.concatenate([[0.0], np.cumsum(diffs)])
    total_arc = float(arc[-1])
    if total_arc <= 1e-12:
        chosen = np.linspace(0, n - 1, count, dtype=int)
        return pareto_x[chosen], pareto_f[chosen]

    targets = np.linspace(0.0, total_arc, count)
    chosen_indices: list[int] = []
    for t in targets:
        order = np.argsort(np.abs(arc - t))
        for idx in order:
            if int(idx) not in chosen_indices:
                chosen_indices.append(int(idx))
                break
    chosen_indices.sort()
    return pareto_x[chosen_indices], pareto_f[chosen_indices]


def export_pareto_bundle(
    pareto_x: np.ndarray,
    pareto_f: np.ndarray,
    rep_x: np.ndarray,
    rep_f: np.ndarray,
    outdir: Path,
    source_tag: str,
    prefix: str = "PARETO",
) -> dict[str, Path]:
    """Export pareto_points.csv (data/README.md schema) and back-sub candidate designs."""
    outdir.mkdir(parents=True, exist_ok=True)
    pareto_csv = outdir / "pareto_points.csv"
    with pareto_csv.open("w", newline="", encoding="utf-8") as f:
        fields = ["sample_id", "x_1", "x_2", "x_3", "x_4", "x_5", "P_total", "delta_T_max", "source"]
        writer = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        for i, (xr, fr) in enumerate(zip(pareto_x, pareto_f), start=1):
            writer.writerow(
                {
                    "sample_id": f"{prefix}{i:03d}",
                    "x_1": f"{xr[0]:.6f}",
                    "x_2": f"{xr[1]:.6f}",
                    "x_3": int(round(float(xr[2]))),
                    "x_4": f"{xr[3]:.6f}",
                    "x_5": f"{xr[4]:.4f}",
                    "P_total": f"{fr[0]:.6f}",
                    "delta_T_max": f"{fr[1]:.6f}",
                    "source": source_tag,
                }
            )

    backsub_designs_csv = outdir / "pareto_backsub_designs.csv"
    rep_pred_csv = outdir / "pareto_representative_predictions.csv"
    with backsub_designs_csv.open("w", newline="", encoding="utf-8") as fb, rep_pred_csv.open(
        "w", newline="", encoding="utf-8"
    ) as fp:
        w_b = csv.DictWriter(fb, fieldnames=list(DESIGN_FIELDS), lineterminator="\n")
        w_b.writeheader()
        w_p = csv.DictWriter(
            fp,
            fieldnames=[*DESIGN_FIELDS, "P_total_pred", "delta_T_max_pred", "source"],
            lineterminator="\n",
        )
        w_p.writeheader()
        for i, (xr, fr) in enumerate(zip(rep_x, rep_f), start=1):
            d = TransformerDesign(
                core_w=float(xr[0]),
                window_h=float(xr[1]),
                turns=int(round(float(xr[2]))),
                wire_r=float(xr[3]),
                h_conv=float(xr[4]),
                mmf_rms=50.0,
                secondary_current_ratio=0.0,
            )
            sid = f"P_REP{i:02d}"
            row = d.design_row(sid)
            w_b.writerow(row)
            w_p.writerow(
                {
                    **row,
                    "P_total_pred": f"{fr[0]:.6f}",
                    "delta_T_max_pred": f"{fr[1]:.6f}",
                    "source": source_tag,
                }
            )
    return {
        "pareto_csv": pareto_csv,
        "backsub_designs_csv": backsub_designs_csv,
        "rep_pred_csv": rep_pred_csv,
    }


def verify_backsubstitution(
    rep_pred_csv: Path,
    truth_csv: Path,
    ambient_c: float,
    outdir: Path,
    surrogate_opt_time_s: float,
    total_opt_evals: int,
    single_fem_seconds: float = 120.0,
) -> dict[str, Any]:
    """Compare surrogate Pareto predictions against FEM/FVM (or marked synthetic) truth."""
    with rep_pred_csv.open(newline="", encoding="utf-8-sig") as f:
        preds = {r["sample_id"]: r for r in csv.DictReader(f)}
    with truth_csv.open(newline="", encoding="utf-8-sig") as f:
        truths = {r["sample_id"]: r for r in csv.DictReader(f)}

    rows_out = []
    y_true_list = []
    y_pred_list = []
    for sid, pr in sorted(preds.items()):
        tr = truths.get(sid)
        if tr is None or tr.get("valid") != "1":
            continue
        p_t = float(tr["P_total"])
        dt_t = float(tr["delta_T_max"]) if "delta_T_max" in tr else float(tr["T_max"]) - ambient_c
        p_p = float(pr["P_total_pred"])
        dt_p = float(pr["delta_T_max_pred"])
        y_true_list.append([p_t, dt_t])
        y_pred_list.append([p_p, dt_p])
        rows_out.append(
            {
                "sample_id": sid,
                "P_total_pred": p_p,
                "P_total_true": p_t,
                "P_total_rel_err_pct": abs(p_p - p_t) / max(abs(p_t), 1e-12) * 100.0,
                "delta_T_max_pred": dt_p,
                "delta_T_max_true": dt_t,
                "delta_T_max_rel_err_pct": abs(dt_p - dt_t) / max(abs(dt_t), 1e-12) * 100.0,
                "source": pr["source"],
            }
        )

    if not rows_out:
        raise ValueError("No valid matching back-substitution rows found")

    y_true_arr = np.asarray(y_true_list, dtype=float)
    y_pred_arr = np.asarray(y_pred_list, dtype=float)
    metrics = regression_metrics(y_true_arr, y_pred_arr)

    direct_fem_est_s = total_opt_evals * single_fem_seconds
    speedup = direct_fem_est_s / max(surrogate_opt_time_s, 1e-6)
    report = {
        "verified_count": len(rows_out),
        "source": rows_out[0]["source"],
        "metrics": metrics,
        "efficiency_comparison": {
            "nsga2_evaluations": total_opt_evals,
            "surrogate_nsga2_wall_s": surrogate_opt_time_s,
            "assumed_single_fem_thermal_coupled_s": single_fem_seconds,
            "estimated_direct_fem_nsga2_s": direct_fem_est_s,
            "search_phase_speedup": speedup,
            "note": (
                "Search-phase speedup excludes initial offline sample-library generation "
                "(120 FEM+thermal evaluations); full-budget comparison must count offline samples."
            ),
        },
    }

    outdir.mkdir(parents=True, exist_ok=True)
    with (outdir / "backsub_comparison.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows_out[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows_out)
    (outdir / "backsub_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return report


def main() -> None:
    repo = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    run_p = sub.add_parser("run", help="run NSGA-II on a trained surrogate")
    run_p.add_argument("--model", type=Path, required=True)
    run_p.add_argument("--space", type=Path, default=repo / "data/design_space.csv")
    run_p.add_argument("--outdir", type=Path, required=True)
    run_p.add_argument("--pop-size", type=int, default=80)
    run_p.add_argument("--generations", type=int, default=80)
    run_p.add_argument("--num-rep", type=int, default=15)
    run_p.add_argument("--seed", type=int, default=42)
    run_p.add_argument("--fix-h-conv", type=float, default=None)
    run_p.add_argument("--j-lim", type=float, default=None)
    run_p.add_argument("--dt-lim", type=float, default=None)
    run_p.add_argument("--source-tag", type=str, default="SURROGATE_NSGA2")
    run_p.add_argument(
        "--synthetic-backsub-check",
        action="store_true",
        help="Also run marked synthetic back-sub verification against synthetic model",
    )

    ver_p = sub.add_parser("verify", help="verify Pareto representative points against FEM/FVM CSV")
    ver_p.add_argument("--rep-pred", type=Path, required=True)
    ver_p.add_argument("--truth-csv", type=Path, required=True)
    ver_p.add_argument("--ambient-c", type=float, default=20.0)
    ver_p.add_argument("--outdir", type=Path, required=True)
    ver_p.add_argument("--opt-time-s", type=float, default=0.5)
    ver_p.add_argument("--evals", type=int, default=6480)
    ver_p.add_argument("--single-fem-s", type=float, default=120.0)

    args = parser.parse_args()
    if args.command == "run":
        model = SurrogateMLP.load(args.model)
        space = read_space(args.space)
        res = run_nsga2(
            model,
            space,
            pop_size=args.pop_size,
            generations=args.generations,
            seed=args.seed,
            fixed_h_conv=args.fix_h_conv,
            j_lim=args.j_lim,
            dt_lim=args.dt_lim,
        )
        rep_x, rep_f = select_representative_pareto(
            res["pareto_x"], res["pareto_f"], count=args.num_rep
        )
        paths = export_pareto_bundle(
            res["pareto_x"],
            res["pareto_f"],
            rep_x,
            rep_f,
            args.outdir,
            source_tag=args.source_tag,
        )
        summary = {
            "pareto_count": int(res["pareto_x"].shape[0]),
            "representative_count": int(rep_x.shape[0]),
            "elapsed_s": res["elapsed_s"],
            "evaluations": res["evaluations"],
            "source_tag": args.source_tag,
            "P_total_range_W": [float(res["pareto_f"][:, 0].min()), float(res["pareto_f"][:, 0].max())],
            "delta_T_max_range_K": [float(res["pareto_f"][:, 1].min()), float(res["pareto_f"][:, 1].max())],
        }
        (args.outdir / "optimize_summary.json").write_text(
            json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        print(
            f"NSGA-II finished in {res['elapsed_s']:.3f}s ({res['evaluations']} evals): "
            f"{summary['pareto_count']} Pareto solutions, {summary['representative_count']} representative points."
        )

        if args.synthetic_backsub_check:
            p_true, dt_true = evaluate_synthetic_benchmark_model(rep_x)
            syn_truth = args.outdir / "synthetic_backsub_truth_NOT_FEM.csv"
            with syn_truth.open("w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(
                    f, fieldnames=["sample_id", "valid", "P_total", "delta_T_max", "data_origin"], lineterminator="\n"
                )
                w.writeheader()
                for i, (pt, dt) in enumerate(zip(p_true, dt_true), start=1):
                    w.writerow(
                        {
                            "sample_id": f"P_REP{i:02d}",
                            "valid": "1",
                            "P_total": f"{pt:.8f}",
                            "delta_T_max": f"{dt:.8f}",
                            "data_origin": SYNTHETIC_DATA_ORIGIN,
                        }
                    )
            rep_report = verify_backsubstitution(
                paths["rep_pred_csv"],
                syn_truth,
                ambient_c=20.0,
                outdir=args.outdir,
                surrogate_opt_time_s=res["elapsed_s"],
                total_opt_evals=res["evaluations"],
            )
            m_p = rep_report["metrics"]["P_total"]
            m_t = rep_report["metrics"]["delta_T_max"]
            print(
                f"[SYNTHETIC BACKSUB CHECK] P_total MAPE={m_p['MAPE_pct']:.2f}% (MaxRE={m_p['MaxRE_pct']:.2f}%) | "
                f"delta_T_max MAPE={m_t['MAPE_pct']:.2f}% (MaxRE={m_t['MaxRE_pct']:.2f}%)"
            )
    else:
        report = verify_backsubstitution(
            args.rep_pred,
            args.truth_csv,
            ambient_c=args.ambient_c,
            outdir=args.outdir,
            surrogate_opt_time_s=args.opt_time_s,
            total_opt_evals=args.evals,
            single_fem_seconds=args.single_fem_s,
        )
        print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
