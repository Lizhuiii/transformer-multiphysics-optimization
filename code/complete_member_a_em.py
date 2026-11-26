"""Finish member A's declared 50 Hz electromagnetic loss accounting.

Reads original FEMM answers, verifies provenance, reconstructs unsmoothed P1 B,
and exports per-triangle MODEL_ESTIMATE heat. Does not solve a thermal problem,
modify original sources, or authorize experimental-validation claims.
"""
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path
import re

import numpy as np
from build_core_loss_extension_candidate import fit_models, extend

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'data/member_a_em_release_20261126'
CORE_FILES = ('model.ans', 'model.fem', 'design.json', 'export/mesh_elements.csv', 'export/mesh_nodes.csv')


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_csv(path, rows):
    with path.open('w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0])); writer.writeheader(); writer.writerows(rows)


def reconstruct_case(case):
    text = (case / 'model.fem').read_text(errors='strict')
    def value(key):
        return re.search(r'\[' + key + r'\]\s*=\s*([^\r\n]+)', text).group(1).strip()
    if value('LengthUnits') != 'meters' or float(value('Frequency')) != 50 or float(value('Depth')) != .12:
        raise ValueError('Unexpected original units, frequency or depth')
    sections = re.findall(r'<BeginBlock>(.*?)<EndBlock>', text, re.S)
    names = [re.search(r'<BlockName>\s*=\s*"([^"]+)"', s).group(1) for s in sections]
    steel = names.index('M-19 Steel') + 1
    block = sections[steel-1]
    fill = float(re.search(r'<LamFill>\s*=\s*([^\s]+)', block).group(1))
    thickness = float(re.search(r'<d_lam>\s*=\s*([^\s]+)', block).group(1))
    if fill != .98 or thickness != .635:
        raise ValueError('Original steel/fill differs from declared course model')
    lines = text.splitlines(); index = next(i for i,l in enumerate(lines) if l.startswith('[NumBlockLabels]'))
    count = int(lines[index].split('=')[1]); labels = np.array([list(map(float,l.split())) for l in lines[index+1:index+1+count]])
    answer = (case / 'model.ans').read_text(errors='strict').splitlines(); start = answer.index('[Solution]')
    n = int(answer[start+1]); end = start+2+n
    nodes = np.array([list(map(float,l.split()[:4])) for l in answer[start+2:end]])
    elements = np.array([list(map(int,l.split()[:4])) for l in answer[end+1:end+1+int(answer[end])]])
    if np.any(elements[:,:3] < 0) or np.any(elements[:,:3] >= len(nodes)) or np.any(elements[:,3] >= len(labels)):
        raise ValueError('Invalid original connectivity')
    core_mask = labels[elements[:,3],2].astype(int) == steel
    original_ids = np.flatnonzero(core_mask) + 1; connectivity = elements[core_mask,:3]
    if not np.all(labels[elements[core_mask,3],6] == 1):
        raise ValueError('Core group does not match steel material')
    if (case / 'export/mesh_elements.csv').exists():
        with (case / 'export/mesh_elements.csv').open() as f:
            exported = list(csv.DictReader(f))
        if len(exported) != len(elements):
            raise ValueError('Original answer/export mesh sizes differ')
        exported_conn = np.array([[int(e[k])-1 for k in ('n1','n2','n3')] for e in exported])
        if not np.array_equal(exported_conn,elements[:,:3]):
            raise ValueError('Original answer/export connectivity differs')
        if not np.array_equal(np.array([int(e['group']) == 1 for e in exported]),core_mask):
            raise ValueError('Original answer/export core group differs')
    xy = nodes[connectivity,:2]; a = nodes[connectivity,2] + 1j*nodes[connectivity,3]
    dx1,dy1 = (xy[:,1,:]-xy[:,0,:]).T; dx2,dy2 = (xy[:,2,:]-xy[:,0,:]).T
    determinant = dx1*dy2 - dy1*dx2
    if np.any(abs(determinant) < 1e-22):
        raise ValueError('Degenerate core triangle')
    dAdx = ((a[:,1]-a[:,0])*dy2-(a[:,2]-a[:,0])*dy1)/determinant
    dAdy = (dx1*(a[:,2]-a[:,0])-dx2*(a[:,1]-a[:,0]))/determinant
    bx,by = dAdy,-dAdx
    # Singular values of [Re(B), -Im(B)] are the peak ellipse semiaxes.
    trace = abs(bx)**2 + abs(by)**2
    det = (bx.real*by.imag - by.real*bx.imag)**2
    discriminant = np.sqrt(np.maximum(trace**2-4*det,0))
    major = np.sqrt(np.maximum((trace+discriminant)/2,0))
    minor = np.sqrt(np.maximum((trace-discriminant)/2,0))
    volume = abs(determinant)*.5*.12
    meta = json.loads((case/'design.json').read_text())
    design = meta['design']
    if design['mmf_rms'] != 50 or design['secondary_current_ratio'] != 0 or design['frequency'] != 50:
        raise ValueError('Excitation does not match the course case')
    with (case/'diagnostics.csv').open() as f:
        diag = {r['quantity']:r['value'] for r in csv.DictReader(f)}
    if not np.isclose(float(diag['core_volume_m3']),volume.sum(),rtol=1e-8):
        raise ValueError('Reconstructed core volume differs from original diagnostics')
    if not np.isclose(float(diag['B_max_T']),np.sqrt(trace).max(),rtol=3e-8):
        raise ValueError('Reconstructed phasor norm differs from original solver diagnostics')
    centroid = case/'export/core_centroids.csv'; error = None
    if centroid.exists():
        from analyze_designs_50 import parse_phasor
        with centroid.open() as f: rows = list(csv.DictReader(f))
        if not np.array_equal(original_ids,np.array([int(x['element_id']) for x in rows])):
            raise ValueError('Original core export row IDs differ')
        error = float(max(np.max(abs(bx-np.array([parse_phasor(x['Bx_T']) for x in rows]))),np.max(abs(by-np.array([parse_phasor(x['By_T']) for x in rows])))))
        if error > 2e-8:
            raise ValueError('Reconstructed B does not match original core export')
    compact, inverse = np.unique(connectivity, return_inverse=True)
    return dict(element_id=original_ids, nodes_m=nodes[compact,:2], triangles=inverse.reshape(-1,3),
                original_node_id=compact+1, centroid_m=xy.mean(axis=1), volume_m3=volume,
                Bx_peak_T=bx, By_peak_T=by, B_major_bulk_T=major, B_minor_bulk_T=minor), meta, error


def case_registry(raw):
    air = raw/'received_air_50/member_a_air_check_50/20261119_084341_832378'
    mesh = raw/'received_mesh_designs_50/member_a_mesh_designs_50/20261118_084204_397809'
    mesh50 = raw/'member_a_loss_raw_20261126/mesh_check_50'
    local = raw/'received_local_mesh_pilot/20261119_205939_789448'
    air_sources=json.loads((ROOT/'data/air50_sources.json').read_text())['case_sha256']
    mesh_sources={x['file']:x['sha256'] for x in json.loads((ROOT/'data/mesh_designs50_sources.json').read_text())['files']}
    local_sources=json.loads((ROOT/'data/local_mesh_s003_sources.json').read_text())['case_sha256']
    records=[]
    for i in range(1,6):
        sid=f'S{i:03}'
        for level in ('coarse','medium','fine'):
            case=(air/'margin_1'/sid if level=='medium' else mesh50/level/sid if i==1 else mesh/level/sid)
            if level=='medium':expected=air_sources[sid+'/margin_1']
            elif i==1:
                import zipfile
                archive=raw/'upload/mesh_check_50.zip'; expected_archive=next(s['sha256'] for s in json.loads((ROOT/'data/v2_result_sources.json').read_text())['sources'] if s['filename']=='mesh_check_50.zip')
                if sha(archive)!=expected_archive:raise ValueError('S001 mesh archive hash differs')
                with zipfile.ZipFile(archive) as z:
                    expected={n:hashlib.sha256(z.read('mesh_check_50/'+level+'/'+sid+'/'+n)).hexdigest() for n in CORE_FILES if 'mesh_check_50/'+level+'/'+sid+'/'+n in z.namelist()}
            else:expected={n:mesh_sources[sid+'/'+level+'/'+n] for n in CORE_FILES if sid+'/'+level+'/'+n in mesh_sources}
            records.append((sid+'/mesh_'+level,case,expected,level=='fine','mesh'))
        for factor in (2,4):records.append((sid+'/margin_'+str(factor),air/('margin_'+str(factor))/sid,air_sources[sid+'/margin_'+str(factor)],False,'air'))
    for key,expected in local_sources.items():
        sid,domain,level=key.split('/');records.append((key,local/domain/level/sid,expected,False,'local'))
    return records


def evaluate(elements, B, p, models, name='B2_B4', scale=1/.98, effective_density=7650*.98):
    steel = elements['B_major_bulk_T']*scale
    specific = extend(name,models,steel,B,p)
    q = effective_density*specific
    allocated = q*elements['volume_m3']
    return steel,specific,q,allocated


def build(raw, out):
    contract_path=OUT/'course_model_contract.json'; contract_bytes=contract_path.read_bytes()
    contract=json.loads(contract_bytes)
    source_path=ROOT/'data/literature_candidates/zhang2011_m19g24_50hz/digitized_candidate.csv'
    source=list(csv.DictReader(source_path.open()));B=np.array([float(x['B_peak_T']) for x in source]);p=np.array([float(x['P_total_W_kg']) for x in source])
    model_meta=json.loads((ROOT/'data/literature_candidates/50hz_extension_MODEL_ESTIMATE/metadata.json').read_text())
    models=model_meta['models']
    if sha(source_path)!=model_meta['source_table_sha256']:
        raise ValueError('Digitized source changed')
    if models['B2_B4']!=contract['loss_model']['raw_polynomial_coefficients']:
        raise ValueError('Selected model differs from frozen course contract')
    pixel_rows=[v for v in csv.DictReader((ROOT/'data/literature_candidates/zhang2011_m19g24_50hz/digitization_sensitivity.csv').open()) if .2 <= float(v['B_peak_T']) <= 1.5]
    pixel_B=np.array([float(v['B_peak_T']) for v in pixel_rows])
    pixel_curves={k:np.array([float(v[field]) for v in pixel_rows]) for k,field in [('pixel_low','scenario_min_W_kg'),('pixel_high','scenario_max_W_kg')]}
    out.mkdir(exist_ok=True,parents=True);(out/'fields').mkdir(exist_ok=True)
    totals=[];sensitivities=[];release=[];provenance=[]
    for key,case,expected,is_release,kind in case_registry(raw):
        for n,h in expected.items():
            if sha(case/n)!=h:raise ValueError('Original raw file hash changed: '+key+'/'+n)
        elements,meta,error=reconstruct_case(case);sid=meta['sample_id']
        steel,specific,q,power=evaluate(elements,B,p,models)
        low=steel<.2;high=steel>1.5;volume=elements['volume_m3'];ratio=np.divide(elements['B_minor_bulk_T'],elements['B_major_bulk_T'],out=np.zeros_like(steel),where=elements['B_major_bulk_T']>0)
        total=float(math.fsum(power));core_volume=float(math.fsum(volume))
        row=dict(case_id=key,sample_id=sid,kind=kind,release_case=is_release,core_elements=len(volume),core_volume_m3=core_volume,
            B_bulk_major_max_T=float(elements['B_major_bulk_T'].max()),B_steel_proxy_max_T=float(steel.max()),
            ellipse_ratio_max=float(ratio.max()),volume_fraction_ellipse_ratio_gt_0p01=float(volume[ratio>.01].sum()/core_volume),
            P_core_MODEL_ESTIMATE_W=total,P_core_low_extension_W=float(math.fsum(power[low])),
            P_core_source_interval_W=float(math.fsum(power[~(low|high)])),P_core_high_extension_W=float(math.fsum(power[high])),
            extension_loss_fraction=float(power[low|high].sum()/total),B_export_reconstruction_max_error_T=error,
            physical_validation_passed=False,thermal_solved=False)
        totals.append(row)
        if is_release:
            copper_path=ROOT/'data/thermal_active_copper_v2_50'/f'{sid}.json';copper=json.loads(copper_path.read_text())
            for name in ('core','left_window','right_window','winding_regions'):
                if meta['geometry'][name] != copper['geometry'][name]:raise ValueError('Selected magnetic and copper geometries differ')
            src=copper['source'];mapped=total+src['mapped_active_copper_W'];full=total+src['full_winding_copper_W']
            if not math.isclose(mapped+src['endturn_copper_not_mapped_W'],full,rel_tol=0,abs_tol=2e-12):raise ValueError('Loss bookkeeping failed')
            np.savez_compressed(out/'fields'/f'{sid}_core_MODEL_ESTIMATE.npz',**elements,
                B_steel_proxy_T=steel,specific_total_core_loss_W_kg=specific,q_core_W_m3=q,allocated_core_power_W=power)
            accounting=dict(sample_id=sid,source_case=key,P_core_MODEL_ESTIMATE_W=total,
                P_cu_full_W=src['full_winding_copper_W'],P_cu_active_W=src['mapped_active_copper_W'],P_cu_end_unmapped_W=src['endturn_copper_not_mapped_W'],
                P_total_MODEL_ESTIMATE_W=full,P_mapped_2D_MODEL_ESTIMATE_W=mapped,
                data_origin='DECLARED_COURSE_MODEL_ESTIMATE',complete_thermal_source_available=False,thermal_solved=False)
            release.append(accounting)
            interface=dict(interface_version='course-em-core-copper-v1',model_revision=contract['revision'],sample_id=sid,
                scope='core_plus_active_copper_with_explicit_unmapped_end_turns',geometry=copper['geometry'],
                units={'length':'m','power':'W','volume_heat_source':'W/m^3','volume':'m^3'},
                core_field_file='fields/'+f'{sid}_core_MODEL_ESTIMATE.npz',core_source_distribution='piecewise_constant_on_original_triangles',
                source_accounting=accounting,copper_regions=src['regions'],copper_original_sha256=sha(copper_path),
                core_loss_components={'total_core_W':total,'hysteresis_W':None,'eddy_W':None,'do_not_add_femm_eddy_again':True},
                temperature_reference_assumed_C=20,temperature_feedback_enabled=False,
                numerical_and_material_scope='50 Hz, 50 RMS Aturn, open secondary; density/stacking/alternating proxy and endpoint extrapolation are declared assumptions',
                eligibility={'electromagnetic_loss_bookkeeping_complete_for_declared_model':True,'course_model_loss_data_only':True,
                    'physical_validation_passed':False,'hotspot_convergence_passed':False,'complete_thermal_source_available':False,'complete_training_label_available':False},
                end_turn_action='Power kept outside 2D active domain; thermal geometry/path belongs to B; do not redistribute without an explicit thermal model')
            (out/f'{sid}_MODEL_ESTIMATE.json').write_text(json.dumps(interface,ensure_ascii=False,indent=2)+'\n')
            for name in ('power_law','B2_B4','B2_B6'):
                _,_,_,values=evaluate(elements,B,p,models,name)
                sensitivities.append(dict(sample_id=sid,scenario=name,P_core_W=float(math.fsum(values)),scenario_is_uncertainty_bound=False))
            for name,curve in pixel_curves.items():
                fitted=fit_models(pixel_B[pixel_B>=.4],curve[pixel_B>=.4])
                _,_,_,values=evaluate(elements,pixel_B,curve,fitted)
                sensitivities.append(dict(sample_id=sid,scenario=name,P_core_W=float(math.fsum(values)),scenario_is_uncertainty_bound=False))
            _,_,_,values=evaluate(elements,B,p,models,scale=1)
            sensitivities.append(dict(sample_id=sid,scenario='bulk_B_no_fill_correction_diagnostic',P_core_W=float(math.fsum(values)),scenario_is_uncertainty_bound=False))
        provenance.append(dict(case_id=key,source_relative_path=case.relative_to(raw).as_posix(),verified_original_sha256=expected,
                               original_answer_B_gradient_checked=True,centroid_B_reconstruction_max_error_T=error))
        print(json.dumps(dict(case=key,P_core_W=total,elements=len(volume),release=is_release)),flush=True)
    by={x['case_id']:x for x in totals};checks=[]
    def compare(sid,label,a,b):
        old,new=by[a]['P_core_MODEL_ESTIMATE_W'],by[b]['P_core_MODEL_ESTIMATE_W'];difference=100*abs(old-new)/new
        checks.append(dict(sample_id=sid,comparison=label,case_a=a,case_b=b,P_a_W=old,P_b_W=new,relative_difference_percent=difference,
                           loss_integral_1percent_screen_passed=difference<=1,physical_boundary_or_hotspot_validation_passed=False))
    for i in range(1,6):
        sid=f'S{i:03}';compare(sid,'medium_vs_fine_same_original_domain',sid+'/mesh_medium',sid+'/mesh_fine');compare(sid,'margin2_vs_margin4_global_medium',sid+'/margin_2',sid+'/margin_4')
    compare('S003','local_0p50_vs_0p25_margin2','S003/margin_2/local_1','S003/margin_2/local_2')
    compare('S003','local_0p50_vs_0p25_margin4','S003/margin_4/local_1','S003/margin_4/local_2')
    compare('S003','margin2_vs_margin4_local_0p25','S003/margin_2/local_2','S003/margin_4/local_2')
    write_csv(out/'case_loss_integrals_MODEL_ESTIMATE.csv',totals);write_csv(out/'five_design_loss_accounting_MODEL_ESTIMATE.csv',release)
    write_csv(out/'numerical_loss_screens.csv',checks);write_csv(out/'loss_assumption_sensitivity.csv',sensitivities)
    report=dict(status='MEMBER_A_COURSE_EM_LOSS_RELEASE_WITH_DECLARED_ASSUMPTIONS',raw_cases_verified=len(totals),release_designs=len(release),
                numerical_loss_screens=checks,all_loss_integral_screens_passed=all(c['loss_integral_1percent_screen_passed'] for c in checks),
                old_peak_RMS_joint_air_criterion_passed=False,hotspot_validation_passed=False,experimental_material_validation_passed=False,
                thermal_solves_performed=0,coupling_or_optimization_performed=False,complete_thermal_labels_generated=0,
                source_table_sha256=sha(source_path),course_contract_sha256=hashlib.sha256(contract_bytes).hexdigest(),
                source_curve_kind='Digitized published 50 Hz total curve, not newly measured numerical data',
                density_and_B_conversion_are_course_assumptions=True,source_pixel_scenarios_are_not_confidence_bounds=True,
                endpoint_model_spread_is_not_error_bound=True,source_files_modified=False,
                provenance=provenance,exporter_sha256=sha(Path(__file__)))
    (out/'numerical_and_source_review.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--raw-root',required=True,type=Path);parser.add_argument('--outdir',type=Path,default=OUT)
    args=parser.parse_args();result=build(args.raw_root,args.outdir)
    print(json.dumps({k:result[k] for k in ('raw_cases_verified','release_designs','all_loss_integral_screens_passed','thermal_solves_performed')}))


if __name__=='__main__':main()
