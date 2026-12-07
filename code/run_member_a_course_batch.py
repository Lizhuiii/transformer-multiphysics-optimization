"""A-owned LHS electromagnetic batch: prepare, Windows FEMM run, loss export.

No thermal solve or training. Missing fields never become labels. Each design
gets medium/fine cases and a conservative, original-triangle core source only
after a recorded solve and the frozen 1% integral screen pass.
"""
from __future__ import annotations

import argparse
import contextlib
import csv
from dataclasses import asdict
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import traceback

import numpy as np
from build_femm_model import MODEL_REVISION, MESH_PRESETS, build_geometry, build_lua, run_lua_script
from complete_member_a_em import reconstruct_case, evaluate
from em_model import TransformerDesign
from postprocess_copper_v2 import validate_model, winding_loss, map_active_regions
from run_member_a_designs import check_solved

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SAMPLES = ROOT/'data/course_model_oneway_v1/pilot_designs.csv'
VERSION = 'COURSE_EMTHERMAL_2D_ONEWAY_V1'
BATCH_REVISION = 'member-a-lhs-em-batch-v1'
INPUTS = ('data/course_model_oneway_v1/contract.json',
          'data/member_a_em_release_20261126/course_model_contract.json',
          'data/winding_model_rect_v1.json',
          'data/literature_candidates/zhang2011_m19g24_50hz/digitized_candidate.csv',
          'data/literature_candidates/50hz_extension_MODEL_ESTIMATE/metadata.json')
CODE = ('code/run_member_a_course_batch.py', 'code/build_femm_model.py',
        'code/em_model.py', 'code/complete_member_a_em.py',
        'code/build_core_loss_extension_candidate.py', 'code/postprocess_copper_v2.py',
        'code/run_member_a_designs.py', 'code/run_batch.py', 'code/analyze_designs_50.py')
REQUIRED = ('model.fem', 'model.ans', 'diagnostics.csv', 'fem_results.csv',
            'export/fields.csv', 'export/mesh_nodes.csv', 'export/mesh_elements.csv')


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def dump(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False)+'\n', encoding='utf-8', newline='\n')


def rows(path):
    with Path(path).open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def write_rows(path, data):
    if not data:
        return
    with Path(path).open('w', encoding='utf-8', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(data[0]), lineterminator='\n')
        w.writeheader(); w.writerows(data)


def git_head():
    result = subprocess.run(['git', '-C', str(ROOT), 'rev-parse', 'HEAD'],
                            capture_output=True, text=True, check=False)
    return result.stdout.strip() if result.returncode == 0 else None


def environment():
    available = False
    if platform.system() == 'Windows':
        available = importlib.util.find_spec('win32com') is not None
    return dict(platform=platform.system(), python=sys.version.split()[0],
                windows_com_module_available=available,
                solver_connection_tested=False,
                run_prerequisites_available=platform.system() == 'Windows' and available,
                limitation='A successful COM dispatch and fresh output checks are still required; dependency detection is not a solved case')


def model_context():
    c = load(ROOT/INPUTS[0]); em = load(ROOT/INPUTS[1]); winding = load(ROOT/INPUTS[2])
    if c['contract_version'] != VERSION or c['scope']['temperature_feedback_enabled']:
        raise ValueError('Unsupported course contract')
    if em['revision'] != c['upstream']['em_revision'] or em['temperature_feedback']:
        raise ValueError('Unsupported electromagnetic loss contract')
    if (em['frequency_Hz'], em['mmf_rms_Aturn'], em['stack_depth_m'], em['secondary_current_ratio']) != (50, 50, .12, 0):
        raise ValueError('Changed frozen excitation/depth')
    validate_model(winding)
    table = rows(ROOT/INPUTS[3]); meta = load(ROOT/INPUTS[4])
    if sha(ROOT/INPUTS[3]) != meta['source_table_sha256']:
        raise ValueError('Published digitized curve byte hash differs')
    B = np.array([float(r['B_peak_T']) for r in table]); p = np.array([float(r['P_total_W_kg']) for r in table])
    if not np.all(np.isfinite(B)) or not np.all(np.isfinite(p)) or not np.all(np.diff(B) > 0) or np.any(p < 0):
        raise ValueError('Invalid loss curve')
    if [float(B[0]), float(B[-1])] != em['loss_model']['source_interpolation_range_T']:
        raise ValueError('Changed curve interval')
    if meta['models']['B2_B4'] != em['loss_model']['raw_polynomial_coefficients']:
        raise ValueError('Changed endpoint polynomial')
    return c, em, winding, B, p, meta['models']


