"""Verify five solved benchmark cases and produce consistent comparison plots.

python code/analyze_designs_50.py --run-dir results/member_a_designs_50/TIMESTAMP
Optional --source-zip records the original archive hash without publishing paths.
"""
from __future__ import annotations
import argparse
import csv
import hashlib
import json
import math
import re
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
import numpy as np

from run_batch import read_csv, write_results
from run_member_a_designs import validate_input, check_solved

ROOT=Path(__file__).resolve().parents[1]


def parse_phasor(text):
    parts=re.split(r"([+-])I\*", text.strip(), maxsplit=1)
    value=complex(float(parts[0]), float(parts[2])*(1 if parts[1]=="+" else -1)) if len(parts)==3 else complex(text)
    if not math.isfinite(value.real) or not math.isfinite(value.imag):
        raise ValueError("nonfinite vector potential")
    return value


def read_grid(path):
    rows=read_csv(path)
    xs=np.array(sorted({float(r["x"]) for r in rows}))
    ys=np.array(sorted({float(r["y"]) for r in rows}))
    xi={x:i for i,x in enumerate(xs)}; yi={y:i for i,y in enumerate(ys)}
    a=np.full((len(ys),len(xs)), complex(np.nan,np.nan)); b=np.full(a.shape,np.nan)
    seen=set()
    for r in rows:
        x,y=float(r["x"]),float(r["y"])
        if not math.isfinite(x) or not math.isfinite(y) or (x,y) in seen:
            raise ValueError("nonfinite or repeated sampling coordinates")
        seen.add((x,y)); value=float(r["Bmag"])
        if not math.isfinite(value) or value<0: raise ValueError("invalid magnetic magnitude")
        a[yi[y],xi[x]]=parse_phasor(r["A"]); b[yi[y],xi[x]]=value
    x,y=np.meshgrid(xs,ys)
    return x,y,a,b


def draw_geometry(ax,g):
    for key in ("core","left_window","right_window"):
        x0,y0,x1,y1=g[key]
        ax.add_patch(Rectangle((x0,y0),x1-x0,y1-y0,fill=False,color="black",lw=.65))
    for rect in g["winding_regions"].values():
        x0,y0,x1,y1=rect
        ax.add_patch(Rectangle((x0,y0),x1-x0,y1-y0,fill=False,color="#444444",lw=.5))


def panel_figures(cases):
    xmax=max(max(abs(c["meta"]["geometry"]["core"][i]) for i in (0,2)) for c in cases)*1.13
    ymax=max(max(abs(c["meta"]["geometry"]["core"][i]) for i in (1,3)) for c in cases)*1.13
    vmax=math.ceil(max(float(np.nanmax(c["grid"][3])) for c in cases)*10)/10
    amax=max(float(np.nanmax(abs(c["grid"][2].real))) for c in cases)
    # Exclude the zero-potential contour, which coincides with parts of the
    # truncated outer boundary and can obscure the useful nonzero contours.
    levels=np.linspace(-amax,amax,22)
    for kind in ("bfield","fluxlines"):
        fig,axes=plt.subplots(2,3,figsize=(10.6,7.1),layout="constrained")
        for ax,c in zip(axes.ravel(),cases):
            x,y,a,b=c["grid"]
            if kind=="bfield":
                color=ax.contourf(x,y,np.ma.masked_invalid(b),levels=np.linspace(0,vmax,51),cmap="viridis",extend="neither")
            else:
                ax.contour(x,y,np.ma.masked_invalid(a.real),levels=levels,colors="#253c52",linewidths=.65)
            draw_geometry(ax,c["meta"]["geometry"])
            ax.set(xlim=(-xmax,xmax),ylim=(-ymax,ymax),xlabel="x (m)",ylabel="y (m)",title=c["sample_id"])
            ax.set_aspect("equal")
        note=axes.ravel()[-1];note.axis("off")
        if kind=="bfield":
            note.text(.02,.92,"50 Hz | 50 RMS A turn\nMedium meshes\n\nCommon limits and color scale\n\nImage: point-sampled magnitude\nTable: core-centroid maximum\n\nSampling can miss local peaks.",va="top",fontsize=9,linespacing=1.4)
            cb=fig.colorbar(color,ax=list(axes.ravel()[:5]),shrink=.78,pad=.025,label="Phasor magnitude indicator (T)")
            cb.set_ticks(np.linspace(0,vmax,6))
            filename="fig_03_10_designs50_bfield.png"
        else:
            note.text(.02,.92,"50 Hz | 50 RMS A turn\nMedium meshes\n\nCommon spatial limits\nCommon contour spacing\n\nContours: Re(Az), phase = 0\nPotential unit: Wb/m\nSolid/dashed: potential sign\nZero contour omitted\n\nContours do not show direction.",va="top",fontsize=9,linespacing=1.4)
            filename="fig_03_11_designs50_fluxlines.png"
        fig.savefig(ROOT/"figures"/filename,dpi=240,bbox_inches="tight",pad_inches=.08);plt.close(fig)


