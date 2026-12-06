"""One-click repository check and Member C pipeline runner.

Modes:
  --mode check
      Runs offline verification across A's 11-26 EM release, DC16 handoff,
      downstream readiness audit, LHS feasibility, and Member C unit tests.
      Does NOT invoke FEMM and does NOT fabricate physical labels.
  --mode synthetic-demo
      Executes Member C's complete pipeline end-to-end on explicitly tagged
      ``SYNTHETIC_PIPELINE_TEST_NOT_FEM`` data under
      ``results/member_c_synthetic_demo/`` (never touching ``data/fem_results.csv``
      or ``data/pareto_points.csv``).
  --mode real --samples ... --results ... --ambient-c ...
      Runs Member C's complete pipeline on real labelled FEMM + coupled thermal
      results once delivered by Members A and B.
"""

from __future__ import annotations

import argparse
import csv
import importlib.util
import subprocess
import sys
from pathlib import Path

from em_model import TransformerDesign
from member_c_physics import (
    SYNTHETIC_DATA_ORIGIN,
    generate_synthetic_dataset,
    load_real_five_benchmark_summary,
)
from optimize import export_pareto_bundle, run_nsga2, select_representative_pareto, verify_backsubstitution
from check_design_space import read_space
from surrogate import SurrogateMLP, train_and_compare


def run_check_mode(repo: Path) -> None:
    print("== 1. Checking 120 LHS candidate designs ==")
    lhs_path = repo / "data/design_samples_lhs.csv"
    with lhs_path.open(newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        TransformerDesign(
            core_w=float(r["core_w"]),
            window_h=float(r["window_h"]),
            turns=int(r["turns"]),
            wire_r=float(r["wire_r"]),
            h_conv=float(r["h_conv"]),
        ).validate()
    print(f"OK: {len(rows)}/{len(rows)} LHS candidate designs are geometrically feasible.")

    print("\n== 2. Checking current 5-design A (11-26) + B (12-05) conditional summary ==")
    bench = load_real_five_benchmark_summary(repo)
    for b in bench:
        print(
            f"  {b['sample_id']}: P_total_MODEL={b['P_total_MODEL_ESTIMATE_W']:.2f} W, "
            f"cond_max_rise={b['conditional_max_rise_K']:.2f} K, "
            f"trainable={b['complete_training_label_available']}"
        )

    print("\n== 3. Running Member A EM release check ==")
    subprocess.run([sys.executable, str(repo / "code/check_member_a_em_release.py")], cwd=repo, check=True)

    print("\n== 4. Running Member C unit tests ==")
    subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "code", "-p", "test_member_c.py", "-v"],
        cwd=repo,
        check=True,
    )


