"""Acceptance-gate tests with temporary synthetic diagnostics, never FEM data."""
import csv
import json
import math
import tempfile
import unittest
from pathlib import Path

from build_femm_model import MODEL_REVISION
from run_member_a_sweep import check_case


class SweepAcceptanceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.case = Path(self.tmp.name)
        self.meta = {"model_revision": MODEL_REVISION, "sample_id": "M0100",
                     "mesh_level": "coarse",
                     "design": {"turns": 300, "mmf_rms": 100, "frequency": 50}}
        self.diag = {"sample_id": "M0100", "mesh_level": "coarse",
                     "specified_mmf_rms_Aturn": 100,
                     "circuit_current_peak_A": math.sqrt(2) / 3,
                     "turns_each_cross_section": 300, "solver_frequency_hz": 50,
                     "B_max_T": 1, "B_rms_T": .5, "P_cu_W": .1,
                     "core_volume_m3": .01, "valid": 0,
                     "P_hyst_W": "nan", "P_eddy_W": "nan", "P_total_W": "nan"}

    def write(self, diagnostics=True):
        (self.case / "design.json").write_text(json.dumps(self.meta), encoding="utf-8")
        if diagnostics:
            with (self.case / "diagnostics.csv").open("w", newline="") as f:
                w = csv.writer(f)
                w.writerow(["quantity", "value", "unit"])
                w.writerows((k, v, "") for k, v in self.diag.items())

    def test_generation_alone_is_not_a_solve(self):
        self.write(diagnostics=False)
        with self.assertRaises(FileNotFoundError):
            check_case(self.case, 100)

    def test_legacy_revision_rejected(self):
        self.meta["model_revision"] = "legacy"
        self.write()
        with self.assertRaisesRegex(ValueError, "revision"):
            check_case(self.case, 100)

    def test_rms_in_peak_field_rejected(self):
        self.diag["circuit_current_peak_A"] = 1 / 3
        self.write()
        with self.assertRaisesRegex(ValueError, "circuit_current_peak"):
            check_case(self.case, 100)

    def test_uncalibrated_fields_accepted_without_claiming_total_loss(self):
        self.write()
        result = check_case(self.case, 100)
        self.assertEqual(result["status"], "solved_excitation_checked_loss_uncalibrated")
        self.assertNotIn("P_total_W", result)


if __name__ == "__main__":
    unittest.main()
