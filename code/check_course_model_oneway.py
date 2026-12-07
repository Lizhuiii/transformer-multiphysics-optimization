"""Check A's versioned course-baseline admission and candidate preflight; no solve."""
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path
import numpy as np

ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/'data/course_model_oneway_v1'

def rows(path):
    with path.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def boolean(value):
    if value is True or value=='True':return True
    if value is False or value=='False':return False
    raise ValueError('Expected explicit boolean')
def close(a,b,contract):
    return math.isclose(float(a),float(b),rel_tol=contract['admission']['power_balance_rtol'],abs_tol=contract['admission']['power_balance_atol_W'])
def validate_row(row,c):
    """Reject contradictory or physically overclaimed course labels."""
    errors=[]
    if row['contract_version']!=c['contract_version'] or row['numerical_protocol']!=c['numerical_protocol']:errors.append('version_mismatch')
    for k in ['temperature_feedback_enabled','physical_validation_passed','complete_training_label_available','conditions_physically_validated','training_pool_eligible']:
        if boolean(row[k]):errors.append('forbidden_true:'+k)
    if row['data_role']!='engineering_baseline' or not boolean(row['course_label_eligible']):errors.append('baseline_role_or_admission')
    if row['endturn_treatment']!=c['end_turns']['nominal_thermal_scheme']:errors.append('endturn_policy_mismatch')
    for k in c['inputs']['features']:
        v=float(row[k]);b=c['inputs']['design_space'][k]
        if not math.isfinite(v) or not b['lower']<=v<=b['upper']:errors.append('input_out_of_range:'+k)
    if not float(row['turns']).is_integer():errors.append('turns_not_integer')
    if not close(row['core_h'],float(row['window_h'])+1.2*float(row['core_w']),c):errors.append('derived_geometry')
    for k,v in [('frequency_Hz',50),('mmf_rms_Aturn',50),('ambient_C',20)]:
        if float(row[k])!=v:errors.append('condition_mismatch:'+k)
    power=['P_core_model_W','P_cu_full_W','P_cu_active_W','P_cu_end_W','P_total_model_W','P_loaded_2d_W','P_out_2d_W']
    for k in power+['delta_T_cross_section_K','energy_relative_error','linear_relative_residual','medium_fine_delta_percent']:
        if not math.isfinite(float(row[k])) or float(row[k])<0:errors.append('nonfinite_or_negative:'+k)
    for name,a,b in [('total_loss',float(row['P_core_model_W'])+float(row['P_cu_full_W']),row['P_total_model_W']),
                     ('loaded_loss',float(row['P_core_model_W'])+float(row['P_cu_active_W']),row['P_loaded_2d_W']),
                     ('endturn_balance',float(row['P_loaded_2d_W'])+float(row['P_cu_end_W']),row['P_total_model_W'])]:
        if not close(a,b,c):errors.append(name)
    if not math.isclose(float(row['T_max_cross_section_C']),float(row['ambient_C'])+float(row['delta_T_cross_section_K']),rel_tol=0,abs_tol=c['admission']['fine_field_table_agreement_atol_K']):errors.append('temperature_unit_or_offset')
    if not close(row['P_loaded_2d_W'],row['P_out_2d_W'],c):errors.append('thermal_energy_balance')
    for col,limit in [('energy_relative_error','max_energy_relative_error'),('linear_relative_residual','max_linear_relative_residual'),('medium_fine_delta_percent','max_medium_fine_temperature_difference_percent')]:
        if float(row[col])>c['admission'][limit]:errors.append('numerical_gate:'+col)
    return errors

