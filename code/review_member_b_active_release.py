"""Recheck B's published copper-only package using current, unmodified A inputs.

This is a provenance and software regression check, never physical validation.
"""
import argparse
import csv
import hashlib
import importlib.util
import json
from pathlib import Path
import zipfile


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def review(package, inputs, conditions, solver, out, reuse=False):
    if out.exists() and not reuse:
        raise FileExistsError('Use a new output directory, or explicitly reuse checked current runs')
    out.mkdir(parents=True, exist_ok=reuse)
    spec = importlib.util.spec_from_file_location('b_published_solver', solver)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    with zipfile.ZipFile(package) as archive:
        package_has_fields = any(n.endswith('field.npz') for n in archive.namelist())
        summary_name = next(n for n in archive.namelist() if n.endswith('/summary.csv'))
        published = {row['sample']: row for row in csv.DictReader(archive.read(summary_name).decode().splitlines())}
        rows = []
        for sample, previous in published.items():
            source = inputs / (sample + '.json')
            manifest_name = next(n for n in archive.namelist() if n.endswith('/' + sample + '/run_manifest.json'))
            old = json.loads(archive.read(manifest_name))
            if reuse:
                current_manifest = json.loads((out / sample / 'run_manifest.json').read_text())
                expected = {source.name: sha(source), conditions.name: sha(conditions)}
                if current_manifest['input_sha256'] != expected:
                    raise ValueError('Existing run does not match current input bytes')
                with (out / sample / 'mesh_and_energy.csv').open() as file:
                    result = list(csv.DictReader(file))[-1]
            else:
                result = module.run_case(source, conditions, out / sample)
            fields = ('Q_loaded_W', 'Q_out_W', 'max_rise_K', 'solid_mean_rise_K')
            differences = {key: abs(float(result[key]) - float(previous[key])) for key in fields}
            okay = all(value <= 1e-9 * max(1.0, abs(float(previous[key]))) for key, value in differences.items())
            row = dict(sample_id=sample, input_sha256=sha(source),
                       prior_input_sha256=old['input_sha256'][source.name],
                       identical_input_bytes=sha(source) == old['input_sha256'][source.name],
                       conditional_result_reproduced=okay,
                       cells=int(result['cells']), prior_cells=int(previous['cells']),
                       max_rise_relative_difference_percent=100 * differences['max_rise_K'] / float(previous['max_rise_K']),
                       max_rise_K=float(result['max_rise_K']), prior_max_rise_K=float(previous['max_rise_K']),
                       max_rise_difference_K=differences['max_rise_K'], Q_loaded_W=float(result['Q_loaded_W']),
                       energy_relative_error=float(result['energy_relative_error']),
                       complete_training_eligible=False)
            rows.append(row)
            print(json.dumps(row), flush=True)
    if not rows:
        raise RuntimeError('Empty published package')
    with (out / 'current_input_reproduction.csv').open('w', newline='', encoding='utf-8') as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0])); writer.writeheader(); writer.writerows(rows)
    report = dict(status='CURRENT_INPUTS_RECOMPUTED_WITH_RECORDED_HISTORICAL_DIFFERENCES_NOT_PHYSICAL_VALIDATION',
                  original_package_sha256=sha(package), solver_sha256=sha(solver), conditions_sha256=sha(conditions),
                  current_input_runs_completed=len(rows),
                  historical_strict_reproduction_count=sum(x['conditional_result_reproduced'] for x in rows),
                  samples=rows, equivalent_outputs_do_not_prove_unavailable_old_JSON_semantics=True,
                  archived_conditions_file_bytes_unavailable=True,
                  package_contains_full_nodal_fields=package_has_fields,
                  recomputed_fields_saved_in_new_run_directories=True,
                  complete_training_eligible_count=0,
                  explanation='New calculations use current A files and current published B code. Original package is preserved. No historical input files or prior manifests are overwritten.')
    (out / 'review.json').write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    return report


def main():
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--package', type=Path, default=root / 'paper/S001_S005_active_copper_v2_results.zip')
    parser.add_argument('--inputs', type=Path, default=root / 'data/thermal_active_copper_v2_50')
    parser.add_argument('--conditions', type=Path, default=root / 'data/thermal_test_conditions.json')
    parser.add_argument('--solver', type=Path, default=root / 'code/thermal_active_copper_test.py')
    parser.add_argument('--outdir', type=Path, required=True)
    parser.add_argument('--reuse-current-runs', action='store_true', help='Read existing runs only after validating their current input hashes')
    args = parser.parse_args()
    review(args.package, args.inputs, args.conditions, args.solver, args.outdir, args.reuse_current_runs)


if __name__ == '__main__':
    main()
