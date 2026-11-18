"""Check S002-S005 at 50 RMS A-turn using frozen medium results + 8 new solves.

python code/run_member_a_mesh_designs.py --prepare-only
python code/run_member_a_mesh_designs.py --run
python code/run_member_a_mesh_designs.py --run --resume results/member_a_mesh_designs_50/TIMESTAMP
"""
from __future__ import annotations
import argparse
import csv
import hashlib
import json
import math
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from run_batch import read_csv, build_command
from run_member_a_designs import validate_input, check_solved

ROOT = Path(__file__).resolve().parents[1]
IDS = ('S002', 'S003', 'S004', 'S005')
NEW_MESHES = ('coarse', 'fine')
CRITERION = .03


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_baseline(root=ROOT, baseline=None):
    baseline = baseline or root/'data/mesh_designs50_baseline'
    manifest = json.loads((baseline/'manifest.json').read_text(encoding='utf-8'))
    for name, expected in manifest['files'].items():
        if digest(baseline/name) != expected:
            raise ValueError('frozen baseline hash mismatch: '+name)
    for name, expected in manifest['solver_files'].items():
        if digest(root/name) != expected:
            raise ValueError('solver changed since medium solves: '+name)
    for name in ('benchmark_conditions.json', 'design_samples.csv'):
        if digest(root/'data'/name) != manifest['files'][name]:
            raise ValueError('current benchmark differs from frozen medium run: '+name)
    config = json.loads((baseline/'benchmark_conditions.json').read_text(encoding='utf-8'))
    samples = read_csv(baseline/'design_samples.csv')
    validate_input(config, samples)
    if config['mmf_rms_Aturn'] != 50:
        raise ValueError('only 50 RMS A-turn is supported')
    medium = read_csv(baseline/'designs_50_checked.csv')
    if [x['sample_id'] for x in medium] != config['sample_ids']:
        raise ValueError('baseline IDs are not the verified five designs')
    for row in medium:
        if row['mesh'] != 'medium' or float(row['mmf_rms_Aturn']) != 50 or float(row['valid']) != 0:
            raise ValueError('invalid baseline condition')
        for key in ('B_max_T','B_rms_T','P_cu_W','core_volume_m3','nodes','elements'):
            value=float(row[key])
            if not math.isfinite(value) or value <= 0:
                raise ValueError('invalid baseline value: '+key)
    return config, samples, {x['sample_id']:x for x in medium}, manifest


def fine_relative_error(medium, fine):
    medium, fine = float(medium), float(fine)
    if not math.isfinite(medium) or not math.isfinite(fine) or medium <= 0 or fine <= 0:
        raise ValueError('magnetic indicators must be finite and positive')
    return abs(medium-fine)/abs(fine)


def compare_case(sid, coarse, medium, fine):
    rows=(coarse,medium,fine)
    for key in ('nodes','elements'):
        if not (int(coarse[key]) < int(medium[key]) < int(fine[key])):
            raise ValueError(sid+': mesh counts did not increase: '+key)
    for row in rows:
        for key in ('core_volume_m3','P_cu_W'):
            value=float(row[key]); reference=float(medium[key])
            if not math.isfinite(value) or not math.isclose(value,reference,rel_tol=1e-8,abs_tol=1e-12):
                raise ValueError(sid+': geometry/copper estimate changed across meshes: '+key)
    errors={key:fine_relative_error(medium[key],fine[key]) for key in ('B_max_T','B_rms_T')}
    return dict(sample_id=sid, B_max_medium_T=medium['B_max_T'], B_max_fine_T=fine['B_max_T'],
        B_max_relative_error=errors['B_max_T'], B_rms_medium_T=medium['B_rms_T'],
        B_rms_fine_T=fine['B_rms_T'], B_rms_relative_error=errors['B_rms_T'],
        criterion=CRITERION, medium_within_3pct=all(v<=CRITERION for v in errors.values()),
        scope='50_RMS_Aturn_this_geometry_magnetic_indicators_only')


def write_csv(path, rows):
    with path.open('w',newline='',encoding='utf-8-sig') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)


def checked_case(case, sample, config, mesh):
    changed=dict(config,mesh=mesh)
    _,stats=check_solved(case,sample,changed)
    return dict(sample_id=sample['sample_id'],mesh=mesh,
        **{k:stats[k] for k in ('B_max_T','B_rms_T','P_cu_W','core_volume_m3','nodes','elements')})


