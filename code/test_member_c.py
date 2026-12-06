"""Unit and integration tests for Member C modules."""

from __future__ import annotations

import csv
import json
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

CODE_DIR = Path(__file__).resolve().parent
REPO_ROOT = CODE_DIR.parent
if str(CODE_DIR) not in sys.path:
    sys.path.insert(0, str(CODE_DIR))

from check_design_space import read_space
from em_model import TransformerDesign
from member_c_physics import (
    SYNTHETIC_DATA_ORIGIN,
    compute_physics_features,
    evaluate_synthetic_benchmark_model,
    generate_synthetic_dataset,
    load_prepared_dataset,
    load_real_five_benchmark_summary,
)
from optimize import (
    crowding_distance,
    fast_non_dominated_sort,
    run_nsga2,
    select_representative_pareto,
    verify_backsubstitution,
)
from prepare_samples import join_labels, latin_hypercube, split_ids
from surrogate import SurrogateMLP, regression_metrics, train_and_compare


class TestMemberCPipeline(unittest.TestCase):
    def test_lhs_and_split_determinism_and_quality_gate(self) -> None:
        space = read_space(REPO_ROOT / "data/design_space.csv")
        rows_a = latin_hypercube(space, count=20, seed=42)
        rows_b = latin_hypercube(space, count=20, seed=42)
        self.assertEqual(rows_a, rows_b)
        self.assertEqual(len(rows_a), 20)

        designs = {r["sample_id"]: {k: str(v) for k, v in r.items()} for r in rows_a}
        results = {
            r["sample_id"]: {"sample_id": r["sample_id"], "valid": "1", "P_total": "90.0", "T_max": "65.0"}
            for r in rows_a
        }
        results["LHS001"]["valid"] = "0"
        results["LHS002"]["P_total"] = "nan"
        results["LHS003"]["T_max"] = "15.0"  # below ambient 20 C

        eligible, quality = join_labels(designs, results, ambient_c=20.0)
        self.assertEqual(len(eligible), 17)
        q_map = {q["sample_id"]: q for q in quality}
        self.assertEqual(q_map["LHS001"]["reason"], "valid_not_1")
        self.assertEqual(q_map["LHS002"]["reason"], "invalid_total_loss")
        self.assertEqual(q_map["LHS003"]["reason"], "invalid_max_temperature")

        splits = split_ids([r["sample_id"] for r in eligible], seed=42)
        split_sets = {s: set() for s in ("train", "validation", "test")}
        for row in splits:
            split_sets[row["split"]].add(row["sample_id"])
        self.assertEqual(len(split_sets["train"] & split_sets["test"]), 0)
        self.assertEqual(len(split_sets["train"] & split_sets["validation"]), 0)
        self.assertEqual(len(split_sets["validation"] & split_sets["test"]), 0)

    def test_physics_features_and_synthetic_provenance_guard(self) -> None:
        x = np.array([[0.12, 0.24, 300, 0.001, 10.0], [0.16, 0.35, 500, 0.0012, 25.0]])
        feats = compute_physics_features(x)
        self.assertEqual(feats.shape, (2, 12))
        self.assertTrue(np.all(np.isfinite(feats)))
        self.assertGreater(feats[1, 5], feats[0, 5])  # larger core -> larger core volume
        self.assertLess(feats[1, 7], feats[0, 7])     # larger h*A -> smaller 1/(h*A)

        with tempfile.TemporaryDirectory() as tmp:
            ds_dir = generate_synthetic_dataset(
                REPO_ROOT / "data/design_samples_lhs.csv",
                Path(tmp) / "syn_ds",
                seed=42,
            )
            with self.assertRaises(ValueError):
                load_prepared_dataset(ds_dir, allow_synthetic=False)
            x_raw, y_true, ids, split_map, meta = load_prepared_dataset(ds_dir, allow_synthetic=True)
            self.assertEqual(meta["data_origin"], SYNTHETIC_DATA_ORIGIN)
            self.assertFalse(meta["usable_for_physical_claims"])
            self.assertEqual(len(ids), 120)
            self.assertEqual(x_raw.shape, (120, 5))
            self.assertEqual(y_true.shape, (120, 2))
            self.assertEqual(sum(v == "train" for v in split_map.values()), 84)

    def test_real_five_benchmark_remains_marked_incomplete(self) -> None:
        bench = load_real_five_benchmark_summary(REPO_ROOT)
        self.assertEqual(len(bench), 5)
        for row in bench:
            self.assertFalse(row["complete_training_label_available"])
            self.assertFalse(row["usable_for_physical_temperature_prediction"])

    def test_surrogate_physics_beats_or_matches_and_nsga2_backsub(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            ds_dir = generate_synthetic_dataset(
                REPO_ROOT / "data/design_samples_lhs.csv",
                tmp_path / "ds",
                seed=42,
            )
            surr_dir = tmp_path / "surr"
            report = train_and_compare(
                ds_dir, surr_dir, allow_synthetic=True, epochs=450, seed=42
            )
            phys_test = report["models"]["physics_constrained"]["test"]
            self.assertGreater(phys_test["P_total"]["R2"], 0.98)
            self.assertGreater(phys_test["delta_T_max"]["R2"], 0.97)
            cons = report["models"]["physics_constrained"]["test_physics_consistency"]
            self.assertEqual(cons["positivity_rate_pct"], 100.0)
            self.assertEqual(cons["convective_energy_lb_rate_pct"], 100.0)

            model = SurrogateMLP.load(surr_dir / "physics_constrained_mlp.json")
            space = read_space(REPO_ROOT / "data/design_space.csv")
            res = run_nsga2(model, space, pop_size=30, generations=25, seed=42)
            self.assertGreater(res["pareto_x"].shape[0], 5)
            rep_x, rep_f = select_representative_pareto(res["pareto_x"], res["pareto_f"], count=10)
            self.assertEqual(rep_x.shape[0], 10)
            for row in rep_x:
                TransformerDesign(
                    float(row[0]), float(row[1]), int(round(float(row[2]))), float(row[3]), float(row[4]), mmf_rms=50.0
                ).validate()

            # Verify back-substitution metric helper
            opt_dir = tmp_path / "opt"
            opt_dir.mkdir(parents=True, exist_ok=True)
            rep_csv = opt_dir / "rep.csv"
            truth_csv = opt_dir / "truth.csv"
            p_true, dt_true = evaluate_synthetic_benchmark_model(rep_x)
            with rep_csv.open("w", newline="", encoding="utf-8") as fr, truth_csv.open(
                "w", newline="", encoding="utf-8"
            ) as ft:
                wr = csv.DictWriter(fr, fieldnames=["sample_id", "P_total_pred", "delta_T_max_pred", "source"])
                wt = csv.DictWriter(ft, fieldnames=["sample_id", "valid", "P_total", "delta_T_max"])
                wr.writeheader()
                wt.writeheader()
                for i, (rf, pt, dt) in enumerate(zip(rep_f, p_true, dt_true), start=1):
                    sid = f"P_REP{i:02d}"
                    wr.writerow({"sample_id": sid, "P_total_pred": rf[0], "delta_T_max_pred": rf[1], "source": "TEST"})
                    wt.writerow({"sample_id": sid, "valid": "1", "P_total": pt, "delta_T_max": dt})

            back_rep = verify_backsubstitution(
                rep_csv, truth_csv, ambient_c=20.0, outdir=opt_dir, surrogate_opt_time_s=0.5, total_opt_evals=780
            )
            self.assertEqual(back_rep["verified_count"], 10)
            self.assertLess(back_rep["metrics"]["delta_T_max"]["MAPE_pct"], 10.0)

    def test_non_dominated_sort_and_metrics(self) -> None:
        f = np.array([[1.0, 5.0], [2.0, 3.0], [4.0, 1.0], [3.0, 4.0]])
        cv = np.zeros(4)
        fronts, ranks = fast_non_dominated_sort(f, cv)
        self.assertEqual(set(fronts[0]), {0, 1, 2})
        self.assertEqual(fronts[1], [3])
        self.assertEqual(ranks[3], 1)
        cd = crowding_distance(f, fronts[0])
        self.assertTrue(np.isinf(cd[0]) and np.isinf(cd[2]))
        self.assertGreater(cd[1], 0.0)
        m = regression_metrics(np.array([[10.0, 20.0], [20.0, 40.0]]), np.array([[11.0, 18.0], [19.0, 42.0]]))
        self.assertAlmostEqual(m["P_total"]["RMSE"], 1.0)
        self.assertAlmostEqual(m["delta_T_max"]["RMSE"], 2.0)


if __name__ == "__main__":
    unittest.main()