def run_synthetic_demo_mode(repo: Path, seed: int = 42, epochs: int = 1200) -> None:
    base = repo / "results/member_c_synthetic_demo"
    dataset_dir = generate_synthetic_dataset(
        repo / "data/design_samples_lhs.csv",
        base / "dataset",
        seed=seed,
    )
    surrogate_dir = base / "surrogate"
    report = train_and_compare(
        dataset_dir,
        surrogate_dir,
        allow_synthetic=True,
        epochs=epochs,
        seed=seed,
    )
    print(f"Surrogate training complete ({report['data_origin']}):")
    for mode in ("pure_data", "physics_constrained"):
        t = report["models"][mode]["test"]
        print(
            f"  {mode}: P_total R2={t['P_total']['R2']:.4f} MAPE={t['P_total']['MAPE_pct']:.2f}% | "
            f"delta_T_max R2={t['delta_T_max']['R2']:.4f} MAPE={t['delta_T_max']['MAPE_pct']:.2f}%"
        )

    opt_dir = base / "optimize"
    model = SurrogateMLP.load(surrogate_dir / "physics_constrained_mlp.json")
    space = read_space(repo / "data/design_space.csv")
    res = run_nsga2(model, space, pop_size=80, generations=80, seed=seed)
    rep_x, rep_f = select_representative_pareto(res["pareto_x"], res["pareto_f"], count=15)
    paths = export_pareto_bundle(
        res["pareto_x"],
        res["pareto_f"],
        rep_x,
        rep_f,
        opt_dir,
        source_tag=SYNTHETIC_DATA_ORIGIN,
    )

    from member_c_physics import evaluate_synthetic_benchmark_model

    p_true, dt_true = evaluate_synthetic_benchmark_model(rep_x)
    syn_truth = opt_dir / "synthetic_backsub_truth_NOT_FEM.csv"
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
    back_rep = verify_backsubstitution(
        paths["rep_pred_csv"],
        syn_truth,
        ambient_c=20.0,
        outdir=opt_dir,
        surrogate_opt_time_s=res["elapsed_s"],
        total_opt_evals=res["evaluations"],
    )
    print(
        f"NSGA-II + synthetic back-sub ({back_rep['verified_count']} pts): "
        f"P_total MAPE={back_rep['metrics']['P_total']['MAPE_pct']:.2f}%, "
        f"delta_T_max MAPE={back_rep['metrics']['delta_T_max']['MAPE_pct']:.2f}%"
    )

    if importlib.util.find_spec("matplotlib") is not None:
        subprocess.run(
            [
                sys.executable,
                str(repo / "code/plot_member_c.py"),
                "--surrogate-dir",
                str(surrogate_dir),
                "--opt-dir",
                str(opt_dir),
                "--fig-dir",
                str(base / "figures"),
                "--synthetic-banner",
            ],
            cwd=repo,
            check=True,
        )
    else:
        print("Note: matplotlib not installed in current Python interpreter; skipped figure plotting.")


def run_real_mode(
    repo: Path,
    samples_csv: Path,
    results_csv: Path,
    ambient_c: float,
    outdir: Path,
    seed: int = 42,
    epochs: int = 1200,
) -> None:
    dataset_dir = outdir / "dataset"
    subprocess.run(
        [
            sys.executable,
            str(repo / "code/prepare_samples.py"),
            "prepare",
            "--samples",
            str(samples_csv),
            "--results",
            str(results_csv),
            "--ambient-c",
            str(ambient_c),
            "--seed",
            str(seed),
            "--outdir",
            str(dataset_dir),
        ],
        cwd=repo,
        check=True,
    )
    surrogate_dir = outdir / "surrogate"
    train_and_compare(dataset_dir, surrogate_dir, allow_synthetic=False, epochs=epochs, seed=seed)

    opt_dir = outdir / "optimize"
    model = SurrogateMLP.load(surrogate_dir / "physics_constrained_mlp.json")
    space = read_space(repo / "data/design_space.csv")
    res = run_nsga2(model, space, pop_size=80, generations=80, seed=seed)
    rep_x, rep_f = select_representative_pareto(res["pareto_x"], res["pareto_f"], count=15)
    export_pareto_bundle(
        res["pareto_x"],
        res["pareto_f"],
        rep_x,
        rep_f,
        opt_dir,
        source_tag="PHYSICS_CONSTRAINED_MLP_NSGA2",
    )
    print(f"Real pipeline completed in {outdir}. Submit {opt_dir / 'pareto_backsub_designs.csv'} to A/B for FEM back-substitution.")


def main() -> None:
    repo = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["check", "synthetic-demo", "real"], default="check")
    parser.add_argument("--samples", type=Path, help="Design samples CSV for --mode real")
    parser.add_argument("--results", type=Path, help="Validated FEM+thermal results CSV for --mode real")
    parser.add_argument("--ambient-c", type=float, default=20.0)
    parser.add_argument("--outdir", type=Path, default=repo / "results/member_c_baseline")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--epochs", type=int, default=1200)
    args = parser.parse_args()

    if args.mode == "check":
        run_check_mode(repo)
    elif args.mode == "synthetic-demo":
        run_synthetic_demo_mode(repo, seed=args.seed, epochs=args.epochs)
    else:
        if not args.samples or not args.results:
            parser.error("--mode real requires --samples and --results")
        run_real_mode(repo, args.samples, args.results, args.ambient_c, args.outdir, args.seed, args.epochs)


if __name__ == "__main__":
    main()
