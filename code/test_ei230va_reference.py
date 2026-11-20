"""Synthetic guard tests; invented predictions are never exported as project data."""
import json
import unittest
from check_ei230va_reference import REFERENCE, author_comparison, compare_rows, read_reference


class ReferenceGuards(unittest.TestCase):
    def setUp(self):
        self.reference = read_reference()
        self.metadata = json.loads((REFERENCE / 'metadata.json').read_text(encoding='utf-8'))
        # Deliberately exact experimental values only to exercise classification guards.
        self.row = dict(case_id='DC16', variant_id='synthetic_guard_only',
            coil_probe_rise_K='53.3', core_probe_rise_K='25.6',
            P_coil_full_device_W='16', P_core_full_device_W='0',
            Q_out_full_device_W='16', dimension='3D', delta1_mm='.6', delta2_mm='3.5',
            geometry_sha256='a' * 64, measurement_basis='thermocouple_point_rise',
            mesh_change_max_probe_K='.1', gap_configuration_status='resolved')

    def check_row(self):
        return compare_rows([self.row], self.reference, self.metadata)[0]

    def test_author_results_are_separate(self):
        errors = author_comparison(self.reference)
        self.assertAlmostEqual(max(abs(r['author_minus_experiment_K']) for r in errors), 1.9)

    def test_exact_numeric_match_is_not_validation(self):
        result = self.check_row()
        self.assertTrue(result['exploratory_numeric_screen_pass'])
        self.assertFalse(result['independent_reproduction_validated'])
        self.assertFalse(result['eligible_as_existing_project_training_labels'])

    def test_two_dimensional_match_remains_precheck(self):
        self.row['dimension'] = '2D'
        self.assertEqual(self.check_row()['result_scope'], '2D_PRECHECK_ONLY')

    def test_eighth_domain_flux_must_be_rescaled(self):
        self.row['Q_out_full_device_W'] = '2'
        self.assertFalse(self.check_row()['exploratory_numeric_screen_pass'])

    def test_eighth_domain_input_is_rejected(self):
        self.row['P_coil_full_device_W'] = '2'
        with self.assertRaises(ValueError):
            self.check_row()

    def test_absolute_temperature_is_rejected(self):
        self.row['measurement_basis'] = 'absolute_temperature_C'
        with self.assertRaises(ValueError):
            self.check_row()

    def test_nonfinite_is_rejected(self):
        self.row['coil_probe_rise_K'] = 'nan'
        with self.assertRaises(ValueError):
            self.check_row()

    def test_ac_cannot_claim_resolved_gap(self):
        self.row.update(case_id='AC23', P_coil_full_device_W='8.7',
                        P_core_full_device_W='14.3', Q_out_full_device_W='23')
        with self.assertRaises(ValueError):
            self.check_row()

    def test_dc_cannot_silently_use_general_gap(self):
        self.row['delta1_mm'] = '.2'
        with self.assertRaises(ValueError):
            self.check_row()


if __name__ == '__main__':
    unittest.main()
