"""Versioned rectangular winding loss model, leaving historical FEMM files intact."""
from pathlib import Path
import csv, hashlib, json, math
from run_batch import read_csv
from build_femm_model import build_geometry
from em_model import TransformerDesign

REVISION='cu-rect-v1-constant-rho'
ROOT=Path(__file__).resolve().parents[1]


def validate_model(model):
    expected = dict(revision=REVISION, basis='explicit_self_defined_course_numerical_model',
        stack_depth_m=.12, clearance_m=.010, layer_gap_m=.004, allocated_width_fraction=.72,
        rho_cu_ohm_m=1.72e-8, resistivity_reference_temperature_C=None, temperature_feedback_enabled=False,
        primary_layer='inner', secondary_layer='outer', turn_distribution='uniform_within_allocated_layer',
        xz_radial_offset='same_in_x_and_z_at_each_turn', path='rectangular_centerline_in_xz_plane',
        corner_rounding_included=False, lead_length_m=0, helical_pitch_length_correction_included=False,
        fill_factor_role='packing_upper_bound_not_asserted_actual_occupancy',
        main_current_case='secondary_open_Iprimary_equals_50_over_N',
        equal_current_case='separate_hypothetical_loss_scenario_not_matching_open_secondary_field',
        thermal_mapping='active_z_segments_only_endturn_losses_separate', experimental_validation=False)
    for key,value in expected.items():
        if key not in model or model[key] != value:
            raise ValueError('unsupported winding assumption: '+key)


def winding_loss(length,depth,turns,area,rho,current):
    if any(not math.isfinite(v) or v<=0 for v in (length,depth,turns,area,rho)) or not math.isfinite(current) or current<0:
        raise ValueError('invalid loss inputs')
    if length<2*depth:raise ValueError('turn shorter than its two active z segments')
    resistance=rho*turns*length/area
    active=current**2*rho*turns*(2*depth)/area
    end=current**2*rho*turns*(length-2*depth)/area
    return dict(R_ohm=resistance,full_W=current**2*resistance,active_2d_W=active,endturn_unmapped_W=end)


def map_active_regions(geometry,depth,primary_active,secondary_active):
    if not math.isfinite(depth) or depth<=0:raise ValueError('invalid depth')
    rows=[]
    for winding,power in (('primary',primary_active),('secondary',secondary_active)):
        if not math.isfinite(power) or power<0:raise ValueError('invalid power')
        for side in ('left','right'):
            name=winding+'_'+side;x0,y0,x1,y1=geometry['winding_regions'][name]
            volume=(x1-x0)*(y1-y0)*depth
            if not math.isfinite(volume) or volume<=0:raise ValueError('invalid block volume')
            rows.append(dict(region=name,x_min_m=x0,y_min_m=y0,x_max_m=x1,y_max_m=y1,
                depth_m=depth,region_volume_m3=volume,allocated_power_W=power/2,q_W_m3=power/2/volume))
    if not math.isclose(sum(x['q_W_m3']*x['region_volume_m3'] for x in rows),primary_active+secondary_active,rel_tol=1e-12,abs_tol=1e-14):
        raise ValueError('mapping is not conservative')
    return rows


