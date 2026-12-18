"""Member A: frozen V1 fine-mesh EM back-substitution for C's 15 representatives.

Uses the existing verified-resume solver/export path. No thermal solve or training.
"""
from __future__ import annotations
import argparse
import csv
import hashlib
from dataclasses import asdict
import re
import json
import math
from pathlib import Path
import sys
import zipfile
import run_member_a_remaining as bulk

b = bulk.b
ROOT = b.ROOT
REVISION = 'member-a-pareto15-v1'
C_COMMIT = '52ee0e764dca78579903120da8aeeb2eb3f9f04d'
SOURCE = ROOT / 'data/member_c_v1_delivery_20261218/pareto_backsub_designs.csv'
DEFAULT_RUN = ROOT / 'results/member_a_pareto15_v1'
IDS = tuple(f'P_REP{i:02d}' for i in range(1, 16))
ID_PATTERN = r'P_REP(?:0[1-9]|1[0-5])'
SOURCE_SHA256 = {'data/member_c_v1_delivery_20261218/pareto_backsub_designs.csv': 'd065b0f427cdd56287a14c459043cafb0bdb4266e5d539adda0a051f47990df9', 'data/member_c_v1_delivery_20261218/pareto_representative_predictions.csv': '10b153db91ef0e8e9057049971de073389eba052e8cfa6fbd2c2dcae1470a85e', 'data/member_c_v1_delivery_20261218/metadata.json': '3f81f7e86c6a9461c79171e2272389f9b3ad785da1ccc9512bc3e2c8da95c1c3'}


def validated_design(row, contract):
    if re.fullmatch(ID_PATTERN, row['sample_id']) is None:
        raise ValueError('Expected a P_REP01..P_REP15 identifier')
    # The legacy validator uses the ID only for its LHS namespace check.
    # Reuse its unchanged physics checks; every saved artifact retains P_REPxx.
    return b.design_from_row(dict(row, sample_id='LHS001'), contract)


def verify_delivery_text(path, expected):
    """Allow Git's LF/CRLF checkout conversion only; retain raw runtime hashes."""
    raw = Path(path).read_bytes()
    normalized = raw.replace(b'\r\n', b'\n')
    actual = hashlib.sha256(normalized).hexdigest()
    if actual != expected:
        raise ValueError('C delivery content changed (LF/CRLF already ignored); review before starting/resuming: '
            +str(path)+'; normalized_sha256='+actual)
    return dict(raw_sha256=hashlib.sha256(raw).hexdigest(), lf_sha256=actual,
        crlf_normalization_applied=raw != normalized)


def check_source():
    for name, expected in SOURCE_SHA256.items():
        verify_delivery_text(ROOT/name, expected)
    samples = b.rows(SOURCE)
    if len(samples) != 15 or {r['sample_id'] for r in samples} != set(IDS):
        raise ValueError('Expected exactly P_REP01 through P_REP15')
    contract = b.model_context()[0]
    for row in samples:
        validated_design(row, contract)
        if float(row['h_conv']) != 10:
            raise ValueError('Pareto back-substitution requires h_conv=10')
    meta = b.load(ROOT/'data/member_c_v1_delivery_20261218/metadata.json')
    if meta['course_model_version'] != b.VERSION or meta['em_revision'] != 'COURSE_EM_LOSS50_ASSUMED_V1':
        raise ValueError('C model version differs from frozen V1')
    if meta['grid_rounding_mode'] != 'frozen_no_epsilon':
        raise ValueError('Unexpected thermal handoff protocol')
    return samples


