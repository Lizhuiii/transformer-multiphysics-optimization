"""Replot only member A electromagnetic loss fields and verification summaries."""
from pathlib import Path
import csv
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.tri import Triangulation
from matplotlib.colors import Normalize
from matplotlib.lines import Line2D

ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/'data/member_a_em_release_20261126'


def main():
    rows=list(csv.DictReader((DATA/'five_design_loss_accounting_MODEL_ESTIMATE.csv').open()))
    arrays=[]
    for row in rows:
        with np.load(DATA/'fields'/(row['sample_id']+'_core_MODEL_ESTIMATE.npz')) as z:
            arrays.append({k:z[k] for k in ('nodes_m','triangles','q_core_W_m3')})
    fig,axes=plt.subplots(2,3,figsize=(12,7),layout='constrained')
    norm=Normalize(0,max(float(z['q_core_W_m3'].max()) for z in arrays)/1000)
    for ax,row,z in zip(axes.flat,rows,arrays):
        points=z['nodes_m']*1000;tri=Triangulation(points[:,0],points[:,1],z['triangles'])
        field=ax.tripcolor(tri,facecolors=z['q_core_W_m3']/1000,shading='flat',cmap='inferno',norm=norm,rasterized=True)
        ax.set(title=f"{row['sample_id']}: core estimate {float(row['P_core_MODEL_ESTIMATE_W']):.3f} W",xlabel='x (mm)',ylabel='y (mm)',aspect='equal')
    axes.flat[-1].axis('off')
    fig.colorbar(field,ax=list(axes.flat[:-1]),label='Modeled bulk core heat (kW/m3)',shrink=.8)
    fig.suptitle('50 Hz | 50 RMS A-turn | Open secondary | MODEL ESTIMATE',fontsize=12)
    fig.savefig(ROOT/'figures/fig_03_14_core_heat_MODEL_ESTIMATE.png',dpi=180);plt.close(fig)
    screens=list(csv.DictReader((DATA/'numerical_loss_screens.csv').open()))
    sensitivity=list(csv.DictReader((DATA/'loss_assumption_sensitivity.csv').open()))
    fig,axes=plt.subplots(1,3,figsize=(12.5,3.8),layout='constrained')
    x=np.arange(5);names=[r['sample_id'] for r in rows]
    totals=np.array([float(r['P_total_MODEL_ESTIMATE_W']) for r in rows])
    axes[0].bar(x,totals,color='#335f80');axes[0].set(xticks=x,xticklabels=names,ylabel='Modeled total loss (W)',title='Core + full-winding DC copper')
    for i,y in enumerate(totals):axes[0].text(i,y+1,f'{y:.2f}',ha='center',fontsize=8)
    axes[0].set_ylim(0,115)
    for label,offset,display in [('medium_vs_fine_same_original_domain',-.18,'Medium vs fine'),('margin2_vs_margin4_global_medium',.18,'Air margin 2 vs 4')]:
        values=[float(next(r['relative_difference_percent'] for r in screens if r['sample_id']==n and r['comparison']==label)) for n in names]
        axes[1].bar(x+offset,values,width=.32,label=display)
    axes[1].set(xticks=x,xticklabels=names,ylabel='Core-loss integral difference (%)',title='Numerical screening, not peak validation');axes[1].legend(fontsize=7)
    for i,(name,total) in enumerate(zip(names,[float(r['P_core_MODEL_ESTIMATE_W']) for r in rows])):
        vals={r['scenario']:float(r['P_core_W']) for r in sensitivity if r['sample_id']==name}
        axes[2].plot([i,i],[100*(vals['pixel_low']/total-1),100*(vals['pixel_high']/total-1)],'-',color='#ba7444',lw=6)
        axes[2].plot(i,100*(vals['bulk_B_no_fill_correction_diagnostic']/total-1),'x',color='#335f80')
    axes[2].axhline(0,color='grey',lw=.7);axes[2].set(xticks=x,xticklabels=names,ylabel='Change from selected core loss (%)',title='Pixel stress envelope / no-fill B test')
    axes[2].legend(handles=[Line2D([0],[0],color='#ba7444',lw=4,label='Pixel stress (not CI)'),Line2D([0],[0],marker='x',linestyle='None',color='#335f80',label='No-fill B proxy')],loc='upper right',fontsize=7)
    for ax in axes:ax.grid(axis='y',alpha=.2);ax.set_axisbelow(True)
    fig.savefig(ROOT/'figures/fig_03_15_loss_numerics_MODEL_ESTIMATE.png',dpi=180);plt.close(fig)


if __name__=='__main__':main()
