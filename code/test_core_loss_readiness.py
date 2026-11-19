import unittest
from core_loss_readiness import REQUIRED,validate_table,interpolate_in_range

class LossReadinessTests(unittest.TestCase):
    def setUp(self):
        # Pure mathematical fixture, never written as material or project measurements.
        self.meta=dict(REQUIRED,source_url='https://example.test/math-fixture',source_locator='fixture',test_conditions='fixture only',density_kg_m3=1)
        self.rows=[dict(B_peak_T=b,P_total_W_kg=p) for b,p in [(0,0),(1,2),(2,4)]]
    def test_wrong_gauge_or_frequency_rejected(self):
        for key,value in [('thickness_mm',.3556),('frequency_Hz',60)]:
            m=dict(self.meta,**{key:value})
            with self.assertRaises(ValueError):validate_table(m,self.rows)
    def test_no_out_of_range_extrapolation(self):
        with self.assertRaisesRegex(ValueError,'range'):validate_table(self.meta,self.rows,2.1)
    def test_unreviewed_source_cannot_enable_losses(self):
        m=dict(self.meta,review_status='candidate')
        with self.assertRaises(ValueError):validate_table(m,self.rows)
    def test_total_loss_table_is_not_separation_coefficients(self):
        m=dict(self.meta,model_use='separate_hysteresis_and_eddy')
        with self.assertRaises(ValueError):validate_table(m,self.rows)
    def test_in_range_interpolation_only(self):
        points=validate_table(self.meta,self.rows,2)
        self.assertEqual(interpolate_in_range(points,.5),1)
        with self.assertRaises(ValueError):interpolate_in_range(points,2.1)
    def test_duplicate_B_and_negative_loss_rejected(self):
        for rows in [[self.rows[0],self.rows[1],self.rows[1]],[self.rows[0],self.rows[1],dict(B_peak_T=2,P_total_W_kg=-1)]]:
            with self.assertRaises(ValueError):validate_table(self.meta,rows)

if __name__=='__main__':unittest.main()
