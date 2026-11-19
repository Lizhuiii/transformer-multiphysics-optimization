import csv,tempfile,unittest,math
from pathlib import Path
from em_model import TransformerDesign
from build_femm_model import build_geometry
from run_member_a_air_check import expanded_geometry,ellipse_axes,core_field_stats,comparison

class AirCheckTests(unittest.TestCase):
    def test_only_air_and_outside_label_change(self):
        d=TransformerDesign();base=build_geometry(d);g=expanded_geometry(d,4)
        for key in ('core','left_window','right_window','winding_regions'):self.assertEqual(base[key],g[key])
        self.assertAlmostEqual(g['air_margin_m'],4*base['air_margin_m'])
        for name,p in base['labels'].items():
            if name!='air_outside':self.assertEqual(p,g['labels'][name])
    def test_zero_or_unplanned_factor_rejected(self):
        with self.assertRaises(ValueError):expanded_geometry(TransformerDesign(),0)
    def test_quadrature_circle_is_not_frobenius_peak(self):
        major,minor=ellipse_axes(1,1j)
        self.assertAlmostEqual(major,1);self.assertAlmostEqual(minor,1)
    def test_collinear_in_phase_vector(self):
        a,b=ellipse_axes(3,4);self.assertAlmostEqual(a,5);self.assertAlmostEqual(b,0)
    def test_export_reproduces_volume_and_spatial_rms(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/'core.csv';p.write_text('element_id,x_m,y_m,area_m2,volume_m3,Bx_T,By_T,Bmag_T\n1,0,0,1,0.12,3,4,5\n')
            result=core_field_stats(p,dict(core_volume_m3=.12,B_max_T=5,B_rms_T=5))
            self.assertEqual(result['volume_fraction_Bnorm_gt_1p5_T'],1)
            self.assertEqual(result['volume_fraction_ellipse_ratio_gt_0p05'],0)
    def test_diagnostics_mismatch_rejected(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/'core.csv';p.write_text('element_id,x_m,y_m,area_m2,volume_m3,Bx_T,By_T,Bmag_T\n1,0,0,1,0.12,1,0,1\n')
            with self.assertRaisesRegex(ValueError,'diagnostics'):core_field_stats(p,dict(core_volume_m3=.12,B_max_T=2,B_rms_T=1))
    def test_air_test_uses_largest_domain_as_denominator(self):
        rows={1:dict(B_max_T=2,B_rms_T=1),2:dict(B_max_T=1.005,B_rms_T=1),4:dict(B_max_T=1,B_rms_T=1)}
        self.assertTrue(comparison('test',rows)['factor2_within_1pct_of_factor4'])
        rows[2]['B_rms_T']=1.02
        self.assertFalse(comparison('test',rows)['factor2_within_1pct_of_factor4'])

if __name__=='__main__':unittest.main()