def prepare(run_dir):
    contract, _, winding, *_ = b.model_context()
    samples = check_source()
    designs = [validated_design(row, contract) for row in samples]
    if run_dir.exists() and any(run_dir.iterdir()):
        raise ValueError('Run directory is not empty; preserve it and choose a fresh directory')
    run_dir.mkdir(parents=True, exist_ok=True)
    b.write_rows(run_dir/'selected_inputs.csv',samples)
    jobs, artifacts, copper_rows = [], {}, []
    for sample, design in zip(samples, designs):
        sid = sample['sample_id']
        copper = b.copper_source(sid, design, winding)
        copper_path = run_dir/'copper'/f'{sid}.json'
        b.dump(copper_path,copper)
        source = copper['source']
        copper_rows.append(dict(sample_id=sid,P_cu_full_W=source['full_winding_copper_W'],
            P_cu_active_W=source['mapped_active_copper_W'],P_cu_end_W=source['endturn_copper_not_mapped_W'],
            P_core_model_W='',P_total_model_W='',delta_T_cross_section_K='',em_solved=False,thermal_solved=False))
        artifacts[copper_path.relative_to(run_dir).as_posix()] = b.sha(copper_path)
        case = run_dir/'fine'/sid
        (case/'export').mkdir(parents=True)
        lua = b.build_lua(design,b.build_geometry(design),Path('model.fem'),Path('fem_results.csv'),sid,
            diagnostics_path=Path('diagnostics.csv'),mesh_level='fine',export_data_dir=case/'export')
        (case/'model.lua').write_text(lua.replace(case.as_posix()+'/', ''),encoding='utf-8',newline='\n')
        b.dump(case/'design.json',dict(sample_id=sid,design=asdict(design),geometry=copper['geometry'],
            model_revision=b.MODEL_REVISION,mesh_level='fine',mesh_sizes_m=b.MESH_PRESETS['fine'],
            contract_version=b.VERSION,batch_revision=b.BATCH_REVISION,core_loss=None))
        key = case.relative_to(run_dir).as_posix()
        for name in ('model.lua','design.json'): artifacts[key+'/'+name] = b.sha(case/name)
        jobs.append(dict(sample_id=sid,mesh='fine',case=key,status='PREPARED_NOT_SOLVED'))
    b.write_rows(run_dir/'copper_analytic.csv',copper_rows)
    for name in ('copper_analytic.csv','selected_inputs.csv'): artifacts[name] = b.sha(run_dir/name)
    plan = dict(batch_revision=b.BATCH_REVISION,contract_version=b.VERSION,
        numerical_protocol=contract['numerical_protocol'],source_snapshot_commit=b.git_head(),
        source_sample_path=SOURCE.resolve().as_posix(),source_sample_sha256=b.sha(SOURCE),
        selected_inputs_sha256=b.sha(run_dir/'selected_inputs.csv'),
        input_sha256={name:b.sha(ROOT/name) for name in b.INPUTS},
        code_sha256={name:b.sha(ROOT/name) for name in b.CODE},prepared_artifact_sha256=artifacts,
        jobs=jobs,status='PREPARED_NOT_SOLVED',environment=b.environment(),
        preparation_command=[sys.executable,*sys.argv],new_EM_solves_performed=0,
        new_thermal_solves_performed=0,EM_sources_exported=0,course_training_labels_generated=0)
    # Provenance locks actual local bytes after the canonical delivery check.
    plan['input_sha256'].update({name:b.sha(ROOT/name) for name in SOURCE_SHA256})
    plan['c_delivery_text_checks'] = {name:verify_delivery_text(ROOT/name, expected)
        for name,expected in SOURCE_SHA256.items()}
    for name in ('code/run_member_a_remaining.py','code/run_member_a_pareto15.py'):
        plan['code_sha256'][name] = b.sha(ROOT/name)
    plan.update(bulk_revision=bulk.REVISION, pareto_revision=REVISION,
        c_delivery_commit=C_COMMIT, expected_designs=15, expected_new_solves=15,
        mesh_policy='frozen_V1_fine_only', dataset_role='optimization_backsub_only',
        note='15 new EM rechecks, independent from LHS114; no per-design medium/fine convergence or thermal result claimed')
    bulk.atomic(run_dir/'batch_manifest.json',plan)
    bulk.atomic(run_dir/'progress.json',dict(expected=15,verified=0,failed=0,pending=15,
        new_solves_this_invocation=0,thermal_solves=0,complete_training_labels=0))
    return plan


def checked_plan(run_dir):
    check_source()
    plan = b.load(run_dir/'batch_manifest.json')
    if plan.get('pareto_revision') != REVISION:
        raise ValueError('Not a Pareto15 batch; old LHS114 results must not be reused')
    if len(plan['jobs']) != 15 or {j['sample_id'] for j in plan['jobs']} != set(IDS):
        raise ValueError('Changed Pareto job set')
    if any(j['mesh'] != 'fine' or j['case'] != 'fine/'+j['sample_id'] for j in plan['jobs']):
        raise ValueError('Changed mesh or case path')
    if b.sha(run_dir/'selected_inputs.csv') != plan['selected_inputs_sha256']:
        raise ValueError('Changed selected inputs')
    b.verify_prepared(run_dir,plan)
    return plan