def design_from_row(row, contract):
    if not re.fullmatch(r'LHS\d{3}', row['sample_id']):
        raise ValueError('Expected an LHSnnn candidate ID')
    features = contract['inputs']['features']; bounds = contract['inputs']['design_space']
    values = {k:float(row[k]) for k in features}
    for k,v in values.items():
        if not math.isfinite(v) or not bounds[k]['lower'] <= v <= bounds[k]['upper']:
            raise ValueError('Out-of-range input: '+k)
    if not values['turns'].is_integer():
        raise ValueError('Noninteger turns')
    values['turns'] = int(values['turns'])
    d = TransformerDesign(**values, mmf_rms=50, frequency=50, secondary_current_ratio=0)
    d.validate()
    if not math.isclose(float(row['core_h']), d.core_h, rel_tol=0, abs_tol=1e-12):
        raise ValueError('Derived core_h differs')
    return d


def copper_source(sid, d, winding):
    """Same approved rectangular centreline calculation as copper v2."""
    g = json.loads(json.dumps(build_geometry(d)))
    for attr,key in [('stack_depth','stack_depth_m'), ('clearance','clearance_m'),
                     ('winding_gap','layer_gap_m'), ('winding_width_fraction','allocated_width_fraction')]:
        if getattr(d, attr) != winding[key]:
            raise ValueError('Changed winding geometry: '+attr)
    r = g['winding_regions']['primary_right']
    offset = (r[0]+r[2])/2-d.core_w/2
    length = 2*((d.core_w+2*offset)+(d.stack_depth+2*offset))
    loss = winding_loss(length, d.stack_depth, d.turns, d.wire_area, winding['rho_cu_ohm_m'], d.current_rms)
    mapped = map_active_regions(g, d.stack_depth, loss['active_2d_W'], 0)
    return dict(interface_version='thermal-active-copper-v2', sample_id=sid,
                contract_version=VERSION, copper_revision=winding['revision'], geometry=g,
                design=d.design_row(sid), excitation=dict(frequency_Hz=50, mmf_rms_Aturn=50,
                primary_current_rms_A=d.current_rms, secondary_current_rms_A=0),
                source=dict(full_winding_copper_W=loss['full_W'], mapped_active_copper_W=loss['active_2d_W'],
                endturn_copper_not_mapped_W=loss['endturn_unmapped_W'], core_heat_W=None,
                total_transformer_heat_W=None, regions=mapped,
                volume_basis='homogenized_allocated_winding_blocks_not_bare_copper'),
                primary_mean_turn_length_m=length, primary_resistance_ohm=loss['R_ohm'],
                validity=dict(analytic_copper_model_complete=True, em_solved=False, thermal_solved=False,
                physical_validation_passed=False, course_label_eligible=False, complete_training_label_available=False),
                limitations=['Analytic copper estimate only; core loss is absent until FEMM fields are checked.',
                             'End-turn copper stays outside the nominal 2D heat load.'])


