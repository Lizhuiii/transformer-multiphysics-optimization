import copy
import math
import tempfile
import unittest
from pathlib import Path
from run_member_a_mesh_designs import ROOT, load_baseline, compare_case, fine_relative_error


class MeshDesignTests(unittest.TestCase):
    def setUp(self):
        _,_,medium,_=load_baseline()
        self.m=dict(medium['S002'])
        self.c=dict(self.m,nodes=6000,elements=12000)
        self.f=dict(self.m,nodes=40000,elements=80000)

    def test_error_uses_fine_reference(self):
        self.assertAlmostEqual(fine_relative_error(1.03,1),.03)
        self.assertAlmostEqual(fine_relative_error(1,2),.5)

    def test_both_magnetic_indicators_must_pass(self):
        self.f['B_rms_T']=float(self.m['B_rms_T'])*1.05
        self.assertFalse(compare_case('S002',self.c,self.m,self.f)['medium_within_3pct'])

    def test_unchanged_mesh_is_rejected(self):
        self.f['nodes']=self.m['nodes']
        with self.assertRaisesRegex(ValueError,'mesh counts'):compare_case('S002',self.c,self.m,self.f)

    def test_geometry_drift_is_rejected(self):
        self.c['core_volume_m3']=float(self.m['core_volume_m3'])*1.01
        with self.assertRaisesRegex(ValueError,'geometry'):compare_case('S002',self.c,self.m,self.f)

    def test_invalid_magnetic_values_are_rejected(self):
        for value in (math.nan,math.inf,0,-1):
            with self.assertRaises(ValueError):fine_relative_error(value,1)

    def test_baseline_tampering_is_rejected(self):
        import shutil
        with tempfile.TemporaryDirectory() as t:
            b=Path(t)/'baseline';shutil.copytree(ROOT/'data/mesh_designs50_baseline',b)
            (b/'designs_50_checked.csv').write_text('modified',encoding='utf-8')
            with self.assertRaisesRegex(ValueError,'hash mismatch'):load_baseline(baseline=b)

    def test_current_samples_must_match_reused_medium(self):
        import shutil
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);shutil.copytree(ROOT/'data',root/'data')
            (root/'code').mkdir()
            for name in ('build_femm_model.py','em_model.py'):shutil.copyfile(ROOT/'code'/name,root/'code'/name)
            with (root/'data/design_samples.csv').open('a') as f:f.write('\n')
            with self.assertRaisesRegex(ValueError,'current benchmark differs'):load_baseline(root=root)


if __name__=='__main__':unittest.main()
