"""Numerical guards for the declared fixed-frequency loss postprocessor."""
import unittest
import numpy as np
from build_core_loss_extension_candidate import extend
from complete_member_a_em import evaluate


class CourseLossChecks(unittest.TestCase):
    def setUp(self):
        self.B=np.array([.2,.5,1.,1.5]);self.p=np.array([.08,.4,1.4,3.37])
        self.models={'B2_B4':{'exponents':[2,4],'coefficients':[1.3775289910332609,.036821737407680924]}}

    def test_source_knots_and_theoretical_zero(self):
        np.testing.assert_allclose(extend('B2_B4',self.models,self.B,self.B,self.p),self.p,rtol=0,atol=1e-14)
        self.assertEqual(float(extend('B2_B4',self.models,np.array([0.]),self.B,self.p)[0]),0)

    def test_both_extensions_meet_source_endpoints(self):
        for edge in [.2,1.5]:
            y=extend('B2_B4',self.models,np.array([edge-1e-10,edge,edge+1e-10]),self.B,self.p)
            self.assertLess(float(np.ptp(y)),1e-8)

    def test_out_of_declared_range_is_rejected(self):
        for x in [-.001,2.10001,float('nan'),float('inf')]:
            with self.assertRaises(ValueError):extend('B2_B4',self.models,np.array([x]),self.B,self.p)

    def test_mass_conversion_and_integral(self):
        e={'B_major_bulk_T':np.array([.98,.98]),'volume_m3':np.array([.001,.002])}
        steel,specific,q,power=evaluate(e,self.B,self.p,self.models)
        np.testing.assert_allclose(steel,1)
        self.assertAlmostEqual(float(power.sum()),7650*.98*1.4*.003,places=11)
        np.testing.assert_allclose(q,7650*.98*1.4)

    def test_refinement_of_constant_field_preserves_total_power(self):
        a={'B_major_bulk_T':np.array([.7]),'volume_m3':np.array([.03])}
        b={'B_major_bulk_T':np.repeat(.7,100),'volume_m3':np.repeat(.0003,100)}
        pa=evaluate(a,self.B,self.p,self.models)[3].sum();pb=evaluate(b,self.B,self.p,self.models)[3].sum()
        self.assertAlmostEqual(float(pa),float(pb),places=11)

    def test_nonnegative_monotone_estimate(self):
        y=extend('B2_B4',self.models,np.linspace(0,2.1,1001),self.B,self.p)
        self.assertTrue(np.all(y>=0));self.assertTrue(np.all(np.diff(y)>=0))


if __name__=='__main__':unittest.main()