def prepare(run_dir, sample_path=DEFAULT_SAMPLES):
    c, em, winding, *_ = model_context()
    samples = rows(sample_path)
    if not samples or len({r['sample_id'] for r in samples}) != len(samples):
        raise ValueError('Empty or duplicate sample IDs')
    designs = [design_from_row(r,c) for r in samples]
    if run_dir.exists() and any(run_dir.iterdir()):
        raise ValueError('Run directory is not empty; preserve previous results and choose a fresh directory')
    run_dir.mkdir(parents=True, exist_ok=True)
    write_rows(run_dir/'selected_inputs.csv', samples)
    context_hashes = {name:sha(ROOT/name) for name in INPUTS}
    code_hashes = {name:sha(ROOT/name) for name in CODE}
    jobs=[]; copper_rows=[]; artifacts={}
    for sample,d in zip(samples,designs):
        sid = sample['sample_id']; copper = copper_source(sid,d,winding)
        copper_path = run_dir/'copper'/f'{sid}.json'; dump(copper_path,copper)
        s=copper['source']
        copper_rows.append(dict(sample_id=sid,contract_version=VERSION,
            P_cu_full_W=s['full_winding_copper_W'],P_cu_active_W=s['mapped_active_copper_W'],
            P_cu_end_W=s['endturn_copper_not_mapped_W'],P_core_model_W='',P_total_model_W='',
            delta_T_cross_section_K='',em_solved=False,thermal_solved=False,course_label_eligible=False))
        artifacts[copper_path.relative_to(run_dir).as_posix()] = sha(copper_path)
        for mesh in ('medium','fine'):
            case = run_dir/mesh/sid; (case/'export').mkdir(parents=True)
            lua = build_lua(d,build_geometry(d),Path('model.fem'),Path('fem_results.csv'),sid,
                            diagnostics_path=Path('diagnostics.csv'),mesh_level=mesh,export_data_dir=case/'export')
            # Portable artefacts: every solver file resolves relative to this case.
            lua = lua.replace(case.as_posix()+'/', '')
            (case/'model.lua').write_text(lua,encoding='utf-8',newline='\n')
            metadata=dict(sample_id=sid, design=asdict(d), geometry=copper['geometry'],
                model_revision=MODEL_REVISION,mesh_level=mesh,mesh_sizes_m=MESH_PRESETS[mesh],
                contract_version=VERSION,batch_revision=BATCH_REVISION,core_loss=None)
            dump(case/'design.json',metadata)
            key=case.relative_to(run_dir).as_posix()
            for name in ('model.lua','design.json'):
                artifacts[key+'/'+name]=sha(case/name)
            jobs.append(dict(sample_id=sid,mesh=mesh,case=key,status='PREPARED_NOT_SOLVED'))
    write_rows(run_dir/'copper_analytic.csv',copper_rows)
    artifacts['copper_analytic.csv']=sha(run_dir/'copper_analytic.csv')
    artifacts['selected_inputs.csv']=sha(run_dir/'selected_inputs.csv')
    plan=dict(batch_revision=BATCH_REVISION, contract_version=VERSION,
        numerical_protocol=c['numerical_protocol'],source_snapshot_commit=git_head(),
        source_sample_path=sample_path.resolve().as_posix(),source_sample_sha256=sha(sample_path),
        selected_inputs_sha256=sha(run_dir/'selected_inputs.csv'),
        input_sha256=context_hashes,code_sha256=code_hashes,prepared_artifact_sha256=artifacts,
        jobs=jobs,status='PREPARED_NOT_SOLVED',environment=environment(),
        preparation_command=[sys.executable,*sys.argv],new_EM_solves_performed=0,new_thermal_solves_performed=0,
        EM_sources_exported=0,course_training_labels_generated=0,
        note='A-owned preparation and analytic copper calculation; no thermal result or training label')
    dump(run_dir/'batch_manifest.json',plan)
    return plan


def verify_prepared(run_dir,plan):
    if plan['batch_revision'] != BATCH_REVISION or plan['contract_version'] != VERSION:
        raise ValueError('Wrong batch version')
    for name,digest in {**plan['input_sha256'],**plan['code_sha256']}.items():
        if sha(ROOT/name) != digest:
            raise ValueError('Frozen input/source changed: '+name)
    for name,digest in plan['prepared_artifact_sha256'].items():
        if sha(run_dir/name) != digest:
            raise ValueError('Prepared artefact changed: '+name)


def material_block(case):
    text=(case/'model.fem').read_text()
    blocks=re.findall(r'<BeginBlock>(.*?)<EndBlock>',text,re.S)
    selected=[b for b in blocks if re.search(r'<BlockName>\s*=\s*"M-19 Steel"',b)]
    if len(selected)!=1:
        raise ValueError('Missing or ambiguous M-19 material')
    return selected[0].strip()


