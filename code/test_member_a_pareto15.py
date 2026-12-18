"""Control-flow tests use manufactured fields; these are never FEMM results."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile
import run_member_a_pareto15 as p
from test_member_a_course_batch import fake_solver
b=p.b


class ParetoTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.run=Path(self.temp.name)/'pareto15'
    def tearDown(self): self.temp.cleanup()
    def solve(self,**kwargs):
        with patch.object(b,'environment',return_value={'run_prerequisites_available':True}),patch.object(b,'run_lua_script',side_effect=fake_solver) as solver:
            report=p.execute(self.run,solve=True,**kwargs)
            return report,solver.call_count
    def test_all_designs_prepare_with_frozen_conditions_and_no_solve(self):
        plan=p.prepare(self.run)
        self.assertEqual(len(plan['jobs']),15)
        self.assertEqual(plan['new_EM_solves_performed'],0)
        self.assertFalse((self.run/'medium').exists())
        self.assertEqual({r['sample_id'] for r in b.rows(self.run/'selected_inputs.csv')},set(p.IDS))
        for job in plan['jobs']:
            d=b.load(self.run/job['case']/'design.json')['design']
            self.assertEqual((d['mmf_rms'],d['frequency'],d['secondary_current_ratio'],d['h_conv']),(50,50,0,10))
    def test_old_lhs_api_still_rejects_pareto_id_unless_explicit(self):
        row=p.check_source()[0]
        with self.assertRaises(ValueError):b.design_from_row(row,b.model_context()[0])
        self.assertEqual(p.validated_design(row,b.model_context()[0]).mmf_rms,50)
    def test_changed_c_delivery_is_blocked(self):
        with patch.object(p,'SOURCE_SHA256',{'data/member_c_v1_delivery_20261218/metadata.json':'invalid'}):
            with self.assertRaisesRegex(ValueError,'delivery content changed'):p.prepare(self.run)
        self.assertFalse(self.run.exists())
    def test_partial_resume_then_package_exports_only_verified_sources(self):
        p.prepare(self.run)
        result,count=self.solve(limit=1)
        self.assertEqual((count,result['EM_sources_exported']),(1,1))
        self.assertEqual(len(b.rows(self.run/'power_handoff.csv')),1)
        with self.assertRaisesRegex(ValueError,'All 15'):p.package(self.run)
        result,count=self.solve()
        self.assertEqual((count,result['EM_sources_exported']),(14,15))
        _,count=self.solve();self.assertEqual(count,0)
        rows=b.rows(self.run/'power_handoff.csv')
        for row in rows:
            self.assertAlmostEqual(float(row['P_total_model_W']),float(row['P_loaded_2d_W'])+float(row['P_cu_end_W']))
            self.assertEqual(row['delta_T_cross_section_K'],'')
            self.assertEqual(row['physical_validation_passed'],'False')
        package=p.package(self.run)
        with zipfile.ZipFile(package['package']) as z:
            self.assertEqual(sum(n.endswith('.npz') for n in z.namelist()),15)
            self.assertEqual(sum(n.endswith('_MODEL_ESTIMATE.json') for n in z.namelist()),15)
            self.assertFalse(any(n.endswith('.ans') for n in z.namelist()))
    def test_tampered_raw_result_revokes_handoff_and_explicit_retry_archives(self):
        plan=p.prepare(self.run);self.solve()
        case=self.run/plan['jobs'][0]['case'];(case/'model.ans').write_text('corrupted')
        result,count=self.solve();self.assertEqual(count,0)
        self.assertEqual(len(b.rows(self.run/'power_handoff.csv')),14)
        self.assertEqual(result['EM_sources_exported'],14)
        result,count=self.solve(retry_failed=True);self.assertEqual(count,1)
        self.assertEqual(result['EM_sources_exported'],15)
        self.assertEqual(len(list((case/'attempts').rglob('model.ans'))),1)
    def test_changed_lua_blocks_resume(self):
        plan=p.prepare(self.run);case=self.run/plan['jobs'][0]['case']
        (case/'model.lua').write_text('changed')
        with self.assertRaisesRegex(ValueError,'artefact changed'):p.execute(self.run)
    def test_git_crlf_conversion_is_accepted_but_raw_hash_is_retained(self):
        name = 'data/member_c_v1_delivery_20261218/pareto_backsub_designs.csv'
        target = Path(self.temp.name)/'windows.csv'
        original = (p.ROOT/name).read_bytes()
        target.write_bytes(original.replace(b'\n', b'\r\n'))
        result = p.verify_delivery_text(target,p.SOURCE_SHA256[name])
        self.assertTrue(result['crlf_normalization_applied'])
        self.assertEqual(result['raw_sha256'],b.sha(target))
        self.assertNotEqual(result['raw_sha256'],result['lf_sha256'])
    def test_real_parameter_change_is_rejected_even_with_crlf(self):
        name = 'data/member_c_v1_delivery_20261218/pareto_backsub_designs.csv'
        target = Path(self.temp.name)/'changed.csv'
        target.write_bytes((p.ROOT/name).read_bytes().replace(b',230,',b',231,').replace(b'\n',b'\r\n'))
        with self.assertRaisesRegex(ValueError,'content changed'):p.verify_delivery_text(target,p.SOURCE_SHA256[name])
    def test_all_three_delivery_files_allow_windows_line_endings(self):
        for name,expected in p.SOURCE_SHA256.items():
            target = Path(self.temp.name)/Path(name).name
            target.write_bytes((p.ROOT/name).read_bytes().replace(b'\r\n',b'\n').replace(b'\n',b'\r\n'))
            p.verify_delivery_text(target,expected)

    def test_linux_solver_environment_does_not_claim_a_solve(self):
        p.prepare(self.run)
        with patch.object(b,'environment',return_value={'run_prerequisites_available':False}):
            result=p.execute(self.run,solve=True)
        self.assertEqual(result['status'],'BLOCKED_SOLVER_ENVIRONMENT')
        self.assertFalse((self.run/'power_handoff.csv').exists())


if __name__=='__main__':unittest.main()
