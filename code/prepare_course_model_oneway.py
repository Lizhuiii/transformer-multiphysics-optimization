"""Prepare A-owned one-way-model labels and candidate preflight; never solve fields."""
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path
import numpy as np
from em_model import TransformerDesign

ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/'data/course_model_oneway_v1'

def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def read_rows(path):
    with path.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def write_rows(path,rows):
    with path.open('w',encoding='utf-8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator='\n');w.writeheader();w.writerows(rows)
def dump(path,obj):path.write_text(json.dumps(obj,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf-8')

def prepare(directory=DATA):
    c=json.loads((directory/'contract.json').read_text());version=c['contract_version'];protocol=c['numerical_protocol'];up=c['upstream']
    designs={x['sample_id']:x for x in read_rows(ROOT/'data/design_samples.csv')}
    base=ROOT/up['thermal_directory'];labels=[];sources=[]
    for t in read_rows(base/'summary.csv'):
        sid=t['sample_id'];m=json.loads((base/sid/'run_manifest.json').read_text());a=m['source_accounting'];d=designs[sid]
        labels.append(dict(sample_id=sid,contract_version=version,numerical_protocol=protocol,data_role='engineering_baseline',
            **{k:d[k] for k in ['core_w','core_h','window_h','turns','wire_r','h_conv']},frequency_Hz=50,mmf_rms_Aturn=50,ambient_C=20,
            P_core_model_W=a['P_core_MODEL_ESTIMATE_W'],P_cu_full_W=a['P_cu_full_W'],P_cu_active_W=a['P_cu_active_W'],P_cu_end_W=a['P_cu_end_unmapped_W'],P_total_model_W=a['P_total_MODEL_ESTIMATE_W'],P_loaded_2d_W=a['P_mapped_2D_MODEL_ESTIMATE_W'],
            delta_T_cross_section_K=t['max_rise_K'],T_max_cross_section_C=t['conditional_T_max_C'],P_out_2d_W=t['Q_out_W'],energy_relative_error=t['energy_relative_error'],linear_relative_residual=t['linear_relative_residual'],medium_fine_delta_percent=t['medium_fine_max_rise_delta_pct'],
            endturn_treatment=c['end_turns']['nominal_thermal_scheme'],temperature_feedback_enabled=False,course_label_eligible=True,training_pool_eligible=False,physical_validation_passed=False,complete_training_label_available=False,conditions_physically_validated=False,
            em_input_path=f"{up['em_directory']}/{sid}_MODEL_ESTIMATE.json",thermal_manifest_path=f"{up['thermal_directory']}/{sid}/run_manifest.json",thermal_field_path=f"{up['thermal_directory']}/{sid}/field.npz"))
        sources.append(dict(sample_id=sid,recorded_input_sha256=m['input_sha256'],thermal_field_sha256=digest(base/sid/'field.npz'),thermal_solver_snapshot_commit=up['thermal_solver_snapshot_commit'],thermal_solver_snapshot_sha256=digest(ROOT/'code/thermal_core_and_copper_model_estimate.py'),run_time_solver_hash_recorded=False,run_time_command_recorded=False))
    write_rows(directory/'baseline_labels.csv',labels)
    dump(directory/'baseline_sources.json',dict(source_head=up['reviewed_main_head'],scope='Post-hoc source snapshot and output hashes; original run records and validation flags unchanged',cases=sources))
    candidates=read_rows(ROOT/'data/design_samples_lhs.csv');features=c['inputs']['features'];space=c['inputs']['design_space']
    coords=np.array([[(float(x[k])-space[k]['lower'])/(space[k]['upper']-space[k]['lower']) for k in features] for x in candidates])
    selected=[int(np.argmin(np.sum((coords-.5)**2,axis=1)))];distance=np.sum((coords-coords[selected[0]])**2,axis=1)
    while len(selected)<min(6,len(candidates)):
        distance[selected]=-1;idx=int(np.argmax(distance));selected.append(idx);distance=np.minimum(distance,np.sum((coords-coords[idx])**2,axis=1))
    pilot_ids=[candidates[i]['sample_id'] for i in selected];preflight=[];seen=set()
    for x in candidates:
        sid=x['sample_id']
        if sid in seen:raise ValueError('Duplicate sample ID: '+sid)
        seen.add(sid);values={k:float(x[k]) for k in features}
        if not values['turns'].is_integer():raise ValueError('Noninteger turns')
        values['turns']=int(values['turns'])
        if not all(math.isfinite(float(x[k])) and space[k]['lower']<=float(x[k])<=space[k]['upper'] for k in features):raise ValueError('Design outside bounds: '+sid)
        d=TransformerDesign(**values,mmf_rms=50,frequency=50,secondary_current_ratio=0);d.validate()
        if not math.isclose(d.core_h,float(x['core_h']),abs_tol=1e-12):raise ValueError('Derived geometry mismatch')
        # Do not use em_model's historical mean-turn-length/copper-loss estimates.
        preflight.append(dict(sample_id=sid,geometry_preflight_passed=True,frequency_Hz=50,mmf_rms_Aturn=50,primary_current_rms_A=d.current_rms,secondary_current_rms_A=0,em_mesh='fine',thermal_max_cell_mm=2,pilot_selected=sid in pilot_ids,pilot_order=pilot_ids.index(sid)+1 if sid in pilot_ids else '',em_solved=False,thermal_solved=False,course_label_eligible=False,owner_next='A_EM_THEN_B_THERMAL_THEN_C_DATASET'))
    write_rows(directory/'lhs120_preflight.csv',preflight)
    write_rows(directory/'pilot_designs.csv',[dict(candidates[i],pilot_order=j+1,reserved_role='development_only',contract_version=version,em_mesh='fine',thermal_max_cell_mm=2,em_solved=False,thermal_solved=False) for j,i in enumerate(selected)])
    semantic=hashlib.sha256(json.dumps(candidates,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    dump(directory/'batch_plan.json',dict(contract_version=version,numerical_protocol=protocol,source_candidates='data/design_samples_lhs.csv',candidate_rows_semantic_sha256=semantic,candidates=len(candidates),geometry_preflight_passed=len(preflight),new_EM_solves_performed=0,new_thermal_solves_performed=0,available_LHS_label_count=0,pilot_ids=pilot_ids,
        pilot_selection='Closest to normalized 5D center, then maximin coverage; development pilot, not train/test split',pilot_split_restriction='Development/train only; exclude final validation/test',
        pilot_gate='A/B publish paired fields under this contract; C verifies schema before scaling. Record failed cases.',next_owner='A',
        A_blocker='Generalize hard-coded S001-S005 EM/loss registry to LHS IDs; explicitly set 50 RMS Aturn and fine mesh; old default is 1500',
        B_blocker='Generalize thermal CLI to LHS IDs, add provenance/mapping counters and keep frozen protocol',
        C_blocker='Adapt new targets/course admission and grouped split; retain physical validation=false; do not train on five baselines'))
    return dict(contract_version=version,baseline_labels=len(labels),preflight_candidates=len(preflight),pilot_ids=pilot_ids,new_solves=0)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--directory',type=Path,default=DATA);args=p.parse_args();print(json.dumps(prepare(args.directory),ensure_ascii=False))