def validate_core_domain(elements, geometry):
    """Check the reconstructed steel covers the declared core, not its windows."""
    g=geometry; core=g['core']; volume=elements['volume_m3']
    expected=((core[2]-core[0])*(core[3]-core[1])-
        sum((g[k][2]-g[k][0])*(g[k][3]-g[k][1]) for k in ('left_window','right_window')))*.12
    if not math.isclose(float(math.fsum(volume)),expected,rel_tol=1e-8,abs_tol=1e-12):
        raise ValueError('Reconstructed steel volume differs from declared geometry')
    xy=elements['nodes_m'];centroids=elements['centroid_m'];tol=1e-10
    if np.any(xy[:,0]<core[0]-tol) or np.any(xy[:,0]>core[2]+tol) or np.any(xy[:,1]<core[1]-tol) or np.any(xy[:,1]>core[3]+tol):
        raise ValueError('Steel nodes lie outside core rectangle')
    for key in ('left_window','right_window'):
        x0,y0,x1,y1=g[key]
        if np.any((centroids[:,0]>x0+tol)&(centroids[:,0]<x1-tol)&(centroids[:,1]>y0+tol)&(centroids[:,1]<y1-tol)):
            raise ValueError('Steel triangle centroid lies inside a window')


def collect_case(run_dir,job,plan,sample,context):
    case=run_dir/job['case'];record=load(case/'run_record.json')
    if record['status']!='SOLVED_OUTPUTS_RECORDED' or record['case']!=job['case']:
        raise ValueError('No successful recorded solver run')
    if record['code_sha256']!=plan['code_sha256'] or record['input_sha256']!=plan['input_sha256']:
        raise ValueError('Runtime source/input differs from prepared batch')
    if record['prepared_lua_sha256']!=sha(case/'model.lua') or record['design_sha256']!=sha(case/'design.json'):
        raise ValueError('Runtime case input differs')
    for name in REQUIRED:
        if sha(case/name)!=record['output_sha256'][name]:
            raise ValueError('Solver output changed: '+name)
    check_solved(case,sample,dict(mesh=job['mesh'],mmf_rms_Aturn=50,frequency_Hz=50))
    diag={r['quantity']:r['value'] for r in rows(case/'diagnostics.csv')}
    for key in ('secondary_left_current_abs','secondary_right_current_abs'):
        if not math.isclose(float(diag[key]),0,rel_tol=0,abs_tol=1e-12):
            raise ValueError('Secondary is not open')
    elements,metadata,error=reconstruct_case(case)
    if metadata['geometry']!=load(run_dir/'copper'/f"{sample['sample_id']}.json")['geometry']:
        raise ValueError('Magnetic and copper geometries differ')
    if not all(np.all(np.isfinite(v)) for v in elements.values()):
        raise ValueError('Nonfinite original core field')
    if np.any(elements['volume_m3']<=0):
        raise ValueError('Nonpositive core volume')
    validate_core_domain(elements,metadata['geometry'])
    _,em,_,B,p,models=context
    steel,specific,q,power=evaluate(elements,B,p,models,scale=em['bulk_to_steel_B_scale'],effective_density=em['bulk_effective_mass_density_kg_m3'])
    core=float(math.fsum(power))
    return dict(elements=elements,steel=steel,specific=specific,q=q,power=power,
        P_core_model_W=core,material=material_block(case),B_export_error_T=error,
        run_record_sha256=sha(case/'run_record.json'))