def compare_plot(rows):
    fig,axes=plt.subplots(1,3,figsize=(10.5,3.6),layout="constrained")
    ids=[r["sample_id"] for r in rows];x=np.arange(len(rows))
    axes[0].plot(x,[r["B_max_T"] for r in rows],"o-",label="Core-centroid maximum")
    axes[0].plot(x,[r["B_rms_T"] for r in rows],"s-",label="Spatial RMS")
    axes[0].set(ylabel="Phasor magnitude indicator (T)",title="Magnetic response",ylim=(0,2.2));axes[0].legend(fontsize=7.5)
    power=[r["P_cu_W"] for r in rows]
    axes[1].bar(x,power,color="#32658a",width=.65)
    for i,v in enumerate(power):axes[1].text(i,v+.009,f"{v:.3f}",ha="center",fontsize=8)
    axes[1].set(ylabel="Analytical copper loss (W)",title="Copper estimate",ylim=(0,.57))
    axes[2].bar(x,[1000*r["core_volume_m3"] for r in rows],color="#7a8e65",width=.65)
    axes[2].set(ylabel="Geometric core volume (litre)",title="Core size")
    for ax in axes:
        ax.set_xticks(x,ids,rotation=30);ax.grid(axis="y",alpha=.2);ax.set_axisbelow(True)
    fig.savefig(ROOT/"figures/fig_03_12_designs50_comparison.png",dpi=240);plt.close(fig)


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--run-dir",required=True,type=Path);p.add_argument("--source-zip",type=Path)
    args=p.parse_args();r=args.run_dir
    config=json.loads((r/"benchmark_conditions.json").read_text());samples=read_csv(r/"design_samples.csv")
    validate_input(config,samples)
    if config["mmf_rms_Aturn"]!=50:raise ValueError("this analysis is limited to the 50 RMS A-turn benchmark")
    status=json.loads((r/"run_status.json").read_text())
    if status["overall"]!="solved_fields_exported_loss_uncalibrated" or status["completed_cases"]!=config["sample_ids"]:
        raise ValueError("batch did not complete")
    for name,key in (("benchmark_conditions.json","config_sha256"),("design_samples.csv","samples_sha256")):
        if hashlib.sha256((r/name).read_bytes()).hexdigest()!=status[key]:raise ValueError("snapshot hash mismatch")
    cases=[];summaries=[];results=[];sources=[]
    for sample in samples:
        sid=sample["sample_id"];case=r/sid
        row,stats=check_solved(case,sample,config);results.append(row)
        meta=json.loads((case/"design.json").read_text());grid=read_grid(case/"export/fields.csv")
        d={q["quantity"]:q["value"] for q in read_csv(case/"diagnostics.csv")}
        nodes=read_csv(case/"export/mesh_nodes.csv");elements=read_csv(case/"export/mesh_elements.csv")
        node_ids={int(v["id"]) for v in nodes}
        if len(nodes)!=stats["nodes"] or len(elements)!=stats["elements"] or any(int(e[k]) not in node_ids for e in elements for k in ("n1","n2","n3")):
            raise ValueError("export mesh connectivity/count mismatch")
        summaries.append({"sample_id":sid,"mmf_rms_Aturn":50,"mesh":"medium",
            "turns":int(sample["turns"]),"wire_r_m":float(sample["wire_r"]),
            "current_rms_A":50/float(sample["turns"]),"J_est_A_m2":float(d["J_max_A_m2"]),
            "B_max_T":stats["B_max_T"],"B_rms_T":stats["B_rms_T"],"P_cu_W":stats["P_cu_W"],
            "core_volume_m3":stats["core_volume_m3"],"nodes":stats["nodes"],"elements":stats["elements"],
            "point_grid_B_max_T":float(np.nanmax(grid[3])),"field_sample_count":int(np.isfinite(grid[3]).sum()),
            "valid":0,"status":stats["status"]})
        cases.append(dict(sample_id=sid,meta=meta,grid=grid))
        for filename in ("design.json","diagnostics.csv","fem_results.csv","export/fields.csv","export/mesh_nodes.csv","export/mesh_elements.csv"):
            sources.append(dict(file=f"{sid}/{filename}",sha256=hashlib.sha256((case/filename).read_bytes()).hexdigest()))
    with (ROOT/"data/designs_50_checked.csv").open("w",newline="",encoding="utf-8") as f:
        w=csv.DictWriter(f,fieldnames=list(summaries[0]));w.writeheader();w.writerows(summaries)
    write_results(ROOT/"data/fem_results_v2_benchmark50.csv",results)
    provenance=dict(benchmark_id=config["benchmark_id"],config_sha256=status["config_sha256"],
        samples_sha256=status["samples_sha256"],loss_calibrated=False,thermal_solved=False,files=sources)
    if args.source_zip:
        provenance["source_archive"]={"filename":args.source_zip.name,"sha256":hashlib.sha256(args.source_zip.read_bytes()).hexdigest()}
    (ROOT/"data/designs_50_sources.json").write_text(json.dumps(provenance,indent=2),encoding="utf-8")
    plt.rcParams.update({"font.family":"DejaVu Sans","font.size":9,"axes.spines.top":False,"axes.spines.right":False})
    panel_figures(cases);compare_plot(summaries)
    print("Five cases verified; three figures and checked CSVs produced. Loss and thermal fields remain incomplete.")


if __name__=="__main__":main()
