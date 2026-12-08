"""A-only fine-mesh bulk EM batch with verified resume and archived retries."""
from __future__ import annotations
import argparse
import contextlib
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import sys
import traceback
import run_member_a_course_batch as b

ROOT=b.ROOT
DATA=ROOT/'data/member_a_remaining114_v1'
DEFAULT_RUN=ROOT/'results/member_a_remaining114_v1'
REVISION='member-a-remaining-fine-resume-v1'


def atomic(path,obj):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    temp=path.with_suffix(path.suffix+'.tmp')
    temp.write_text(json.dumps(obj,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf-8',newline='\n')
    os.replace(temp,path)


def build_inputs(directory=DATA):
    all_rows=b.rows(ROOT/'data/design_samples_lhs.csv');pilot=b.rows(b.DEFAULT_SAMPLES)
    accepted=b.load(ROOT/'data/member_a_lhs_pilot_20261207/completed_run_review_20261208.json')
    pilot_ids={r['sample_id'] for r in pilot}
    if accepted['status']!='PASS_SIX_A_EM_PILOTS' or {r['sample_id'] for r in accepted['cases']}!=pilot_ids:
        raise ValueError('Six accepted pilot IDs do not match selected pilot')
    if len(all_rows)!=120 or len({r['sample_id'] for r in all_rows})!=120 or len(pilot_ids)!=6:
        raise ValueError('Unexpected candidate/pilot count')
    if not pilot_ids<={r['sample_id'] for r in all_rows}:raise ValueError('Pilot IDs absent from candidates')
    c=b.model_context()[0]
    for row in all_rows:b.design_from_row(row,c)
    remaining=[row for row in all_rows if row['sample_id'] not in pilot_ids]
    directory.mkdir(parents=True,exist_ok=True);b.write_rows(directory/'remaining_designs.csv',remaining)
    review=dict(revision=REVISION,contract_version=b.VERSION,candidates=120,accepted_pilot_designs=6,
        remaining_designs=len(remaining),excluded_ids=sorted(pilot_ids),em_mesh='fine',expected_new_solves=114,
        preparation_only=True,new_EM_solves_performed=0,new_thermal_solves_performed=0,
        inputs_sha256={p:b.sha(ROOT/p) for p in ['data/design_samples_lhs.csv','data/course_model_oneway_v1/pilot_designs.csv','data/member_a_lhs_pilot_20261207/completed_run_review_20261208.json']},
        mesh_scope='Fine-only expansion after six development medium/fine screens; not a per-design medium/fine convergence claim',
        formal_bulk_start_condition='C confirms six paired-label interface before --run; --prepare-only may proceed first')
    atomic(directory/'preflight.json',review);return review


def prepare(run_dir,samples_file=DATA/'remaining_designs.csv'):
    # Reuse the tested generator; remove only fresh, generated medium templates.
    plan=b.prepare(run_dir,samples_file)
    shutil.rmtree(run_dir/'medium')
    plan['jobs']=[j for j in plan['jobs'] if j['mesh']=='fine']
    plan['prepared_artifact_sha256']={p:h for p,h in plan['prepared_artifact_sha256'].items() if not p.startswith('medium/')}
    plan['code_sha256']['code/run_member_a_remaining.py']=b.sha(Path(__file__))
    plan.update(bulk_revision=REVISION,status='PREPARED_NOT_SOLVED',mesh_policy='fine_only_after_development_pilot',
        note='No new medium/fine comparison is claimed for bulk designs; A-only fixed-loss electromagnetic expansion')
    atomic(run_dir/'batch_manifest.json',plan);return plan


def invalidate_export(run_dir,sid):
    for path in [run_dir/'em_sources'/f'{sid}_MODEL_ESTIMATE.json',run_dir/'em_sources/fields'/f'{sid}_core_MODEL_ESTIMATE.npz']:
        if path.exists():path.unlink()


def archive_attempt(case):
    archive=case/'attempts'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S_%fZ')
    files=[case/f for f in [*b.REQUIRED,'run_record.json','solver.log'] if (case/f).exists()]
    if files:
        archive.mkdir(parents=True)
        for path in files:
            target=archive/path.relative_to(case);target.parent.mkdir(parents=True,exist_ok=True);shutil.move(str(path),str(target))


def solve_one(run_dir,job,plan):
    case=run_dir/job['case'];archive_attempt(case)
    record=dict(case=job['case'],status='STARTED',started_utc=datetime.now(timezone.utc).isoformat(),
        code_sha256=plan['code_sha256'],input_sha256=plan['input_sha256'],source_snapshot_commit=plan['source_snapshot_commit'],
        command_argv=[sys.executable,*sys.argv],solver_call='femm.ActiveFEMM -> dofile(model.lua)',
        working_directory=case.as_posix(),prepared_lua_sha256=b.sha(case/'model.lua'),design_sha256=b.sha(case/'design.json'))
    atomic(case/'run_record.json',record)
    try:
        with (case/'solver.log').open('w',encoding='utf-8') as log,contextlib.redirect_stdout(log),contextlib.redirect_stderr(log):
            previous=Path.cwd()
            try:
                os.chdir(case);b.run_lua_script(case/'model.lua',tuple(case/n for n in b.REQUIRED))
            finally:os.chdir(previous)
        record.update(status='SOLVED_OUTPUTS_RECORDED',output_sha256={n:b.sha(case/n) for n in b.REQUIRED})
    except BaseException as exc:
        record.update(status='INTERRUPTED' if isinstance(exc,KeyboardInterrupt) else 'FAILED',reason=str(exc),traceback=traceback.format_exc())
        record['finished_utc']=datetime.now(timezone.utc).isoformat();atomic(case/'run_record.json',record)
        if isinstance(exc,(KeyboardInterrupt,SystemExit)):raise
        return False
    record['finished_utc']=datetime.now(timezone.utc).isoformat();atomic(case/'run_record.json',record);return True


def execute(run_dir,*,solve=False,retry_failed=False,limit=None):
    plan=b.load(run_dir/'batch_manifest.json')
    if plan.get('bulk_revision')!=REVISION:raise ValueError('Not a remaining fine batch')
    if any(j['mesh']!='fine' for j in plan['jobs']):raise ValueError('Bulk jobs must all be fine')
    b.verify_prepared(run_dir,plan)
    if solve and not b.environment()['run_prerequisites_available']:
        atomic(run_dir/'environment_status.json',dict(status='BLOCKED_SOLVER_ENVIRONMENT',new_solves=0,environment=b.environment()))
        return dict(status='BLOCKED_SOLVER_ENVIRONMENT',new_solves_this_invocation=0)
    samples={r['sample_id']:r for r in b.rows(run_dir/'selected_inputs.csv')};context=b.model_context()
    accounting=[];failures=[];new_solves=0;skipped=0
    atomic(run_dir/'collection_report.json',dict(status='IN_PROGRESS',EM_sources_exported=0,expected_designs=len(plan['jobs']),course_training_labels_generated=0))
    def verify(job):return b.collect_case(run_dir,job,plan,samples[job['sample_id']],context)
    def checkpoint():
        atomic(run_dir/'batch_manifest.json',plan)
        atomic(run_dir/'progress.json',dict(expected=len(plan['jobs']),verified=sum(j['status']=='VERIFIED' for j in plan['jobs']),
            failed=sum(j['status']=='FAILED' for j in plan['jobs']),pending=sum(j['status'] not in ('VERIFIED','FAILED') for j in plan['jobs']),
            new_solves_this_invocation=new_solves,thermal_solves=0,complete_training_labels=0))
    for job in plan['jobs']:
        sid=job['sample_id'];case=run_dir/job['case'];value=None;reason='No recorded solver output'
        had_attempt=(case/'run_record.json').exists() or any((case/n).exists() for n in b.REQUIRED)
        try:value=verify(job);skipped+=1
        except (OSError,ValueError,KeyError,IndexError,StopIteration) as exc:reason=str(exc)
        if value is None:
            invalidate_export(run_dir,sid)
            can_solve=solve and (not had_attempt or retry_failed) and (limit is None or new_solves<limit)
            if can_solve:
                job['status']='RUNNING';plan['solver_attempt_count']=plan.get('solver_attempt_count',0)+1;checkpoint();new_solves+=1
                try:
                    if solve_one(run_dir,job,plan):
                        plan['new_EM_solves_performed']+=1
                        value=verify(job)
                    else:reason=b.load(case/'run_record.json').get('reason','Solver failed')
                except KeyboardInterrupt:
                    job.update(status='FAILED',reason='Interrupted; use --retry-failed after checking logs');checkpoint();raise
                except (OSError,ValueError,KeyError,IndexError,StopIteration) as exc:reason=str(exc)
            if value is None:
                job.update(status='FAILED' if had_attempt or can_solve else 'PREPARED_NOT_SOLVED',reason=reason)
                if job['status']=='FAILED':failures.append(dict(sample_id=sid,reason=reason,retry_requires='--retry-failed'))
                checkpoint();continue
        screen=dict(mesh='fine',basis='six_development_pilots_passed_medium_fine_loss_screen',
            per_design_medium_fine_screen_performed=False,physical_validation_passed=False,hotspot_convergence_passed=False)
        accounting.append(b.export_source(run_dir,sid,value,screen,plan));job.update(status='VERIFIED',reason='')
        checkpoint();print(f"{sid}: VERIFIED ({len(accounting)}/{len(plan['jobs'])})",flush=True)
    # Always replace the table, including a header-only table when none passed.
    table=run_dir/'em_loss_accounting.csv'
    if accounting:b.write_rows(table,accounting)
    else:table.write_text('sample_id,P_core_MODEL_ESTIMATE_W,P_total_MODEL_ESTIMATE_W\n',encoding='utf-8')
    output_hashes={p.relative_to(run_dir).as_posix():b.sha(p) for p in (run_dir/'em_sources').rglob('*') if p.is_file()} if (run_dir/'em_sources').exists() else {}
    report=dict(status='EM_SOURCE_EXPORT_COMPLETE' if len(accounting)==len(plan['jobs']) else 'INCOMPLETE_OR_REJECTED',
        bulk_revision=REVISION,contract_version=b.VERSION,expected_designs=len(plan['jobs']),EM_sources_exported=len(accounting),
        new_solves_this_invocation=new_solves,total_successful_solver_output_runs=plan['new_EM_solves_performed'],verified_existing_cases_skipped=skipped,failures=failures,
        new_thermal_solves_performed=0,course_training_labels_generated=0,physical_validation_passed=False,output_sha256=output_hashes)
    atomic(run_dir/'collection_report.json',report);plan.update(status=report['status'],EM_sources_exported=len(accounting));checkpoint();return report


def main():
    p=argparse.ArgumentParser(description=__doc__);m=p.add_mutually_exclusive_group(required=True)
    m.add_argument('--build-inputs',action='store_true');m.add_argument('--prepare-only',action='store_true');m.add_argument('--run',action='store_true');m.add_argument('--collect-only',action='store_true')
    p.add_argument('--run-dir',type=Path,default=DEFAULT_RUN);p.add_argument('--retry-failed',action='store_true');p.add_argument('--limit',type=int)
    a=p.parse_args()
    if a.limit is not None and a.limit<=0:p.error('--limit must be positive')
    if a.retry_failed and not a.run:p.error('--retry-failed requires --run')
    try:
        if a.build_inputs:print(json.dumps(build_inputs(),ensure_ascii=False));return 0
        run_dir=a.run_dir.resolve()
        if not (run_dir/'batch_manifest.json').exists():
            if a.collect_only:raise ValueError('No batch manifest at requested directory')
            prepare(run_dir)
        if a.prepare_only:
            plan=b.load(run_dir/'batch_manifest.json');b.verify_prepared(run_dir,plan)
            print(json.dumps(dict(status=plan['status'],jobs=len(plan['jobs']),run_dir=str(run_dir)),ensure_ascii=False));return 0
        result=execute(run_dir,solve=a.run,retry_failed=a.retry_failed,limit=a.limit);print(json.dumps(result,ensure_ascii=False))
        return 0 if result['status']=='EM_SOURCE_EXPORT_COMPLETE' else 2 if result['status']=='BLOCKED_SOLVER_ENVIRONMENT' else 1
    except KeyboardInterrupt:print('Interrupted; progress retained. Inspect failed case then use --retry-failed.',file=sys.stderr);return 130
    except (OSError,ValueError,KeyError) as exc:print(str(exc),file=sys.stderr);return 1


if __name__=='__main__':raise SystemExit(main())
