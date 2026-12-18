import json,shutil,tempfile,unittest
from pathlib import Path
from check_member_a_release import check,ROOT

class ReleaseReadinessTests(unittest.TestCase):
    def test_current_outputs_pass_but_full_physics_remains_blocked(self):
        result=check()
        self.assertTrue(result['ready_for_member_b_active_source_software_test'])
        self.assertFalse(result['ready_for_complete_temperature_prediction'])
        self.assertFalse(result['ready_for_total_loss_temperature_surrogate_training'])
    def test_completed_air_run_does_not_mean_criterion_passed(self):
        result=check()
        self.assertTrue(result['air_boundary_actual_results_available'])
        self.assertEqual(result['air_boundary_verified_cases'],15)
        self.assertFalse(result['air_boundary_joint_criterion_satisfied'])
    def test_claiming_air_pass_without_support_is_rejected(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);shutil.copytree(ROOT/'data',root/'data');(root/'code').mkdir()
            for n in ('em_model.py','build_femm_model.py','postprocess_copper_v2.py','run_member_a_air_check.py'):
                shutil.copyfile(ROOT/'code'/n,root/'code'/n)
            p=root/'data/air50_sources.json';x=json.loads(p.read_text());x['air_boundary_joint_criterion_satisfied']=True;p.write_text(json.dumps(x))
            with self.assertRaisesRegex(ValueError,'criterion'):check(root)
    def test_tampered_interface_is_caught_before_handoff(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);shutil.copytree(ROOT/'data',root/'data');(root/'code').mkdir()
            for n in ('em_model.py','build_femm_model.py','postprocess_copper_v2.py'):
                shutil.copyfile(ROOT/'code'/n,root/'code'/n)
            p=root/'data/thermal_active_copper_v2_50/S001.json';x=json.loads(p.read_text());x['source']['regions'][0]['allocated_power_W']=999;p.write_text(json.dumps(x))
            with self.assertRaisesRegex(ValueError,'hash'):check(root)

    def test_import_refactor_is_reproduced_with_zero_power_difference(self):
        result=check()
        self.assertEqual(result['copper_reproduction']['reproduced_designs'],5)
        self.assertEqual(result['copper_reproduction']['max_copper_power_difference_W'],0)
        self.assertEqual(result['copper_provenance']['status'],'historical_source_and_reviewed_import_refactor_verified')
    def test_tampered_current_script_is_not_allowed_by_bridge(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);shutil.copytree(ROOT/'data',root/'data');(root/'code').mkdir()
            for n in ('em_model.py','build_femm_model.py','postprocess_copper_v2.py'):
                shutil.copyfile(ROOT/'code'/n,root/'code'/n)
            p=root/'code/postprocess_copper_v2.py';p.write_bytes(p.read_bytes()+b'\n# unreviewed change\n')
            with self.assertRaisesRegex(ValueError,'hash'):check(root)
    def test_tampered_historical_script_is_not_allowed_by_bridge(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);shutil.copytree(ROOT/'data',root/'data');(root/'code').mkdir()
            for n in ('em_model.py','build_femm_model.py','postprocess_copper_v2.py'):
                shutil.copyfile(ROOT/'code'/n,root/'code'/n)
            p=root/'data/copper_v2_source_20261118.py';p.write_bytes(p.read_bytes()+b'\n# changed\n')
            with self.assertRaisesRegex(ValueError,'hash'):check(root)

if __name__=='__main__':unittest.main()
