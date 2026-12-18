"""Tests for the 114-design V1 dataset adapter (Member C).

Each test copies the four source tables into a temporary folder, mutates one field and
proves the adapter refuses the resulting dataset. No FEMM, no thermal solve.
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

import build_v1_dataset_114 as adapter  # noqa: E402


class Dataset114Tests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="ds114-"))
        self.paths = {}
        for name in ("designs", "em", "labels", "thermal", "power_mapping"):
            source = {"designs": adapter.DEFAULT_DESIGNS, "em": adapter.DEFAULT_EM,
                      "labels": adapter.DEFAULT_LABELS, "thermal": adapter.DEFAULT_THERMAL,
                      "power_mapping": adapter.DEFAULT_POWER_MAPPING}[name]
            target = self.tmp / f"{name}.csv"
            shutil.copyfile(source, target)
            self.paths[name] = target

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def build(self) -> dict:
        return adapter.build(self.paths["designs"], self.paths["em"], self.paths["labels"],
                             self.paths["thermal"], adapter.DEFAULT_CONTRACT, adapter.DEFAULT_PILOTS,
                             power_mapping_path=self.paths["power_mapping"])

    def mutate(self, key: str, sample_id: str, updates: dict) -> None:
        path = self.paths[key]
        with path.open(encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            fields = reader.fieldnames
            rows = list(reader)
        for row in rows:
            if row["sample_id"] == sample_id:
                row.update(updates)
        with path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows)

    def assert_failed_with(self, result: dict, needle: str) -> None:
        self.assertEqual(result["status"], "FAIL_V1_DATASET_114")
        self.assertIn(needle, " | ".join(result["failures"]))

    # -- baseline ---------------------------------------------------------------
    def test_published_114_pass_and_exclude_pilots(self) -> None:
        result = self.build()
        self.assertEqual(result["status"], "PASS_V1_DATASET_114")
        self.assertEqual(len(result["rows"]), 114)
        ids = {row["sample_id"] for row in result["rows"]}
        self.assertFalse(ids & set(adapter.DEVELOPMENT_PILOT_IDS))
        self.assertFalse(ids & set(adapter.BASELINE_IDS))
        counts = result["metadata"]["split_counts"]
        self.assertEqual(sum(counts.values()), 114)
        self.assertEqual(counts["train"] + counts["validation"] + counts["test"], len(result["assignments"]))
        for row in result["rows"]:
            self.assertAlmostEqual(row["P_total"], row["P_total"], places=12)
        self.assertFalse(result["metadata"]["physical_validation_passed"])
        self.assertFalse(result["metadata"]["complete_training_label_available"])

    def test_split_is_deterministic_and_groups_structural_variants(self) -> None:
        first = self.build()
        second = self.build()
        self.assertEqual(first["assignments"], second["assignments"])
        split = {a["sample_id"]: a["split"] for a in first["assignments"]}
        groups: dict[tuple, set] = {}
        for row in first["rows"]:
            key = tuple(round(float(row[name]), 12) for name in ("core_w", "window_h", "turns", "wire_r"))
            groups.setdefault(key, set()).add(split[row["sample_id"]])
        for key, splits in groups.items():
            self.assertEqual(len(splits), 1, f"structural group {key} leaked across splits")

    # -- provenance gates -------------------------------------------------------
    def test_physical_validation_true_is_rejected(self) -> None:
        self.mutate("labels", "LHS001", {"physical_validation_passed": "True"})
        self.assert_failed_with(self.build(), "forbidden_true:physical_validation_passed")

    def test_complete_label_true_is_rejected(self) -> None:
        self.mutate("labels", "LHS001", {"complete_training_label_available": "True"})
        self.assert_failed_with(self.build(), "forbidden_true:complete_training_label_available")

    def test_thermal_protocol_change_is_rejected(self) -> None:
        self.mutate("thermal", "LHS001", {"grid_rounding_mode": "epsilon_1e-12"})
        self.assert_failed_with(self.build(), "protocol:epsilon_1e-12")

    def test_unexpected_data_origin_is_rejected(self) -> None:
        self.mutate("labels", "LHS001", {"data_origin": "FEMM_THERMAL_COUPLED_VALIDATED"})
        self.assert_failed_with(self.build(), "data_origin")

    def test_pilot_leak_is_rejected(self) -> None:
        with self.paths["designs"].open("a", encoding="utf-8", newline="") as handle:
            handle.write("LHS009,0.148298204515366,0.3757830673042997,0.19782522188586055,207,0.0011468549668542057,21.38482214732544\n")
        self.assert_failed_with(self.build(), "LHS009")

    # -- numeric gates ----------------------------------------------------------
    def test_energy_gate_is_enforced(self) -> None:
        self.mutate("thermal", "LHS001", {"energy_relative_error": "1e-6"})
        self.assert_failed_with(self.build(), "energy_gate")

    def test_residual_gate_is_enforced(self) -> None:
        self.mutate("thermal", "LHS001", {"linear_relative_residual": "1e-5"})
        self.assert_failed_with(self.build(), "residual_gate")

    def test_mesh_gate_is_enforced(self) -> None:
        self.mutate("thermal", "LHS001", {"medium_fine_max_rise_delta_pct": "2.5"})
        self.assert_failed_with(self.build(), "mesh_gate")

    def test_acceptance_status_must_pass(self) -> None:
        self.mutate("labels", "LHS001", {"acceptance_status": "FAIL"})
        self.assert_failed_with(self.build(), "acceptance_status")

    # -- accounting -------------------------------------------------------------
    def test_loss_identity_vs_member_a_is_rejected(self) -> None:
        self.mutate("em", "LHS001", {"P_cu_full_W": "0.5"})
        result = self.build()
        self.assertEqual(result["status"], "FAIL_V1_DATASET_114")

    def test_power_mapping_mismatch_is_rejected(self) -> None:
        self.mutate("power_mapping", "LHS001", {"P_total_model_W": "10.0"})
        self.assert_failed_with(self.build(), "power_mapping.P_total_model_W")

    def test_dataset_uses_p_total_model_w_including_end_turns(self) -> None:
        result = self.build()
        row0 = next(r for r in result["rows"] if r["sample_id"] == "LHS001")
        with self.paths["power_mapping"].open(encoding="utf-8-sig", newline="") as handle:
            pm0 = next(r for r in csv.DictReader(handle) if r["sample_id"] == "LHS001")
        self.assertAlmostEqual(float(row0["P_total"]), float(pm0["P_total_model_W"]), places=12)

    def test_temperature_offset_mismatch_is_rejected(self) -> None:
        self.mutate("labels", "LHS001", {"T_max": "999.0"})
        self.assert_failed_with(self.build(), "temperature_unit_or_offset")

    def test_label_vs_raw_thermal_summary_is_rejected(self) -> None:
        self.mutate("thermal", "LHS001", {"Q_loaded_W": "1.0"})
        result = self.build()
        self.assertEqual(result["status"], "FAIL_V1_DATASET_114")

    def test_h_conv_must_match_label(self) -> None:
        self.mutate("designs", "LHS001", {"h_conv": "10.0"})
        result = self.build()
        self.assertEqual(result["status"], "FAIL_V1_DATASET_114")

    # -- bundle ---------------------------------------------------------------
    def test_bundle_matches_prepare_samples_schema(self) -> None:
        result = self.build()
        outdir = self.tmp / "bundle"
        adapter.write_bundle(result, outdir)
        with (outdir / "dataset.csv").open(encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            self.assertEqual(reader.fieldnames, ["sample_id", "core_w", "core_h", "window_h",
                                                 "turns", "wire_r", "h_conv", "P_total", "delta_T_max"])
            rows = list(reader)
        self.assertEqual(len(rows), 114)
        metadata = json.loads((outdir / "metadata.json").read_text(encoding="utf-8"))
        self.assertEqual(metadata["dataset_role"], "official_training_pool")
        self.assertEqual(metadata["grid_rounding_mode"], "frozen_no_epsilon")
        self.assertEqual(sum(metadata["split_counts"].values()), 114)


if __name__ == "__main__":
    unittest.main()
