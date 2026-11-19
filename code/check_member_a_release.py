"""Offline integrity and handoff readiness report; never fills missing labels."""
import json,math
from pathlib import Path
from run_batch import read_csv
from run_member_a_mesh_designs import ROOT,load_baseline,digest


def check(root=ROOT):
    cfg,samples,medium,_=load_baseline(root=root)
    ids=[s['sample_id'] for s in samples]
    manifest=json.loads((root/'data/copper_v2_sources.json').read_text())
    for name,sha in {**manifest['input_sha256'],**manifest['output_sha256']}.items():
        if digest(root/name)!=sha:raise ValueError('copper provenance hash differs: '+name)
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
    return dict(benchmark_id=cfg['benchmark_id'],integrity_check='passed',verified_baseline_designs=5,
        baseline_mesh_comparisons_within_3pct=5,declared_copper_model_designs=5,active_copper_interfaces=5,
        ready_for_member_b_active_source_software_test=True,ready_for_complete_temperature_prediction=False,
        ready_for_total_loss_temperature_surrogate_training=False,air_boundary_actual_results_available=False,
        new_air_cases_prepared=15,core_loss_table_review='blocked_no_reviewed_numeric_table',
        blockers=['Run Windows air-boundary study and return original results.','Review 50 Hz 0.635 mm M19 loss data and element trajectories.','Define end-region thermal treatment, material properties, ambient and boundary conditions.'],
        experimental_validation=False)


if __name__=='__main__':
    result=check();p=ROOT/'data/member_a_handoff_readiness.json';p.write_text(json.dumps(result,indent=2),encoding='utf-8');print(json.dumps(result,indent=2))
