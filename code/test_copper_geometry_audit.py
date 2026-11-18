import unittest
from dataclasses import replace
from em_model import TransformerDesign
from audit_copper_geometry import audit, rectangular_lengths, ROOT
from run_batch import read_csv

class CopperGeometryAuditTests(unittest.TestCase):
    def setUp(self):self.s=read_csv(ROOT/'data/design_samples.csv')[0]
    def test_depth_sensitivity_exposes_old_orientation(self):
        d=TransformerDesign()
        self.assertEqual(d.mean_turn_length,replace(d,stack_depth=.2).mean_turn_length)
        a=rectangular_lengths(.12,.12,.03,.07)
        b=rectangular_lengths(.12,.20,.03,.07)
        self.assertAlmostEqual(b[0]-a[0],.16)
    def test_window_height_does_not_define_rectangular_turn_perimeter(self):
        other=dict(self.s,window_h='.30');a=audit(self.s);b=audit(other)
        self.assertEqual(a['candidate_primary_mean_length_m'],b['candidate_primary_mean_length_m'])
        self.assertNotEqual(a['old_mean_turn_length_m'],b['old_mean_turn_length_m'])
    def test_outer_layer_has_larger_resistance_and_open_secondary_is_separate(self):
        a=audit(self.s)
        self.assertGreater(a['candidate_secondary_R_ohm'],a['candidate_primary_R_ohm'])
        self.assertAlmostEqual(a['candidate_equal_current_total_W'],a['candidate_equal_current_primary_W']+a['candidate_equal_current_secondary_W'])
        self.assertEqual(a['candidate_open_secondary_copper_W'],a['candidate_equal_current_primary_W'])
    def test_two_windings_are_not_counted_again_per_cross_section(self):
        a=audit(self.s);i=a['current_rms_A']
        self.assertAlmostEqual(a['candidate_equal_current_total_W'],i*i*(a['candidate_primary_R_ohm']+a['candidate_secondary_R_ohm']))
    def test_invalid_path_dimensions_rejected(self):
        with self.assertRaises(ValueError):rectangular_lengths(.12,0,.03,.07)

if __name__=='__main__':unittest.main()
