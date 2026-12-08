"""Resume/failed-attempt checks use manufactured fields only, never FEM data."""
import tempfile
from pathlib import Path
from unittest.mock import patch
import unittest
import run_member_a_remaining as bulk
from test_member_a_course_batch import fake_solver
b=bulk.b

class RemainingTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.run=self.root/'run'
        rows=b.rows(b.ROOT/'data/design_samples_lhs.csv')[:2];self.inputs=self.root/'inputs.csv';b.write_rows(self.inputs,rows)
    def tearDown(self):self.tmp.cleanup()
    def prepared(self):return bulk.prepare(self.run,self.inputs)
    def execute(self,**kw):
        with patch.object(b,'environment',return_value={'run_prerequisites_available':True}),patch.object(b,'run_lua_script',side_effect=fake_solver) as solver:
            result=bulk.execute(self.run,solve=True,**kw);return result,solver.call_count
    def test_114_exclude_accepted_six_and_preserve_candidates(self):
        source=b.ROOT/'data/design_samples_lhs.csv';before=b.sha(source);review=bulk.build_inputs(self.root/'data')
        self.assertEqual(review['remaining_designs'],114);self.assertEqual(b.sha(source),before)
        ids={r['sample_id'] for r in b.rows(self.root/'data/remaining_designs.csv')}
        self.assertFalse(ids&set(review['excluded_ids']))
    def test_prepare_fine_only_and_no_labels(self):
        plan=self.prepared();self.assertEqual(len(plan['jobs']),2);self.assertFalse((self.run/'medium').exists())
        self.assertTrue(all(j['mesh']=='fine' for j in plan['jobs']));self.assertEqual(plan['new_EM_solves_performed'],0)
    def test_limit_and_resume_do_not_resolve_verified_case(self):
        self.prepared();first,count=self.execute(limit=1);self.assertEqual(count,1);self.assertEqual(first['EM_sources_exported'],1)
        second,count=self.execute();self.assertEqual(count,1);self.assertEqual(second['EM_sources_exported'],2)
        third,count=self.execute();self.assertEqual(count,0);self.assertEqual(third['status'],'EM_SOURCE_EXPORT_COMPLETE')
    def test_tampered_result_not_silently_reused_or_rerun(self):
        self.prepared();self.execute();plan=b.load(self.run/'batch_manifest.json');case=self.run/plan['jobs'][0]['case'];(case/'model.ans').write_text('corrupted')
        result,count=self.execute();self.assertEqual(count,0);self.assertEqual(result['EM_sources_exported'],1)
        self.assertFalse((self.run/'em_sources'/f"{plan['jobs'][0]['sample_id']}_MODEL_ESTIMATE.json").exists())
    def test_explicit_retry_archives_failed_raw_files(self):
        plan=self.prepared();case=self.run/plan['jobs'][0]['case'];(case/'model.ans').write_text('partial output')
        result,count=self.execute(retry_failed=True);self.assertEqual(count,2);self.assertEqual(result['EM_sources_exported'],2)
        saved=list((case/'attempts').rglob('model.ans'));self.assertEqual(len(saved),1);self.assertEqual(saved[0].read_text(),'partial output')
    def test_failed_solver_never_creates_label(self):
        self.prepared()
        with patch.object(b,'environment',return_value={'run_prerequisites_available':True}),patch.object(b,'run_lua_script',side_effect=RuntimeError('test failure')):
            result=bulk.execute(self.run,solve=True)
        self.assertEqual(result['EM_sources_exported'],0);self.assertEqual(len(result['failures']),2)
        result,count=self.execute();self.assertEqual(count,0);self.assertEqual(result['EM_sources_exported'],0)
    def test_keyboard_interrupt_retains_checkpoint_and_retry(self):
        self.prepared()
        with patch.object(b,'environment',return_value={'run_prerequisites_available':True}),patch.object(b,'run_lua_script',side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):bulk.execute(self.run,solve=True)
        progress=b.load(self.run/'progress.json');self.assertEqual(progress['failed'],1)
        self.assertNotEqual(b.load(self.run/'collection_report.json')['status'],'EM_SOURCE_EXPORT_COMPLETE')
        result,count=self.execute(retry_failed=True);self.assertEqual(count,2);self.assertEqual(result['EM_sources_exported'],2)
    def test_changed_prepared_input_blocks_resume(self):
        plan=self.prepared();p=self.run/plan['jobs'][0]['case']/'model.lua';p.write_text('changed')
        with self.assertRaisesRegex(ValueError,'artefact changed'):bulk.execute(self.run)
    def test_no_medium_fine_screen_or_temperature_claim_for_bulk(self):
        plan=self.prepared();self.execute();sid=plan['jobs'][0]['sample_id'];source=b.load(self.run/'em_sources'/f'{sid}_MODEL_ESTIMATE.json')
        self.assertFalse(source['numerical_review']['per_design_medium_fine_screen_performed'])
        self.assertFalse(source['eligibility']['complete_training_label_available'])

if __name__=='__main__':unittest.main()