def case_hashes(case):
    return {name:digest(case/name) for name in ('design.json','diagnostics.csv','fem_results.csv','model.fem','model.ans','export/fields.csv','export/mesh_nodes.csv','export/mesh_elements.csv')}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    mode=p.add_mutually_exclusive_group(required=True)
    mode.add_argument('--run',action='store_true');mode.add_argument('--prepare-only',action='store_true')
    p.add_argument('--outdir',type=Path);p.add_argument('--resume',type=Path)
    a=p.parse_args()
    if a.resume and (not a.run or a.outdir):p.error('--resume requires --run and no --outdir')
    try: config,samples,medium,manifest=load_baseline()
    except (OSError,ValueError,KeyError) as exc:p.error(str(exc))
    if a.run:
        if sys.platform != 'win32':p.error('Actual FEMM solving requires Windows; use --prepare-only here.')
        try:import win32com.client  # noqa: F401
        except ImportError:p.error('Install dependencies: python -m pip install -r requirements.txt')
    out=(a.resume or a.outdir or ROOT/'results/member_a_mesh_designs_50'/datetime.now().strftime('%Y%m%d_%H%M%S_%f')).resolve()
    report=out/'run_status.json'
    if a.resume:
        status=json.loads(report.read_text(encoding='utf-8'))
        if status['mode']!='solve' or status['baseline_manifest_sha256']!=digest(ROOT/'data/mesh_designs50_baseline/manifest.json'):
            p.error('resume mode/baseline mismatch')
        for name in manifest['files']:
            if digest(out/'baseline'/name)!=manifest['files'][name]:p.error('resume baseline snapshot differs')
    else:
        out.mkdir(parents=True,exist_ok=False)
        shutil.copytree(ROOT/'data/mesh_designs50_baseline',out/'baseline')
        status=dict(mode='solve' if a.run else 'prepare_only', overall='in_progress',
            baseline_manifest_sha256=digest(ROOT/'data/mesh_designs50_baseline/manifest.json'),
            model_revision=config['model_revision'],mmf_rms_Aturn=50,frequency_Hz=50,
            completed_cases=[],case_sha256={},medium_results_reused=True,
            core_loss_calibrated=False,thermal_solved=False)
    def save():report.write_text(json.dumps(status,indent=2),encoding='utf-8')
    status['overall']='in_progress';status.pop('error',None);status.pop('failed_case',None);save()
    print('Output:',out,flush=True)
    selected=[s for s in samples if s['sample_id'] in IDS]
    all_rows=[];comparisons=[]
    for index,(sample,mesh) in enumerate(((s,m) for s in selected for m in NEW_MESHES),1):
        sid=sample['sample_id'];label=sid+'/'+mesh;case=out/mesh/sid
        try:
            if label in status['completed_cases']:
                if status['case_sha256'][label]!=case_hashes(case):raise ValueError('completed case changed; cannot resume')
                checked_case(case,sample,config,mesh)
                print(f'[{index}/8] {label}: verified existing solution',flush=True)
                continue
            command=build_command(sample,ROOT/'code/build_femm_model.py',out/mesh,mesh,None,True,mmf=50)
            if not a.run:command.remove('--run')
            print(f'[{index}/8] {label}: '+('solving' if a.run else 'preparing only'),flush=True)
            with (out/(sid+'_'+mesh+'.log')).open('w',encoding='utf-8') as log:
                subprocess.run(command,cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,check=True)
            if a.run:
                checked_case(case,sample,config,mesh)
                status['case_sha256'][label]=case_hashes(case)
            status['completed_cases'].append(label);save()
        except (OSError,ValueError,KeyError,StopIteration,subprocess.CalledProcessError) as exc:
            status.update(overall='failed',failed_case=label,error=str(exc));save()
            print('FAILED:',label,exc,'\nRead case log and run_status.json in',out,file=sys.stderr)
            return 1
    if a.run:
        try:
            for s in selected:
                sid=s['sample_id'];c=checked_case(out/'coarse'/sid,s,config,'coarse');f=checked_case(out/'fine'/sid,s,config,'fine')
                m=dict(sample_id=sid,mesh='medium',**{k:medium[sid][k] for k in ('B_max_T','B_rms_T','P_cu_W','core_volume_m3','nodes','elements')})
                all_rows.extend((c,m,f));comparisons.append(compare_case(sid,c,m,f))
            write_csv(out/'mesh_summary.csv',all_rows);write_csv(out/'mesh_comparison.csv',comparisons)
        except (OSError,ValueError,KeyError) as exc:
            status.update(overall='failed_validation',error=str(exc));save();print(str(exc),file=sys.stderr);return 1
        status['overall']='solved_compared_loss_uncalibrated'
        status['all_medium_within_3pct']=all(x['medium_within_3pct'] for x in comparisons)
        save()
        for row in comparisons:
            print(row['sample_id'],f"Bmax error={row['B_max_relative_error']:.3%}; spatial RMS error={row['B_rms_relative_error']:.3%}; within 3%={row['medium_within_3pct']}")
        archive=shutil.make_archive(str(out),'zip',root_dir=out.parent,base_dir=out.name)
        print('UPLOAD THIS ZIP:',archive,flush=True)
    else:
        status['overall']='prepared_not_solved';save()
    print('Finished:',status['overall'])
    print('No calibrated core loss, total loss or temperature result is claimed.')
    return 0


if __name__=='__main__':raise SystemExit(main())
