"""Independently verify the four-design mesh archive and plot fine-reference errors."""
from pathlib import Path
import argparse, hashlib, json, math, shutil
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
from run_batch import read_csv
from run_member_a_mesh_designs import ROOT, IDS, load_baseline, checked_case, case_hashes, compare_case, write_csv, digest
from analyze_designs_50 import read_grid


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run-dir',type=Path,required=True);p.add_argument('--source-zip',type=Path,required=True)
    a=p.parse_args();d=a.run_dir
    cfg,samples,medium,manifest=load_baseline()
    status=json.loads((d/'run_status.json').read_text(encoding='utf-8'))
    expected=[sid+'/'+mesh for sid in IDS for mesh in ('coarse','fine')]
    if status['overall']!='solved_compared_loss_uncalibrated' or status['mode']!='solve' or status['completed_cases']!=expected:
        raise ValueError('incomplete solve batch')
    if status['baseline_manifest_sha256']!=digest(ROOT/'data/mesh_designs50_baseline/manifest.json'):
        raise ValueError('baseline manifest differs')
    for name,sha in manifest['files'].items():
        if digest(d/'baseline'/name)!=sha:raise ValueError('baseline snapshot differs')
    all_rows=[];comparisons=[];sources=[]
    for s in samples:
        sid=s['sample_id']
        if sid not in IDS:continue
        by={}
        for mesh in ('coarse','fine'):
            case=d/mesh/sid;label=sid+'/'+mesh
            hashes=case_hashes(case)
            if hashes!=status['case_sha256'][label]:raise ValueError('source hash mismatch: '+label)
            stats=checked_case(case,s,cfg,mesh)
            nodes=read_csv(case/'export/mesh_nodes.csv');elems=read_csv(case/'export/mesh_elements.csv')
            ids={int(n['id']) for n in nodes}
            if len(ids)!=len(nodes) or len(nodes)!=stats['nodes'] or len(elems)!=stats['elements'] or any(int(e[k]) not in ids for e in elems for k in ('n1','n2','n3')):
                raise ValueError('invalid exported mesh: '+label)
            read_grid(case/'export/fields.csv')  # finite coordinates, magnitudes and complex potentials
            by[mesh]=stats
            sources.extend({'file':label+'/'+name,'sha256':sha} for name,sha in hashes.items())
        m=dict(sample_id=sid,mesh='medium',**{k:medium[sid][k] for k in ('B_max_T','B_rms_T','P_cu_W','core_volume_m3','nodes','elements')})
        all_rows.extend((by['coarse'],m,by['fine']))
        comparisons.append(compare_case(sid,by['coarse'],m,by['fine']))
    exported=read_csv(d/'mesh_comparison.csv')
    if len(exported)!=len(comparisons):raise ValueError('comparison row count differs')
    for expected_row,row in zip(comparisons,exported):
        for k,v in expected_row.items():
            if isinstance(v,bool):same=row[k]==str(v)
            elif isinstance(v,(int,float)):same=math.isclose(float(row[k]),v,rel_tol=1e-10,abs_tol=1e-12)
            else:same=row[k]==v
            if not same:raise ValueError('exported comparison differs: '+k)
    original_summary=read_csv(d/'mesh_summary.csv')
    if len(original_summary)!=len(all_rows):raise ValueError('summary row count differs')
    for expected_row,row in zip(all_rows,original_summary):
        for k,v in expected_row.items():
            if k in ('sample_id','mesh'):same=row[k]==v
            else:same=math.isclose(float(row[k]),float(v),rel_tol=1e-10,abs_tol=1e-12)
            if not same:raise ValueError('exported summary differs: '+k)
    write_csv(ROOT/'data/mesh_designs50_checked.csv',all_rows)
    write_csv(ROOT/'data/mesh_designs50_comparison_checked.csv',comparisons)
    provenance=dict(source_zip=a.source_zip.name,source_zip_sha256=digest(a.source_zip),
        baseline_manifest_sha256=status['baseline_manifest_sha256'],verified_cases=8,
        loss_calibrated=False,thermal_solved=False,files=sources)
    (ROOT/'data/mesh_designs50_sources.json').write_text(json.dumps(provenance,indent=2),encoding='utf-8')
    fig,axes=plt.subplots(1,2,figsize=(9.5,3.6),layout='constrained')
    for ax,key,title in zip(axes,('B_max_relative_error','B_rms_relative_error'),('Core-centroid maximum','Spatial RMS of phasor magnitudes')):
        vals=[100*c[key] for c in comparisons];x=np.arange(4)
        ax.bar(x,vals,width=.6,color='#32658a');ax.axhline(3,color='#aa4933',ls='--',label='3% comparison criterion')
        for i,v in enumerate(vals):ax.text(i,v+.06,f'{v:.3f}%',ha='center',fontsize=9)
        ax.set(xticks=x,xticklabels=IDS,ylim=(0,3.5),ylabel='Medium vs fine relative difference (%)',title=title)
        ax.grid(axis='y',alpha=.2);ax.set_axisbelow(True)
    axes[0].legend(fontsize=8)
    fig.savefig(ROOT/'figures/fig_03_13_designs50_mesh.png',dpi=240);plt.close(fig)
    print(json.dumps(comparisons,indent=2));print('Verified 8 actual solves, 64 file hashes, mesh connectivity and field data.')


if __name__=='__main__':main()
