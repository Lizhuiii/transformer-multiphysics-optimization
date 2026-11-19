import json,shutil,tempfile,unittest
from pathlib import Path
from check_member_a_release import check,ROOT

class ReleaseReadinessTests(unittest.TestCase):
    def test_current_outputs_pass_but_full_physics_remains_blocked(self):
        result=check()
        self.assertTrue(result['ready_for_member_b_active_source_software_test'])
        self.assertFalse(result['ready_for_complete_temperature_prediction'])
        self.assertFalse(result['ready_for_total_loss_temperature_surrogate_training'])
    def test_tampered_interface_is_caught_before_handoff(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);shutil.copytree(ROOT/'data',root/'data');(root/'code').mkdir()
            for n in ('em_model.py','build_femm_model.py','postprocess_copper_v2.py'):
                shutil.copyfile(ROOT/'code'/n,root/'code'/n)
            p=root/'data/thermal_active_copper_v2_50/S001.json';x=json.loads(p.read_text());x['source']['regions'][0]['allocated_power_W']=999;p.write_text(json.dumps(x))
            with self.assertRaisesRegex(ValueError,'hash'):check(root)

if __name__=='__main__':unittest.main()
