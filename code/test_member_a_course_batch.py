"""Batch control and loss export tests; synthetic fields are test fixtures only."""
import copy
import csv
import json
import math
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import run_member_a_course_batch as batch


def fake_solver(lua, expected, flux=1):
    """Write a small manufactured constant-B field, never a production solve."""
    case=Path(lua).parent;m=batch.load(case/'design.json');d=m['design'];g=m['geometry']
    xs=sorted(set([g['core'][0],g['core'][2],g['left_window'][0],g['left_window'][2],g['right_window'][0],g['right_window'][2]]))
    ys=sorted(set([g['core'][1],g['core'][3],g['left_window'][1],g['left_window'][3]]))
    nodes=[(x,y) for y in ys for x in xs];index={xy:i for i,xy in enumerate(nodes)};triangles=[]
    for y0,y1 in zip(ys,ys[1:]):
        for x0,x1 in zip(xs,xs[1:]):
            x=(x0+x1)/2;y=(y0+y1)/2
            if any(g[k][0]<x<g[k][2] and g[k][1]<y<g[k][3] for k in ('left_window','right_window')):
                continue
            a,b,c,e=[index[q] for q in ((x0,y0),(x1,y0),(x1,y1),(x0,y1))]
            triangles.extend([(a,b,c),(a,c,e)])
    header='[LengthUnits] = meters\n[Frequency] = 50\n[Depth] = 0.12\n<BeginBlock>\n<BlockName> = "M-19 Steel"\n<LamFill> = 0.98\n<d_lam> = 0.635\n<EndBlock>\n[NumBlockLabels] = 1\n0 0 1 0 0 0 1\n'
    (case/'model.fem').write_text(header)
    answer=header+'[Solution]\n'+str(len(nodes))+'\n'+''.join(f'{x:.17g} {y:.17g} {y*flux:.17g} 0\n' for x,y in nodes)+str(len(triangles))+'\n'+''.join(f'{a} {b} {c} 0\n' for a,b,c in triangles)
    (case/'model.ans').write_text(answer)
    core=g['core'];volume=((core[2]-core[0])*(core[3]-core[1])-sum((g[k][2]-g[k][0])*(g[k][3]-g[k][1]) for k in ('left_window','right_window')))*.12
    design=batch.TransformerDesign(**d);legacy=design.copper_loss_estimate
    diagnostics=dict(sample_id=m['sample_id'],mesh_level=m['mesh_level'],specified_mmf_rms_Aturn=50,
        turns_each_cross_section=d['turns'],circuit_current_peak_A=math.sqrt(2)*50/d['turns'],
        primary_left_current_abs=math.sqrt(2)*50/d['turns'],primary_right_current_abs=math.sqrt(2)*50/d['turns'],
        secondary_left_current_abs=0,secondary_right_current_abs=0,solver_frequency_hz=50,
        core_volume_m3=volume,B_max_T=flux,B_rms_T=flux,P_cu_W=legacy,P_hyst_W='nan',P_eddy_W='nan',P_total_W='nan',valid=0)
    batch.write_rows(case/'diagnostics.csv',[dict(quantity=k,value=v,unit='') for k,v in diagnostics.items()])
    batch.write_rows(case/'fem_results.csv',[dict(sample_id=m['sample_id'],B_max=flux,P_cu=legacy,P_core='nan',P_eddy='nan',P_total='nan',T_max='',T_avg='',valid=0)])
    batch.write_rows(case/'export/mesh_nodes.csv',[dict(id=i+1,x=x,y=y) for i,(x,y) in enumerate(nodes)])
    batch.write_rows(case/'export/mesh_elements.csv',[dict(n1=a+1,n2=b+1,n3=c+1,group=1) for a,b,c in triangles])
    batch.write_rows(case/'export/fields.csv',[dict(x=0,y=0,A=0,Bmag=1)])


class CourseBatchTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.directory=Path(self.temp.name)
        self.c,self.em,self.winding,*_=batch.model_context()
        self.sample=batch.rows(batch.DEFAULT_SAMPLES)[0]
        self.one=self.directory/'one.csv';batch.write_rows(self.one,[self.sample])
        self.run_dir=self.directory/'run'

    def tearDown(self):
        self.temp.cleanup()

    def prepare(self):
        return batch.prepare(self.run_dir,self.one)

    def solved(self):
        plan=self.prepare()
        with patch.object(batch,'environment',return_value={'run_prerequisites_available':True}),patch.object(batch,'run_lua_script',side_effect=fake_solver):
            self.assertEqual(batch.run(self.run_dir,plan),0)

    def test_approved_copper_matches_all_five_existing_releases(self):
        for row in batch.rows(batch.ROOT/'data/design_samples.csv'):
            values={k:float(row[k]) for k in self.c['inputs']['features']};values['turns']=int(values['turns'])
            d=batch.TransformerDesign(**values,mmf_rms=50)
            actual=batch.copper_source(row['sample_id'],d,self.winding)['source']
            reference=batch.load(batch.ROOT/self.c['upstream']['em_directory']/(row['sample_id']+'_MODEL_ESTIMATE.json'))['source_accounting']
            for key,old in [('full_winding_copper_W','P_cu_full_W'),('mapped_active_copper_W','P_cu_active_W'),('endturn_copper_not_mapped_W','P_cu_end_unmapped_W')]:
                self.assertAlmostEqual(actual[key],reference[old],places=13)

    def test_prepare_is_portable_and_not_a_solve(self):
        plan=self.prepare();self.assertEqual(plan['new_EM_solves_performed'],0)
        for job in plan['jobs']:
            case=self.run_dir/job['case'];lua=(case/'model.lua').read_text()
            self.assertNotIn(str(self.run_dir),lua);self.assertIn('mi_saveas("model.fem")',lua)
            self.assertFalse((case/'model.ans').exists())
            self.assertEqual(batch.load(case/'design.json')['design']['mmf_rms'],50)
        self.assertFalse((self.run_dir/'em_sources').exists())

    def test_copper_does_not_invent_core_or_temperature(self):
        self.prepare();row=batch.rows(self.run_dir/'copper_analytic.csv')[0]
        for k in ('P_core_model_W','P_total_model_W','delta_T_cross_section_K'):
            self.assertEqual(row[k],'')
        self.assertEqual(row['course_label_eligible'],'False')

    def test_reject_input_path_and_noninteger_turns(self):
        for changes in [dict(sample_id='../oops'),dict(turns='200.5'),dict(core_h='99'),dict(wire_r='nan')]:
            with self.subTest(changes=changes),self.assertRaises(ValueError):
                batch.design_from_row(dict(self.sample,**changes),self.c)

    def test_refuse_overwriting_previous_batch(self):
        self.prepare()
        with self.assertRaisesRegex(ValueError,'not empty'):
            self.prepare()

    def test_prepared_input_tampering_rejected(self):
        plan=self.prepare();p=self.run_dir/plan['jobs'][0]['case']/'model.lua';p.write_text(p.read_text()+'-- changed')
        with self.assertRaisesRegex(ValueError,'artefact changed'):
            batch.verify_prepared(self.run_dir,plan)

    def test_missing_fields_do_not_export_a_heat_source(self):
        self.prepare();report=batch.collect(self.run_dir)
        self.assertEqual(report['EM_sources_exported'],0);self.assertEqual(len(report['failures']),2)
        self.assertEqual(report['course_training_labels_generated'],0)

    def test_unsupported_environment_records_no_solve(self):
        plan=self.prepare()
        with patch.object(batch,'environment',return_value={'run_prerequisites_available':False}):
            self.assertEqual(batch.run(self.run_dir,plan),2)
        result=batch.load(self.run_dir/'batch_manifest.json')
        self.assertEqual(result['status'],'BLOCKED_SOLVER_ENVIRONMENT');self.assertEqual(result['new_EM_solves_performed'],0)

    def test_manufactured_fixture_pipeline_conserves_power_and_retains_false_flags(self):
        self.solved();sid=self.sample['sample_id'];source=batch.load(self.run_dir/'em_sources'/f'{sid}_MODEL_ESTIMATE.json');s=source['source_accounting']
        self.assertAlmostEqual(s['P_total_MODEL_ESTIMATE_W'],s['P_mapped_2D_MODEL_ESTIMATE_W']+s['P_cu_end_unmapped_W'])
        self.assertFalse(source['eligibility']['physical_validation_passed']);self.assertFalse(source['eligibility']['complete_training_label_available'])
        with np.load(self.run_dir/'em_sources'/source['core_field_file'],allow_pickle=False) as z:
            self.assertAlmostEqual(float(np.sum(z['q_core_W_m3']*z['volume_m3'])),s['P_core_MODEL_ESTIMATE_W'])
        self.assertEqual(batch.load(self.run_dir/'collection_report.json')['course_training_labels_generated'],0)

    def test_changed_answer_revokes_formerly_accepted_source(self):
        self.solved();sid=self.sample['sample_id'];p=self.run_dir/'fine'/sid/'model.ans';p.write_text(p.read_text()+'changed')
        report=batch.collect(self.run_dir);self.assertEqual(report['EM_sources_exported'],0)
        self.assertFalse((self.run_dir/'em_sources'/f'{sid}_MODEL_ESTIMATE.json').exists())

    def test_solver_exception_is_recorded_without_fabricated_labels(self):
        plan=self.prepare()
        with patch.object(batch,'environment',return_value={'run_prerequisites_available':True}),patch.object(batch,'run_lua_script',side_effect=RuntimeError('fixture failure')):
            self.assertEqual(batch.run(self.run_dir,plan),1)
        self.assertEqual(batch.load(self.run_dir/'batch_manifest.json')['new_EM_solves_performed'],0)
        self.assertEqual(batch.load(self.run_dir/'collection_report.json')['EM_sources_exported'],0)

    def test_wrong_core_volume_rejected(self):
        d=batch.design_from_row(self.sample,self.c)
        with self.assertRaisesRegex(ValueError,'volume'):
            batch.validate_core_domain({'volume_m3':np.array([.001]),'nodes_m':np.array([[0,0]]),'centroid_m':np.array([[0,0]])},batch.build_geometry(d))

    def test_medium_fine_integral_failure_blocks_export(self):
        plan=self.prepare()
        def different_fields(lua,expected):
            return fake_solver(lua,expected,flux=1.2 if 'medium' in Path(lua).parts else 1)
        with patch.object(batch,'environment',return_value={'run_prerequisites_available':True}),patch.object(batch,'run_lua_script',side_effect=different_fields):
            self.assertEqual(batch.run(self.run_dir,plan),1)
        review=batch.load(self.run_dir/'em_numerical_review.json')
        self.assertFalse(review['cases'][0]['integrated_loss_1percent_screen_passed'])
        self.assertEqual(batch.load(self.run_dir/'collection_report.json')['EM_sources_exported'],0)

    def test_recorded_nonzero_secondary_is_rejected(self):
        self.solved();sid=self.sample['sample_id'];case=self.run_dir/'fine'/sid
        data=batch.rows(case/'diagnostics.csv')
        for row in data:
            if row['quantity']=='secondary_left_current_abs':row['value']='0.1'
        batch.write_rows(case/'diagnostics.csv',data)
        record=batch.load(case/'run_record.json');record['output_sha256']['diagnostics.csv']=batch.sha(case/'diagnostics.csv');batch.dump(case/'run_record.json',record)
        report=batch.collect(self.run_dir)
        self.assertEqual(report['EM_sources_exported'],0)
        self.assertTrue(any('Secondary is not open' in f['reason'] for f in report['failures']))


if __name__=='__main__':
    unittest.main()
