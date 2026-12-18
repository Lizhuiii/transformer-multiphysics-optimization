"""Offline integrity and handoff readiness report; never fills missing labels."""
import ast,json,math
from pathlib import Path
from run_batch import read_csv
from run_member_a_mesh_designs import ROOT,load_baseline,digest


COPPER_SCRIPT = 'code/postprocess_copper_v2.py'
LEGACY_COPPER_SHA = 'af68ae2fd54682cd63c2ac09b04685512b87ad13b9fd09a5b285c3d3a402f66f'
REVIEWED_COPPER_SHA = '172d08054fd6b75cb67479d1778ede8d6a4a922660cccbbd493472b5d75dcc49'
COPPER_ARCHIVE = 'data/copper_v2_source_20261118.py'
COPPER_REVIEW = 'data/copper_v2_import_refactor_review_20261218.json'


def copper_ast_without_reviewed_import_refactor(text):
    tree = ast.parse(text)
    tree.body = [node for node in tree.body if not (
        isinstance(node, ast.ImportFrom) and node.module == 'run_member_a_mesh_designs') and not (
        isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'ROOT' for t in node.targets))]
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            node.body = [item for item in node.body if not (
                isinstance(item, ast.ImportFrom) and item.module == 'run_member_a_mesh_designs')]
    return ast.dump(tree, include_attributes=False)


def verify_copper_provenance(root, manifest):
    bridged = False
    for name, expected in {**manifest['input_sha256'], **manifest['output_sha256']}.items():
        actual = digest(root/name)
        if actual == expected:
            continue
        if name != COPPER_SCRIPT or expected != LEGACY_COPPER_SHA or actual != REVIEWED_COPPER_SHA:
            raise ValueError('copper provenance hash differs: '+name)
        # Preserve the historical manifest: verify its exact archived source,
        # then allow only the specifically reviewed current import refactor.
        archive = root/COPPER_ARCHIVE
        review = json.loads((root/COPPER_REVIEW).read_text(encoding='utf-8'))
        if digest(archive) != expected:
            raise ValueError('copper historical source hash differs')
        if (review['status'], review['legacy_source_path'], review['legacy_source_sha256'],
            review['current_source_path'], review['current_source_sha256']) != (
            'VERIFIED_IMPORT_REFACTOR_ONLY', COPPER_ARCHIVE, expected, COPPER_SCRIPT, actual):
            raise ValueError('copper provenance review differs')
        if copper_ast_without_reviewed_import_refactor(archive.read_text(encoding='utf-8')) != copper_ast_without_reviewed_import_refactor((root/name).read_text(encoding='utf-8')):
            raise ValueError('copper calculation code differs beyond reviewed imports')
        bridged = True
    return dict(status='historical_source_and_reviewed_import_refactor_verified' if bridged else 'exact_manifest_hashes_verified',
        historical_manifest_unchanged=True, historical_source_sha256=manifest['input_sha256'][COPPER_SCRIPT],
        current_source_sha256=digest(root/COPPER_SCRIPT), review=COPPER_REVIEW if bridged else None)


def reproduce_copper_outputs(root, config, samples, medium):
    from postprocess_copper_v2 import process, validate_model
    model = json.loads((root/'data/winding_model_rect_v1.json').read_text(encoding='utf-8'))
    validate_model(model)
    saved_rows = {r['sample_id']:r for r in read_csv(root/'data/copper_v2_50.csv')}
    max_difference = 0.0
    for sample in samples:
        row, interface = process(sample, config, model, medium[sample['sample_id']])
        saved = saved_rows[sample['sample_id']]
        if row.keys() != saved.keys():
            raise ValueError('recomputed copper CSV schema differs')
        for key, value in row.items():
            try:
                a, z = float(value), float(saved[key])
            except ValueError:
                if str(value) != saved[key]:
                    raise ValueError('recomputed copper CSV text differs: '+key)
                continue
            if not ((math.isnan(a) and math.isnan(z)) or a == z):
                raise ValueError('recomputed copper CSV value differs: '+key)
            if key.startswith('P_cu'):
                max_difference = max(max_difference, abs(a-z))
        original = json.loads((root/'data/thermal_active_copper_v2_50'/(sample['sample_id']+'.json')).read_text(encoding='utf-8'))
        if json.loads(json.dumps(interface, allow_nan=False)) != original:
            raise ValueError('recomputed copper interface differs')
    return dict(reproduced_designs=len(samples), max_copper_power_difference_W=max_difference,
        csv_values_exact=True, interface_json_values_exact=True, new_FEMM_solves=0)


