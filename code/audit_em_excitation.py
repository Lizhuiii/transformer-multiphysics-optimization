"""Summarize archived FEMM runs and prepare a corrected sweep (no fabricated solves)."""
from __future__ import annotations
import argparse
import csv
import json
import subprocess
import sys
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]

def summarize():
    cases = [ROOT / 'results/mmf_probe' / f'M{m}' for m in (400,600,800)]
    cases += [ROOT / 'results/mesh_convergence/coarse/S001']
    rows = []
    for case in cases:
        if not (case/'diagnostics.csv').exists():
            continue
        meta=json.loads((case/'design.json').read_text())
        with (case/'diagnostics.csv').open(newline='') as f:
            diag={r['quantity']:r['value'] for r in csv.DictReader(f)}
        n=meta['design']['turns']; m=meta['design']['mmf_rms']
        rows.append(dict(sample_id=meta['sample_id'],input_mmf_label=m,
            actual_side_peak_Aturn=m/2,actual_side_rms_Aturn=m/(2*2**0.5),
            B_max_T=diag['B_max_T'],B_spatial_rms_T=diag['B_rms_T'],
            P_cu_formula_W=diag['P_cu_W'],mesh=diag['mesh_level'],
            status='legacy_excitation_requires_rerun',source=str(case.relative_to(ROOT))))
    out=ROOT/'data/mmf_audit_legacy.csv'
    if len(rows)!=4:
        # A fresh Git checkout intentionally excludes large archived FEM files.
        # Regenerate the same plot from the committed, traceable summary.
        if not out.exists():
            raise RuntimeError('Need archived diagnostics or committed data/mmf_audit_legacy.csv')
        with out.open(newline='') as f: rows=list(csv.DictReader(f))
        for row in rows: row['input_mmf_label']=float(row['input_mmf_label'])
    else:
        with out.open('w',newline='') as f:
            w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    fig,ax=plt.subplots(figsize=(7,4.5),layout='constrained')
    x=[r['input_mmf_label'] for r in rows]
    ax.plot(x,[float(r['B_max_T']) for r in rows],'o-',label='Maximum phasor magnitude')
    ax.plot(x,[float(r['B_spatial_rms_T']) for r in rows],'s-',label='Spatial RMS of phasor magnitudes')
    ax.set(xlabel='Archived input MMF label (A turn; not actual RMS MMF)',ylabel='Flux density (T)',title='Archived excitation sweep — coarse mesh, legacy convention')
    ax.legend();ax.grid(alpha=.25)
    fig.savefig(ROOT/'figures/fig_03_07_mmf_audit_legacy.png',dpi=200)
    plt.close(fig)
    print(out)

def prepare(run=False):
    for mmf in (25,50,100,200,400,600,800,1500):
        command=[sys.executable,str(ROOT/'code/build_femm_model.py'),
            '--sample-id',f'M{mmf:04d}','--mmf',str(mmf),'--mesh','coarse',
            '--outdir',str(ROOT/'results/mmf_sweep_v2')]
        if run: command.append('--run')
        subprocess.run(command,cwd=ROOT,check=True)
    print('Corrected scripts generated; no FEMM solve was performed.' if not run else 'Sweep solved; inspect diagnostics before freezing a working point.')

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--prepare',action='store_true');p.add_argument('--run',action='store_true')
    a=p.parse_args()
    if a.prepare or a.run:prepare(a.run)
    else:summarize()