def check(directory=DATA):
    c=json.loads((directory/'contract.json').read_text());labels=rows(directory/'baseline_labels.csv');sources=json.loads((directory/'baseline_sources.json').read_text());source_by={r['sample_id']:r for r in sources['cases']}
    if hashlib.sha256((ROOT/'code/thermal_core_and_copper_model_estimate.py').read_bytes()).hexdigest()!=c['upstream']['thermal_solver_snapshot_sha256']:
        raise ValueError('Thermal solver differs from frozen snapshot; review version before regenerating labels')
    published={r['path']:r['sha256'] for r in json.loads((ROOT/c['upstream']['em_directory']/'release_manifest.json').read_text())['files']}
    summary={r['sample_id']:r for r in rows(ROOT/c['upstream']['thermal_directory']/'summary.csv')};verified=[];seen=set()
    for row in labels:
        sid=row['sample_id']
        if sid in seen:raise ValueError('Duplicate baseline '+sid)
        seen.add(sid);errors=validate_row(row,c)
        if errors:raise ValueError(sid+': '+', '.join(errors))
        m=json.loads((ROOT/row['thermal_manifest_path']).read_text());em=json.loads((ROOT/row['em_input_path']).read_text());s=source_by[sid]
        if m['model_revision']!=c['upstream']['em_revision'] or em['model_revision']!=c['upstream']['em_revision']:raise ValueError('Source model revision mismatch')
        if any(m[k] for k in ['physical_validation_passed','complete_training_label_available','usable_for_physical_temperature_prediction']):raise ValueError('Unsupported source validation claim')
        if m['source_accounting']!=em['source_accounting']:raise ValueError('Source accounting mismatch')
        for name in [sid+'_MODEL_ESTIMATE.json',sid+'_core_MODEL_ESTIMATE.npz']:
            rel=c['upstream']['em_directory']+('/fields/' if name.endswith('.npz') else '/')+name
            if m['input_sha256'][name]!=published[rel]:raise ValueError('Declared input hash mismatch')
        if m['input_sha256'][sid+'.json']!=em['copper_original_sha256']:raise ValueError('Copper input revision mismatch')
        cond=m['conditions'];base=json.loads((ROOT/'data/thermal_test_conditions.json').read_text());base['h_outer_W_m2K']=float(row['h_conv'])
        if cond!=base:raise ValueError('Effective thermal conditions mismatch')
        if any(float(cond[k])!=float(c['thermal'][k]) for k in ['ambient_C','k_core_W_mK','k_winding_W_mK','k_window_W_mK']):raise ValueError('Thermal parameters differ from frozen contract')
        if cond['temperature_feedback_enabled'] or float(cond['ambient_C'])!=20:raise ValueError('Unexpected model scope')
        for key,recorded in [('P_total_model_W',em['source_accounting']['P_total_MODEL_ESTIMATE_W']),('P_loaded_2d_W',summary[sid]['Q_loaded_W']),('delta_T_cross_section_K',summary[sid]['max_rise_K'])]:
            if not close(row[key],recorded,c):raise ValueError('Curated/source result mismatch')
        field=ROOT/row['thermal_field_path']
        if hashlib.sha256(field.read_bytes()).hexdigest()!=s['thermal_field_sha256']:raise ValueError('Delivered field bytes changed')
        with np.load(field,allow_pickle=False) as z:
            x,y,u,reg=[z[k] for k in ('x_m','y_m','rise_K','region')]
            if u.shape!=reg.shape or u.shape!=(len(y)-1,len(x)-1) or not np.isfinite(u).all() or u.min()<0:raise ValueError('Invalid delivered field')
            dx,dy=np.diff(x),np.diff(y)
            if np.any(dx<=0) or np.any(dy<=0) or max(dx.max(),dy.max())>.002+1e-12:raise ValueError('Invalid mesh')
            if abs(u.max()-float(row['delta_T_cross_section_K']))>1e-8:raise ValueError('Field maximum mismatch')
            volume=dy[:,None]*dx[None,:]*.12;solid=reg!=1
            if not close(np.average(u[solid],weights=volume[solid]),summary[sid]['solid_mean_rise_K'],c):raise ValueError('Field mean mismatch')
            k=np.where((reg==2)|(reg==3),cond['k_winding_W_mK'],np.where(reg==1,cond['k_window_W_mK'],cond['k_core_W_mK']));h=cond['h_outer_W_m2K'];bd=np.zeros_like(u)
            bd[:,0]+=.12*dy/(dx[0]/(2*k[:,0])+1/h);bd[:,-1]+=.12*dy/(dx[-1]/(2*k[:,-1])+1/h)
            bd[0]+=.12*dx/(dy[0]/(2*k[0])+1/h);bd[-1]+=.12*dx/(dy[-1]/(2*k[-1])+1/h)
            q_out=float((bd*u).sum())
            if not close(q_out,row['P_out_2d_W'],c):raise ValueError('Boundary heat mismatch')
        verified.append(dict(sample_id=sid,course_label_eligible=True,training_pool_eligible=False,field_and_boundary_check_passed=True,physical_validation_passed=False))
    if seen!={f'S{i:03}' for i in range(1,6)}:raise ValueError('Five baseline designs required')
    plan=json.loads((directory/'batch_plan.json').read_text());pre=rows(directory/'lhs120_preflight.csv');pilot=rows(directory/'pilot_designs.csv')
    if len(pre)!=120 or len(pilot)!=6 or [r['sample_id'] for r in pilot]!=plan['pilot_ids']:raise ValueError('Candidate/pilot mismatch')
    if any(boolean(r[k]) for r in pre for k in ['em_solved','thermal_solved','course_label_eligible']):raise ValueError('Unsolved candidates mislabelled')
    if any(boolean(r[k]) for r in pilot for k in ['em_solved','thermal_solved']):raise ValueError('Unsolved pilot mislabelled')
    return dict(status='PASS_ONEWAY_COURSE_BASELINES_ONLY',contract_version=c['contract_version'],checked_course_baselines=len(verified),training_pool_size=0,formal_holdout_size=0,candidate_preflight_count=len(pre),candidate_pilot_count=len(pilot),new_field_solves_performed=0,physical_validation_passed=False,cases=verified)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--directory',type=Path,default=DATA);p.add_argument('--out',type=Path);a=p.parse_args();report=check(a.directory);text=json.dumps(report,ensure_ascii=False,indent=2)+'\n'
    if a.out:a.out.write_text(text,encoding='utf-8')
    print(text)