def process(sample,config,model,medium):
    d=TransformerDesign(core_w=float(sample['core_w']),window_h=float(sample['window_h']),turns=int(sample['turns']),wire_r=float(sample['wire_r']),h_conv=float(sample['h_conv']),mmf_rms=config['mmf_rms_Aturn'])
    d.validate()
    for attr,key in [('stack_depth','stack_depth_m'),('clearance','clearance_m'),('winding_gap','layer_gap_m'),('winding_width_fraction','allocated_width_fraction')]:
        if getattr(d,attr)!=model[key]:raise ValueError('frozen winding geometry mismatch: '+attr)
    geom=build_geometry(d);lengths={}
    for name in ('primary','secondary'):
        b=geom['winding_regions'][name+'_right'];delta=(b[0]+b[2])/2-d.core_w/2
        lengths[name]=2*((d.core_w+2*delta)+(d.stack_depth+2*delta))
    ip=config['mmf_rms_Aturn']/d.turns
    primary=winding_loss(lengths['primary'],d.stack_depth,d.turns,d.wire_area,model['rho_cu_ohm_m'],ip)
    secondary_open=winding_loss(lengths['secondary'],d.stack_depth,d.turns,d.wire_area,model['rho_cu_ohm_m'],0)
    secondary_equal=winding_loss(lengths['secondary'],d.stack_depth,d.turns,d.wire_area,model['rho_cu_ohm_m'],ip)
    occupancy=d.turns*d.wire_area/(d.side_radial_build*d.winding_height)
    if occupancy>d.fill_factor:raise ValueError('allocated layer copper occupancy exceeds packing bound')
    row=dict(sample_id=sample['sample_id'],magnetic_revision=config['model_revision'],copper_revision=REVISION,
        frequency_Hz=50,mmf_rms_Aturn=50,primary_current_rms_A=ip,secondary_current_rms_A=0,
        primary_mean_turn_length_m=lengths['primary'],secondary_mean_turn_length_m=lengths['secondary'],
        primary_resistance_ohm=primary['R_ohm'],secondary_resistance_ohm=secondary_open['R_ohm'],
        copper_area_fraction_of_allocated_layer=occupancy,
        P_cu_old_equal_current_estimate_W=float(medium['P_cu_W']),
        P_cu_open_full_winding_W=primary['full_W'],P_cu_open_active_2d_W=primary['active_2d_W'],
        P_cu_open_endturn_unmapped_W=primary['endturn_unmapped_W'],
        P_cu_equal_current_full_windings_W=primary['full_W']+secondary_equal['full_W'],
        P_cu_equal_current_active_2d_W=primary['active_2d_W']+secondary_equal['active_2d_W'],
        P_cu_equal_current_endturn_unmapped_W=primary['endturn_unmapped_W']+secondary_equal['endturn_unmapped_W'],
        B_max_medium_T=float(medium['B_max_T']),B_spatial_rms_medium_T=float(medium['B_rms_T']),
        P_core_W='nan',P_total_W='nan',T_max_C='',T_avg_C='',valid=0,
        status='self_defined_rectangular_model_not_experimentally_validated')
    regions=map_active_regions(geom,d.stack_depth,primary['active_2d_W'],0)
    interface=dict(interface_version='thermal-active-copper-v2',sample_id=sample['sample_id'],copper_revision=REVISION,
        scope='open_secondary_active_z_segments_only',magnetic_revision=config['model_revision'],
        geometry=geom,design=sample,excitation=dict(mmf_rms_Aturn=50,frequency_Hz=50,primary_current_rms_A=ip,secondary_current_rms_A=0),
        source=dict(full_winding_copper_W=primary['full_W'],mapped_active_copper_W=primary['active_2d_W'],
            endturn_copper_not_mapped_W=primary['endturn_unmapped_W'],core_heat_W=None,total_transformer_heat_W=None,
            volume_basis='homogenized_allocated_winding_blocks_not_bare_copper',regions=regions),
        thermal_conditions=dict(ambient_temperature_C=None,conductivities_W_mK=None,convection_surfaces=None,
            h_conv_scenario_W_m2K=d.h_conv,resistivity_reference_temperature_C=None,temperature_feedback_enabled=False),
        validity=dict(mapping_conservative=True,complete_copper_heat_mapped=False,core_loss_available=False,
            thermal_solved=False,experimentally_validated=False,usable_as_complete_transformer_heat_source=False),
        limitations=['End turns are outside the 2D active block domain and are not artificially redistributed into it.',
            'An end-region or explicitly justified equivalent thermal model is needed before complete device temperatures.',
            'Only constant-resistivity I-squared-R losses; no calibrated AC excess or core loss.',
            'Zero secondary copper heat follows the open-secondary current assumption; missing core heat remains null.'])
    return row,interface


def main():
    from run_member_a_mesh_designs import load_baseline
    config,samples,medium,_=load_baseline()
    model_path=ROOT/'data/winding_model_rect_v1.json';model=json.loads(model_path.read_text())
    validate_model(model)
    rows=[];out=ROOT/'data/thermal_active_copper_v2_50';out.mkdir(exist_ok=True)
    for sample in samples:
        row,interface=process(sample,config,model,medium[sample['sample_id']]);rows.append(row)
        (out/(sample['sample_id']+'.json')).write_text(json.dumps(interface,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
    with (ROOT/'data/copper_v2_50.csv').open('w',newline='',encoding='utf-8-sig') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    names=['data/winding_model_rect_v1.json','data/design_samples.csv','data/benchmark_conditions.json','data/designs_50_checked.csv','data/mesh_designs50_baseline/manifest.json','code/em_model.py','code/build_femm_model.py','code/postprocess_copper_v2.py']
    manifest=dict(copper_revision=REVISION,magnetic_revision=config['model_revision'],original_solver_changed=False,
        original_solved_results_changed=False,core_loss_calibrated=False,thermal_solved=False,experimentally_validated=False,
        input_sha256={n:hashlib.sha256((ROOT/n).read_bytes()).hexdigest() for n in names},
        output_sha256={p.relative_to(ROOT).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in [ROOT/'data/copper_v2_50.csv',*sorted(out.glob('*.json'))]})
    (ROOT/'data/copper_v2_sources.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    for x in rows:print(x['sample_id'],f"open full={x['P_cu_open_full_winding_W']:.8f}; mapped active={x['P_cu_open_active_2d_W']:.8f}; unmapped end={x['P_cu_open_endturn_unmapped_W']:.8f} W")


if __name__=='__main__':main()
