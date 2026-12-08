"""Acceptance tests for Member C's pilot-6 thermal interface adapter.

Each test copies the published pilot directory into a temporary folder and mutates a
single field, proving that ``check_pilot6_interface`` rejects the error class it claims
to catch. No FEMM, no thermal solve, no writes to the repository.
"""

from __future__ import annotations

import csv
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

CODE = Path(__file__).resolve().parent
ROOT = CODE.parent
if str(CODE) not in sys.path:
    sys.path.insert(0, str(CODE))

import check_pilot6_interface as adapter  # noqa: E402

PILOT = ROOT / "results/thermal_core_copper_model_estimate_v1/thermal_pilot6_model_estimate_v1"


class Pilot6InterfaceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="pilot6-"))
        self.pilot = self.tmp / "pilot"
        shutil.copytree(PILOT, self.pilot)

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    # -- helpers ---------------------------------------------------------
    def run_check(self) -> dict:
        return adapter.check_pilot(self.pilot)

    def rewrite_summary(self, mutate) -> None:
        path = self.pilot / "summary.csv"
        with path.open(encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            fields = reader.fieldnames
            rows = list(reader)
        for row in rows:
            mutate(row)
        with path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows)

    def assert_failed_with(self, report: dict, needle: str) -> None:
        self.assertEqual(report["status"], "FAIL_PILOT6_INTERFACE")
        joined = " | ".join(report["failures"])
        self.assertIn(needle, joined)

    # -- baseline --------------------------------------------------------
    def test_published_pilots_pass_and_stay_development_only(self) -> None:
        report = self.run_check()
        self.assertEqual(report["status"], "PASS_PILOT6_INTERFACE_DEVELOPMENT_ONLY")
        self.assertEqual(report["checked_pilots"], 6)
        self.assertEqual(report["role"], "development_only")
        self.assertEqual(report["training_pool_size"], 0)
        self.assertEqual(report["formal_holdout_size"], 0)
        self.assertFalse(report["physical_validation_passed"])
        for case in report["cases"]:
            self.assertEqual(case["grid_rounding_mode"], "frozen_no_epsilon")
            self.assertFalse(case["complete_training_label_available"])
            self.assertFalse(case["physical_validation_passed"])
            # P_total is derived: core + full winding (active + end-turn) copper.
            self.assertAlmostEqual(
                case["P_total_model_W"],
                case["P_core_MODEL_ESTIMATE_W"] + case["P_cu_full_W"],
                places=9,
            )

    # -- version gates ---------------------------------------------------
    def test_mixed_grid_protocol_is_rejected(self) -> None:
        def mutate(row: dict) -> None:
            if row["sample_id"] == "LHS009":
                row["grid_rounding_mode"] = "epsilon_1e-12"

        self.rewrite_summary(mutate)
        self.assert_failed_with(self.run_check(), "mixed/unsupported grid protocol")

    def test_physical_validation_flag_true_is_rejected(self) -> None:
        self.rewrite_summary(lambda row: row.update(physical_validation_passed="True"))
        self.assert_failed_with(self.run_check(), "forbidden_true:physical_validation_passed")

    def test_complete_label_flag_true_is_rejected(self) -> None:
        self.rewrite_summary(lambda row: row.update(complete_training_label_available="True"))
        self.assert_failed_with(self.run_check(), "forbidden_true:complete_training_label_available")

    def test_unexpected_data_origin_is_rejected(self) -> None:
        self.rewrite_summary(lambda row: row.update(data_origin="FEMM_THERMAL_COUPLED_VALIDATED"))
        self.assert_failed_with(self.run_check(), "unexpected data_origin")

    def test_model_revision_mismatch_is_rejected(self) -> None:
        self.rewrite_summary(lambda row: row.update(course_model_version="COURSE_EM_LOSS50_V0"))
        self.assert_failed_with(self.run_check(), "course_model_version mismatch")

    # -- numeric gates ---------------------------------------------------
    def test_energy_gate_is_enforced(self) -> None:
        self.rewrite_summary(lambda row: row.update(energy_relative_error="1e-6"))
        self.assert_failed_with(self.run_check(), "energy_gate")

    def test_residual_gate_is_enforced(self) -> None:
        self.rewrite_summary(lambda row: row.update(linear_relative_residual="1e-5"))
        self.assert_failed_with(self.run_check(), "residual_gate")

    def test_mesh_1pct_flag_is_enforced(self) -> None:
        self.rewrite_summary(lambda row: row.update(mesh_1pct_criterion_passed="False"))
        self.assert_failed_with(self.run_check(), "mesh_1pct_flag_false")

    def test_acceptance_status_must_be_pass(self) -> None:
        self.rewrite_summary(lambda row: row.update(acceptance_status="FAIL"))
        self.assert_failed_with(self.run_check(), "acceptance_status:FAIL")

    def test_failure_reason_must_be_empty(self) -> None:
        self.rewrite_summary(lambda row: row.update(failure_reason="partial"))
        self.assert_failed_with(self.run_check(), "failure_reason:partial")

    def test_temperature_offset_mismatch_is_rejected(self) -> None:
        self.rewrite_summary(lambda row: row.update(conditional_T_max_C="999.0"))
        self.assert_failed_with(self.run_check(), "temperature_unit_or_offset")

    # -- accounting ------------------------------------------------------
    def test_loss_accounting_mismatch_vs_member_a_is_rejected(self) -> None:
        def mutate(row: dict) -> None:
            if row["sample_id"] == "LHS082":
                row["P_cu_end_unmapped_W"] = "0.5"

        self.rewrite_summary(mutate)
        self.assert_failed_with(self.run_check(), "loss_accounting_vs_A")

    def test_h_conv_must_match_h_outer(self) -> None:
        self.rewrite_summary(lambda row: row.update(h_outer_W_m2K="10.0"))
        self.assert_failed_with(self.run_check(), "h_conv_vs_h_outer_mismatch")

    def test_summary_must_match_fine_mesh_table(self) -> None:
        def mutate(row: dict) -> None:
            if row["sample_id"] == "LHS095":
                row["cells"] = "12345"

        self.rewrite_summary(mutate)
        self.assert_failed_with(self.run_check(), "summary_vs_mesh_table:cells")

    # -- structure -------------------------------------------------------
    def test_missing_pilot_directory_is_rejected(self) -> None:
        shutil.rmtree(self.pilot / "LHS114")
        report = self.run_check()
        self.assertEqual(report["status"], "FAIL_PILOT6_INTERFACE")

    def test_objective_csv_is_derived_and_marked_development(self) -> None:
        report = self.run_check()
        out = self.tmp / "objectives.csv"
        adapter.write_objectives(report, out)
        with out.open(encoding="utf-8", newline="") as handle:
            rows = list(csv.DictReader(handle))
        self.assertEqual(len(rows), 6)
        for row in rows:
            self.assertEqual(row["reserved_role"], "development_only")
            self.assertEqual(row["complete_training_label_available"], "False")
            self.assertEqual(row["physical_validation_passed"], "False")


if __name__ == "__main__":
    unittest.main()