def export_source(run_dir,sid,fine,screen,plan):
    c,em,*_=model_context(); out=run_dir/'em_sources';(out/'fields').mkdir(parents=True,exist_ok=True)
    copper_path=run_dir/'copper'/f'{sid}.json';copper=load(copper_path);s=copper['source'];core=fine['P_core_model_W']
    accounting=dict(sample_id=sid,P_core_MODEL_ESTIMATE_W=core,
        P_cu_full_W=s['full_winding_copper_W'],P_cu_active_W=s['mapped_active_copper_W'],
        P_cu_end_unmapped_W=s['endturn_copper_not_mapped_W'],
        P_total_MODEL_ESTIMATE_W=core+s['full_winding_copper_W'],
        P_mapped_2D_MODEL_ESTIMATE_W=core+s['mapped_active_copper_W'],
        data_origin='DECLARED_COURSE_MODEL_ESTIMATE',thermal_solved=False)
    path=out/'fields'/f'{sid}_core_MODEL_ESTIMATE.npz'
    np.savez_compressed(path,**fine['elements'],B_steel_proxy_T=fine['steel'],
        specific_total_core_loss_W_kg=fine['specific'],q_core_W_m3=fine['q'],allocated_core_power_W=fine['power'])
    interface=dict(interface_version='course-em-core-copper-v1',model_revision=em['revision'],
        contract_version=VERSION,numerical_protocol=c['numerical_protocol'],sample_id=sid,
        geometry=copper['geometry'],design=copper['design'],excitation=copper['excitation'],
        units=dict(length='m',power='W',volume_heat_source='W/m^3',volume='m^3'),
        core_field_file='fields/'+path.name,core_field_sha256=sha(path),
        core_source_distribution='piecewise_constant_on_original_triangles',source_accounting=accounting,
        copper_regions=s['regions'],copper_original_sha256=sha(copper_path),
        temperature_reference_assumed_C=20,temperature_feedback_enabled=False,
        end_turn_action=c['end_turns']['nominal_thermal_scheme'],
        core_loss_components=dict(total_core_W=core,hysteresis_W=None,eddy_W=None,do_not_add_femm_eddy_again=True),
        numerical_review=screen,source_snapshot_commit=plan['source_snapshot_commit'],
        eligibility=dict(electromagnetic_loss_bookkeeping_complete_for_declared_model=True,
            course_model_loss_data_only=True,physical_validation_passed=False,hotspot_convergence_passed=False,
            complete_thermal_source_available=False,complete_training_label_available=False))
    dump(out/f'{sid}_MODEL_ESTIMATE.json',interface)
    return accounting


def collect(run_dir):
    plan=load(run_dir/'batch_manifest.json');verify_prepared(run_dir,plan);context=model_context()
    sample_map={r['sample_id']:r for r in rows(run_dir/'selected_inputs.csv')}
    # Retire only this batch's generated exports before rebuilding admission.
    # This prevents a failed recheck leaving a formerly accepted heat source.
    for sid in sample_map:
        for previous in (run_dir/'em_sources'/f'{sid}_MODEL_ESTIMATE.json',
                         run_dir/'em_sources/fields'/f'{sid}_core_MODEL_ESTIMATE.npz'):
            if previous.exists():
                previous.unlink()
    if (run_dir/'em_loss_accounting.csv').exists():
        (run_dir/'em_loss_accounting.csv').unlink()
    solved={};failures=[]
    for job in plan['jobs']:
        try:
            solved[(job['sample_id'],job['mesh'])]=collect_case(run_dir,job,plan,sample_map[job['sample_id']],context)
        except (OSError,ValueError,KeyError,IndexError,StopIteration) as exc:
            failures.append(dict(case=job['case'],stage='collect',reason=str(exc)))
    screens=[];exported=[]
    for sid in sample_map:
        if (sid,'medium') not in solved or (sid,'fine') not in solved:
            continue
        medium=solved[(sid,'medium')];fine=solved[(sid,'fine')]
        delta=100*abs(medium['P_core_model_W']-fine['P_core_model_W'])/fine['P_core_model_W'] if fine['P_core_model_W']>0 else (0 if medium['P_core_model_W']==0 else math.inf)
        passed=delta<=1 and medium['material']==fine['material']
        screen=dict(sample_id=sid,P_core_medium_W=medium['P_core_model_W'],P_core_fine_W=fine['P_core_model_W'],
            relative_difference_percent=delta if math.isfinite(delta) else None,
            integrated_loss_1percent_screen_passed=passed,material_consistent=medium['material']==fine['material'],
            material_block_sha256=hashlib.sha256(fine['material'].encode()).hexdigest(),
            medium_run_record_sha256=medium['run_record_sha256'],fine_run_record_sha256=fine['run_record_sha256'],
            physical_validation_passed=False,hotspot_convergence_passed=False)
        screens.append(screen)
        if passed:
            exported.append(export_source(run_dir,sid,fine,screen,plan))
        else:
            failures.append(dict(case=sid,stage='mesh_screen',reason='Integral difference exceeds 1% or material differs'))
    write_rows(run_dir/'em_loss_accounting.csv',exported)
    dump(run_dir/'em_numerical_review.json',dict(cases=screens,failures=failures))
    outputs={p.relative_to(run_dir).as_posix():sha(p) for p in (run_dir/'em_sources').rglob('*') if p.is_file()} if (run_dir/'em_sources').exists() else {}
    report=dict(status='EM_SOURCE_EXPORT_COMPLETE' if len(exported)==len(sample_map) else 'INCOMPLETE_OR_REJECTED',
        contract_version=VERSION,checked_solved_mesh_cases=len(solved),EM_sources_exported=len(exported),
        expected_designs=len(sample_map),course_training_labels_generated=0,new_thermal_solves_performed=0,
        physical_validation_passed=False,output_sha256=outputs,failures=failures)
    dump(run_dir/'collection_report.json',report)
    plan.update(status=report['status'],EM_sources_exported=len(exported))
    dump(run_dir/'batch_manifest.json',plan)
    return report