def check(root=ROOT):
    cfg,samples,medium,_=load_baseline(root=root)
    ids=[s['sample_id'] for s in samples]
    manifest=json.loads((root/'data/copper_v2_sources.json').read_text())
    copper_provenance=verify_copper_provenance(root,manifest)
    copper_reproduction=reproduce_copper_outputs(root,cfg,samples,medium)
    rows=read_csv(root/'data/copper_v2_50.csv')
    if [r['sample_id'] for r in rows]!=ids:raise ValueError('copper batch IDs differ')
    for row in rows:
        sid=row['sample_id'];j=json.loads((root/'data/thermal_active_copper_v2_50'/(sid+'.json')).read_text())
        full=float(row['P_cu_open_full_winding_W']);active=float(row['P_cu_open_active_2d_W']);end=float(row['P_cu_open_endturn_unmapped_W'])
        if not math.isclose(full,active+end,rel_tol=1e-12):raise ValueError('copper power decomposition differs')
        recovered=sum(r['q_W_m3']*r['region_volume_m3'] for r in j['source']['regions'])
        if not math.isclose(recovered,active,rel_tol=1e-12):raise ValueError('active source integral differs')
        if any(r['allocated_power_W']!=0 for r in j['source']['regions'] if r['region'].startswith('secondary')):raise ValueError('open secondary has nonzero source')
        if j['source']['core_heat_W'] is not None or j['validity']['thermal_solved'] or int(row['valid'])!=0 or row['T_max_C'] or not math.isnan(float(row['P_total_W'])):
            raise ValueError('missing losses or temperature were promoted')
    comparison=read_csv(root/'data/mesh_designs50_comparison_checked.csv')
    if [r['sample_id'] for r in comparison]!=ids[1:]:raise ValueError('four-design grid comparison IDs differ')
    for r in comparison:
        for k in ('B_max','B_rms'):
            err=abs(float(r[k+'_medium_T'])-float(r[k+'_fine_T']))/float(r[k+'_fine_T'])
            if not math.isclose(err,float(r[k+'_relative_error']),rel_tol=1e-10) or err>.03:raise ValueError('grid comparison differs')
    s001={r['mesh']:r for r in read_csv(root/'data/mesh_v2_checked.csv') if float(r['mmf_rms_Aturn'])==50}
    for key in ('B_max_T','B_rms_T'):
        err=abs(float(s001['medium'][key])-float(s001['fine'][key]))/float(s001['fine'][key])
        if err>.03:raise ValueError('S001 grid comparison exceeds criterion')
    air_available=False;air_pass=False;air_cases=0
    air_manifest=root/'data/air50_sources.json'
    if air_manifest.exists():
        air=json.loads(air_manifest.read_text())
        for name,sha in {**air['input_sha256'],**air['output_sha256']}.items():
            if digest(root/name)!=sha:raise ValueError('air provenance hash differs: '+name)
        air_rows=read_csv(root/'data/air50_comparison_checked.csv')
        if [v['sample_id'] for v in air_rows]!=ids or air['verified_cases']!=15:raise ValueError('air case count/IDs differ')
        air_pass=all(float(v['factor2_'+key+'_relative_error'])<=.01 for v in air_rows for key in ('B_max_T','B_rms_T'))
        if air_pass!=air['air_boundary_joint_criterion_satisfied']:raise ValueError('air criterion state differs')
        air_available=True;air_cases=15
    return dict(benchmark_id=cfg['benchmark_id'],integrity_check='passed',
        report_scope='historical_five_baseline_copper_and_air_integrity_not_current_V1_project_status',
        copper_provenance=copper_provenance,copper_reproduction=copper_reproduction,verified_baseline_designs=5,
        baseline_mesh_comparisons_within_3pct=5,declared_copper_model_designs=5,active_copper_interfaces=5,
        ready_for_member_b_active_source_software_test=True,ready_for_complete_temperature_prediction=False,
        ready_for_total_loss_temperature_surrogate_training=False,air_boundary_actual_results_available=air_available,
        air_boundary_verified_cases=air_cases,air_boundary_joint_criterion_satisfied=air_pass,
        new_air_cases_prepared=15,core_loss_table_review='blocked_no_reviewed_numeric_table',
        blockers=[('Resolve maximum-field air-domain sensitivity; completed 15-case study failed joint 1% criterion.' if air_available else 'Run Windows air-boundary study and return original results.'),'Review 50 Hz 0.635 mm M19 loss data and element trajectories.','Define end-region thermal treatment, material properties, ambient and boundary conditions.'],
        experimental_validation=False)


if __name__=='__main__':
    result=check();p=ROOT/'data/member_a_handoff_readiness.json';p.write_text(json.dumps(result,indent=2),encoding='utf-8');print(json.dumps(result,indent=2))