def handoff(run_dir, report):
    """Canonical power aliases; no predicted temperatures used as solved labels."""
    rows = b.rows(run_dir/'em_loss_accounting.csv')
    output = []
    for row in rows:
        sid = row['sample_id']
        if sid not in IDS:
            raise ValueError('Unexpected exported design')
        core, full, active, end = [float(row[k]) for k in ('P_core_MODEL_ESTIMATE_W','P_cu_full_W','P_cu_active_W','P_cu_end_unmapped_W')]
        total, loaded = float(row['P_total_MODEL_ESTIMATE_W']), float(row['P_mapped_2D_MODEL_ESTIMATE_W'])
        if not all(math.isfinite(v) and v >= 0 for v in (core,full,active,end,total,loaded)):
            raise ValueError('Nonfinite or negative power')
        if not all(math.isclose(a,z,rel_tol=1e-8,abs_tol=1e-10) for a,z in ((total,core+full),(loaded,core+active),(total,loaded+end))):
            raise ValueError('Power bookkeeping is not closed')
        interface = run_dir/'em_sources'/f'{sid}_MODEL_ESTIMATE.json'
        source = b.load(interface)
        npz = interface.parent/source['core_field_file']
        if b.sha(npz) != source['core_field_sha256']:
            raise ValueError('Changed core source archive')
        output.append(dict(sample_id=sid,P_core_model_W=core,P_cu_full_W=full,
            P_cu_active_W=active,P_cu_end_W=end,P_total_model_W=total,P_loaded_2d_W=loaded,
            h_conv=10,delta_T_cross_section_K='',thermal_solved=False,
            data_role='optimization_backsub_only',physical_validation_passed=False,
            interface_json=interface.relative_to(run_dir).as_posix(),interface_sha256=b.sha(interface),
            core_npz=npz.relative_to(run_dir).as_posix(),core_npz_sha256=b.sha(npz)))
    target = run_dir/'power_handoff.csv'
    with target.open('w',encoding='utf-8',newline='') as f:
        names = list(output[0]) if output else ['sample_id','P_total_model_W','P_loaded_2d_W','thermal_solved']
        writer = csv.DictWriter(f,fieldnames=names);writer.writeheader();writer.writerows(output)
    bulk.atomic(run_dir/'handoff_status.json',dict(status=report['status'],em_verified=len(output),expected=15,
        next_owner='B: frozen_no_epsilon 2 mm thermal solve, then C: prediction comparison',
        thermal_solves=0,training_labels_generated=0,physical_validation_passed=False,
        c_delivery_commit=C_COMMIT,summary_sha256=b.sha(target)))
    return output


def execute(run_dir, **kwargs):
    checked_plan(run_dir)
    # Invalidate a previous handoff before rechecking any raw outputs.
    for name in ('power_handoff.csv','handoff_status.json'):
        if (run_dir/name).exists(): (run_dir/name).unlink()
    report = bulk.execute(run_dir, **kwargs)
    if report['status'] != 'BLOCKED_SOLVER_ENVIRONMENT':
        handoff(run_dir,report)
    return report


def package(run_dir):
    report = execute(run_dir,solve=False)
    if report['status'] != 'EM_SOURCE_EXPORT_COMPLETE':
        raise ValueError('All 15 EM sources must verify before packaging')
    files = ['selected_inputs.csv','batch_manifest.json','collection_report.json',
             'progress.json','em_loss_accounting.csv','power_handoff.csv','handoff_status.json']
    paths = [run_dir/name for name in files]
    for folder in ('copper','em_sources'):
        paths.extend(p for p in (run_dir/folder).rglob('*') if p.is_file())
    paths.extend(run_dir/j['case']/'run_record.json' for j in b.load(run_dir/'batch_manifest.json')['jobs'])
    target = run_dir/'pareto15_EM_handoff.zip'
    temp = target.with_suffix('.zip.tmp')
    try:
        with zipfile.ZipFile(temp,'w',compression=zipfile.ZIP_DEFLATED) as archive:
            for path in sorted(paths): archive.write(path,path.relative_to(run_dir).as_posix())
        temp.replace(target)
    finally:
        if temp.exists(): temp.unlink()
    bulk.atomic(run_dir/'package_record.json',dict(file=target.name,sha256=b.sha(target),bytes=target.stat().st_size,
        contents='B handoff sources and run records; raw FEM files remain in original local result directory'))
    return dict(package=str(target),sha256=b.sha(target),bytes=target.stat().st_size)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    for name in ('prepare-only','run','collect-only','package'): mode.add_argument('--'+name,action='store_true')
    parser.add_argument('--run-dir',type=Path,default=DEFAULT_RUN)
    parser.add_argument('--retry-failed',action='store_true')
    parser.add_argument('--limit',type=int)
    args = parser.parse_args()
    if args.retry_failed and not args.run: parser.error('--retry-failed requires --run')
    if args.limit is not None and (args.limit <= 0 or not args.run): parser.error('--limit requires --run and a positive integer')
    directory = args.run_dir.resolve()
    if directory == bulk.DEFAULT_RUN.resolve() or directory == ROOT or ROOT in directory.parents and not (ROOT/'results') in directory.parents:
        parser.error('Choose a separate results directory; never reuse the LHS114 directory')
    try:
        if not (directory/'batch_manifest.json').exists():
            if args.collect_only or args.package: raise ValueError('No Pareto15 batch has been prepared')
            prepare(directory)
        checked_plan(directory)
        if args.prepare_only:
            result = dict(status=b.load(directory/'batch_manifest.json')['status'],jobs=15,
                new_solves_this_invocation=0,run_dir=str(directory))
        elif args.package: result = package(directory)
        else: result = execute(directory,solve=args.run,retry_failed=args.retry_failed,limit=args.limit)
        print(json.dumps(result,ensure_ascii=False))
        return 0 if args.prepare_only or args.package or result['status']=='EM_SOURCE_EXPORT_COMPLETE' else 2 if result['status']=='BLOCKED_SOLVER_ENVIRONMENT' else 1
    except KeyboardInterrupt:
        print('Interrupted; progress retained. Inspect logs then retry failed items.',file=sys.stderr);return 130
    except (OSError,ValueError,KeyError) as exc:
        print(str(exc),file=sys.stderr);return 1


if __name__ == '__main__': raise SystemExit(main())
