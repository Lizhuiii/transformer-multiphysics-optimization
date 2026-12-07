"""Reject realistic label/schema corruption before C can consume course data."""
import unittest,json
from pathlib import Path
from check_course_model_oneway import rows,validate_row
D=Path(__file__).resolve().parents[1]/'data/course_model_oneway_v1'
class AdmissionTests(unittest.TestCase):
    def setUp(self):self.c=json.loads((D/'contract.json').read_text());self.r=rows(D/'baseline_labels.csv')[1].copy()
    def test_course_admission_does_not_imply_physical_validation(self):
        self.assertEqual(validate_row(self.r,self.c),[]);self.assertEqual(self.r['physical_validation_passed'],'False')
    def test_full_loss_cannot_replace_2d_heat_balance(self):
        self.r['P_loaded_2d_W']=self.r['P_total_model_W'];self.assertIn('loaded_loss',validate_row(self.r,self.c))
    def test_temperature_celsius_is_not_temperature_rise(self):
        self.r['delta_T_cross_section_K']=self.r['T_max_cross_section_C'];self.assertIn('temperature_unit_or_offset',validate_row(self.r,self.c))
    def test_reject_unverified_physical_claim(self):
        self.r['physical_validation_passed']='True';self.assertIn('forbidden_true:physical_validation_passed',validate_row(self.r,self.c))
    def test_reject_mixed_feedback_model(self):
        self.r['temperature_feedback_enabled']='True';self.assertIn('forbidden_true:temperature_feedback_enabled',validate_row(self.r,self.c))
    def test_keep_baselines_out_of_training_pool(self):
        self.r['training_pool_eligible']='True';self.assertIn('forbidden_true:training_pool_eligible',validate_row(self.r,self.c))
    def test_reject_bad_energy_balance(self):
        self.r['P_out_2d_W']='1';self.assertIn('thermal_energy_balance',validate_row(self.r,self.c))
    def test_reject_legacy_version(self):
        self.r['contract_version']='thermal-active-copper-v2';self.assertIn('version_mismatch',validate_row(self.r,self.c))
if __name__=='__main__':unittest.main()
