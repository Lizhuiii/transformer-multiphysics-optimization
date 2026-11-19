"""Verify returned 15-case raw air study and retain its failed criterion honestly.

python code/analyze_air50.py --run-dir PATH --archive PATH
The archive must be retained separately; large FEMM solutions are not committed.
"""
from pathlib import Path
import argparse,json,math,hashlib,csv
from run_member_a_air_check import load_baseline,digest,all_case_hashes,verify_case,comparison,FACTORS,STUDY_REVISION,ROOT
from run_member_a_mesh_designs import write_csv

def verify(run,archive,root=ROOT):
    cfg,samples,medium,_=load_baseline(root=root)
    status=json.loads((run/'run_status.json').read_text())
    if status['mode']!='solve' or status['study_revision']!=STUDY_REVISION or status['overall']!='solved_air_compared_loss_uncalibrated':
        raise ValueError('not a completed physical solver run')
    for name,sha in status['input_sha256'].items():
        if digest(root/name)!=sha:raise ValueError('source snapshot differs: '+name)
    for name in ('benchmark_conditions.json','design_samples.csv'):
        if digest(run/name)!=digest(root/'data'/name):raise ValueError('run input differs: '+name)
    expected={s['sample_id']+f'/margin_{f}' for s in samples for f in FACTORS}
    if len(status['completed_cases'])!=15 or set(status['completed_cases'])!=expected or set(status['case_sha256'])!=expected:
        raise ValueError('not exactly fifteen cases')
    rows=[];comparisons=[]
    for s in samples:
        by={}
        for f in FACTORS:
            label=s['sample_id']+f'/margin_{f}';case=run/f'margin_{f}'/s['sample_id']
            if status['case_sha256'][label]!=all_case_hashes(case):raise ValueError('case files differ: '+label)
            v=verify_case(case,s,cfg,f);v['air_margin_factor']=f
            # These are magnetic diagnostics. The raw P_cu belongs to a deprecated formula.
            v.pop('P_cu_W');v['copper_label']='excluded_legacy_formula'
            v['core_loss_calibrated']=False;v['thermal_solved']=False
            rows.append(v);by[f]=v
        for k in ('B_max_T','B_rms_T','core_volume_m3'):
            if not math.isclose(by[1][k],float(medium[s['sample_id']][k]),rel_tol=1e-6,abs_tol=1e-10):
                raise ValueError('original-margin repeat differs')
        comparisons.append(comparison(s['sample_id'],by))
    if status['all_factor2_within_1pct']!=all(v['factor2_within_1pct_of_factor4'] for v in comparisons):
        raise ValueError('claimed criterion differs')
    return rows,comparisons,dict(source_archive_name=archive.name,source_archive_sha256=digest(archive),
        source_library_file_id='libfile_804ee1ad21a48191a5bc3fd4c2884231',run_id=run.name,
        study_revision=STUDY_REVISION,verification='passed_raw_files_and_recomputed_diagnostics',
        input_sha256=status['input_sha256'],case_sha256=status['case_sha256'],verified_cases=15,
        criterion=.01,reference_margin_factor=4,designs_meeting_joint_criterion=sum(v['factor2_within_1pct_of_factor4'] for v in comparisons),
        air_boundary_joint_criterion_satisfied=all(v['factor2_within_1pct_of_factor4'] for v in comparisons),
        grid_retriangulation_changed=True,core_loss_calibrated=False,thermal_solved=False)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--run-dir',required=True,type=Path);p.add_argument('--archive',required=True,type=Path);a=p.parse_args()
    rows,comp,manifest=verify(a.run_dir,a.archive)
    out=['data/air50_checked.csv','data/air50_comparison_checked.csv']
    write_csv(ROOT/out[0],rows);write_csv(ROOT/out[1],comp)
    manifest['output_sha256']={n:digest(ROOT/n) for n in out}
    (ROOT/'data/air50_sources.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    import matplotlib;matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig,axes=plt.subplots(1,2,figsize=(9,3.6),layout='constrained')
    for ax,key,title in zip(axes,('B_max_T','B_rms_T'),('Maximum phasor norm','Volume spatial RMS of phasor norm')):
        ax.bar([v['sample_id'] for v in comp],[100*v[f'factor2_{key}_relative_error'] for v in comp],color='#315d82')
        ax.axhline(1,color='#9f3b32',linestyle='--',label='Predeclared 1% criterion')
        ax.set_ylim(0,1.8);ax.set_ylabel('Relative difference (%)');ax.set_title(title,fontsize=10);ax.legend(fontsize=8,loc='upper left')
        for i,v in enumerate(comp):
            val=100*v[f'factor2_{key}_relative_error'];ax.text(i,val+.035,f'{val:.4f}',ha='center',fontsize=8)
    fig.suptitle('Air margin 2x vs 4x | 50 Hz | 50 RMS A-turn',fontsize=12)
    fig.savefig(ROOT/'figures/air50_comparison.png',dpi=200);plt.close(fig)
    print(json.dumps({k:v for k,v in manifest.items() if k not in ('input_sha256','case_sha256','output_sha256')},indent=2))

if __name__=='__main__':main()
