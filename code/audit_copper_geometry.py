"""Audit historical copper estimates; do not modify solved data or solver helpers.

Alternative rectangular paths assume equal radial build in x and z, uniform turn
occupancy of each allocated winding layer, no leads and no corner rounding.
These assumptions are not determined by the supplied 2D cross-section.
"""
from pathlib import Path
import csv, hashlib, json, math
from run_batch import read_csv
from em_model import TransformerDesign
from build_femm_model import build_geometry

ROOT=Path(__file__).resolve().parents[1]


def rectangular_lengths(core_w,depth,primary_delta,secondary_delta):
    vals=(core_w,depth,primary_delta,secondary_delta)
    if any(not math.isfinite(v) or v<=0 for v in vals):raise ValueError('positive finite dimensions required')
    return tuple(2*(core_w+depth)+8*delta for delta in (primary_delta,secondary_delta))


def audit(sample):
    d=TransformerDesign(core_w=float(sample['core_w']),window_h=float(sample['window_h']),turns=int(sample['turns']),wire_r=float(sample['wire_r']),h_conv=float(sample['h_conv']),mmf_rms=50)
    d.validate();g=build_geometry(d)['winding_regions']
    delta={}
    for winding in ('primary','secondary'):
        box=g[winding+'_right'];center=(box[0]+box[2])/2
        delta[winding]=center-d.core_w/2
    lp,ls=rectangular_lengths(d.core_w,d.stack_depth,delta['primary'],delta['secondary'])
    area=math.pi*float(sample['wire_r'])**2
    rp=d.rho_cu*d.turns*lp/area;rs=d.rho_cu*d.turns*ls/area;i=50/d.turns
    candidate=i*i*(rp+rs)
    historical=float(d.copper_loss_estimate)
    return dict(sample_id=sample['sample_id'],mmf_rms_Aturn=50,core_w_m=d.core_w,window_h_m=d.window_h,stack_depth_m=d.stack_depth,
        turns=d.turns,wire_area_m2=area,current_rms_A=i,rho_cu_ohm_m=d.rho_cu,
        old_mean_turn_length_m=d.mean_turn_length,old_equal_resistance_ohm=d.resistance_per_winding,
        old_two_winding_copper_W=historical,
        assumed_primary_delta_xz_m=delta['primary'],assumed_secondary_delta_xz_m=delta['secondary'],
        candidate_primary_mean_length_m=lp,candidate_secondary_mean_length_m=ls,
        candidate_primary_R_ohm=rp,candidate_secondary_R_ohm=rs,
        candidate_equal_current_primary_W=i*i*rp,candidate_equal_current_secondary_W=i*i*rs,
        candidate_equal_current_total_W=candidate,
        candidate_open_secondary_copper_W=i*i*rp,
        candidate_vs_old_change_pct=100*(candidate/historical-1),
        status='assumption_comparison_not_validated_copper_label')


def main():
    samples=read_csv(ROOT/'data/design_samples.csv');rows=[audit(s) for s in samples]
    old={r['sample_id']:r for r in read_csv(ROOT/'data/designs_50_checked.csv')}
    for row in rows:
        if not math.isclose(row['old_two_winding_copper_W'],float(old[row['sample_id']]['P_cu_W']),rel_tol=1e-10):
            raise ValueError('historical copper result differs from reproduced formula')
    with (ROOT/'data/copper_geometry_audit_50.csv').open('w',newline='',encoding='utf-8-sig') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    inputs=['data/design_samples.csv','data/designs_50_checked.csv','data/benchmark_conditions.json','code/em_model.py','code/build_femm_model.py']
    manifest=dict(audit_revision='copper-geometry-audit-v1',solver_changed=False,solved_results_changed=False,
        candidate_validated=False,reference_temperature_C=None,
        assumptions=['rectangular_centerline_turns_about_core_z_axis','uniform_turn_occupancy_of_allocated_radial_blocks','same_layer_radial_offsets_in_x_and_z','no_lead_lengths_or_corner_rounding','constant_existing_resistivity','equal_current_two_winding_comparison_separate_from_open_secondary_EM'],
        input_sha256={n:hashlib.sha256((ROOT/n).read_bytes()).hexdigest() for n in inputs})
    (ROOT/'data/copper_geometry_audit_sources.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    for row in rows:print(row['sample_id'],f"old={row['old_two_winding_copper_W']:.8f} W; conditional two-winding={row['candidate_equal_current_total_W']:.8f} W; change={row['candidate_vs_old_change_pct']:.2f}%")


if __name__=='__main__':main()