def run(run_dir,plan):
    verify_prepared(run_dir,plan)
    if not environment()['run_prerequisites_available']:
        plan.update(status='BLOCKED_SOLVER_ENVIRONMENT',failure='Windows + pywin32 + FEMM COM are required; no field solved')
        dump(run_dir/'batch_manifest.json',plan)
        return 2
    for job in plan['jobs']:
        case=run_dir/job['case'];record=dict(case=job['case'],status='STARTED',
            started_utc=datetime.now(timezone.utc).isoformat(),code_sha256=plan['code_sha256'],
            input_sha256=plan['input_sha256'],source_snapshot_commit=plan['source_snapshot_commit'],
            command_argv=[sys.executable,*sys.argv],solver_call='femm.ActiveFEMM -> dofile(model.lua)',
            working_directory=case.as_posix(),prepared_lua_sha256=sha(case/'model.lua'),design_sha256=sha(case/'design.json'))
        dump(case/'run_record.json',record)
        try:
            if any((case/name).exists() for name in REQUIRED):
                raise ValueError('Stale solver outputs are present; use a fresh run directory')
            with (case/'solver.log').open('w',encoding='utf-8') as log, contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
                previous=Path.cwd()
                try:
                    os.chdir(case)
                    run_lua_script(case/'model.lua',tuple(case/name for name in REQUIRED))
                finally:
                    os.chdir(previous)
            record.update(status='SOLVED_OUTPUTS_RECORDED',output_sha256={n:sha(case/n) for n in REQUIRED})
            job['status']='SOLVED_OUTPUTS_RECORDED';plan['new_EM_solves_performed']+=1
        except Exception as exc:
            record.update(status='FAILED',reason=str(exc),traceback=traceback.format_exc())
            job['status']='FAILED'
        record['finished_utc']=datetime.now(timezone.utc).isoformat();dump(case/'run_record.json',record)
        dump(run_dir/'batch_manifest.json',plan)
    report=collect(run_dir);plan['EM_sources_exported']=report['EM_sources_exported'];plan['status']=report['status']
    dump(run_dir/'batch_manifest.json',plan)
    return 0 if report['status']=='EM_SOURCE_EXPORT_COMPLETE' else 1


def main():
    p=argparse.ArgumentParser(description=__doc__)
    modes=p.add_mutually_exclusive_group(required=True)
    modes.add_argument('--prepare-only',action='store_true');modes.add_argument('--run',action='store_true');modes.add_argument('--collect-only',action='store_true')
    p.add_argument('--samples-file',type=Path,default=DEFAULT_SAMPLES)
    p.add_argument('--run-dir',type=Path)
    a=p.parse_args()
    if a.collect_only and a.run_dir is None:
        p.error('--collect-only requires --run-dir')
    directory=(a.run_dir or ROOT/'results/member_a_course_em'/datetime.now().strftime('%Y%m%d_%H%M%S_%f')).resolve()
    try:
        if a.collect_only:
            result=collect(directory);print(json.dumps(result,ensure_ascii=False));return 0 if result['status']=='EM_SOURCE_EXPORT_COMPLETE' else 1
        plan=prepare(directory,a.samples_file)
        if a.prepare_only:
            print(json.dumps(dict(run_dir=str(directory),status=plan['status'],designs=len(plan['jobs'])//2,mesh_jobs=len(plan['jobs']),new_EM_solves_performed=0),ensure_ascii=False));return 0
        code=run(directory,plan);print(json.dumps(dict(run_dir=str(directory),status=load(directory/'batch_manifest.json')['status']),ensure_ascii=False));return code
    except (OSError,ValueError,KeyError) as exc:
        print(str(exc),file=sys.stderr);return 1


if __name__=='__main__':
    raise SystemExit(main())
