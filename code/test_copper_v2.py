import math,unittest,json
from postprocess_copper_v2 import winding_loss,map_active_regions,validate_model,ROOT

class CopperV2Tests(unittest.TestCase):
    def test_assumption_change_requires_new_model_revision(self):
        model=json.loads((ROOT/'data/winding_model_rect_v1.json').read_text())
        model['thermal_mapping']='full_power_redistributed_in_active_domain'
        with self.assertRaisesRegex(ValueError,'thermal_mapping'):validate_model(model)
    def test_analytic_unit_case_splits_active_and_end(self):
        x=winding_loss(2,.25,10,.5,1,2)
        self.assertAlmostEqual(x['R_ohm'],40)
        self.assertAlmostEqual(x['full_W'],160)
        self.assertAlmostEqual(x['active_2d_W'],40)
        self.assertAlmostEqual(x['endturn_unmapped_W'],120)
    def test_open_secondary_keeps_resistance_but_zero_power(self):
        x=winding_loss(2,.25,10,.5,1,0)
        self.assertGreater(x['R_ohm'],0)
        self.assertEqual(x['full_W'],0)
    def test_region_mapping_does_not_smear_endturns_or_secondary_power(self):
        g={'winding_regions':{n:[0,0,i+1,1] for i,n in enumerate(('primary_left','primary_right','secondary_left','secondary_right'))}}
        rows=map_active_regions(g,.1,4,0)
        self.assertAlmostEqual(sum(x['q_W_m3']*x['region_volume_m3'] for x in rows),4)
        self.assertEqual([x['allocated_power_W'] for x in rows],[2,2,0,0])
        self.assertNotEqual(rows[0]['q_W_m3'],rows[1]['q_W_m3'])
    def test_full_loss_equals_active_plus_unmapped_end(self):
        x=winding_loss(.7248,.12,300,math.pi*.001**2,1.72e-8,50/300)
        self.assertAlmostEqual(x['full_W'],x['active_2d_W']+x['endturn_unmapped_W'])
    def test_impossible_or_nonfinite_geometry_rejected(self):
        for length in (.1,math.nan):
            with self.assertRaises(ValueError):winding_loss(length,.12,300,1e-6,1.72e-8,.1)

if __name__=='__main__':unittest.main()
