"""Audit published reference data and compare future thermal results.

Default mode does NOT solve a field or report author simulations as our results.
Run from any directory. Uses only the Python standard library.
"""
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
REFERENCE = ROOT / 'data/reference_cases/ei230va_darzhanova2023'


def number(value, label):
    result = float(value)
    if not math.isfinite(result):
        raise ValueError('Non-finite value: ' + label)
    return result


def read_reference():
    with (REFERENCE / 'experimental_reference.csv').open(encoding='utf-8-sig') as f:
        rows = list(csv.DictReader(f))
    if len(rows) != 2 or {r['case_id'] for r in rows} != {'DC16', 'AC23'}:
        raise ValueError('Expected the two published experimental cases')
    result = {r['case_id']: r for r in rows}
    for row in rows:
        parts = [number(row[k], k) for k in ('P_coil_W', 'P_core_W', 'P_total_W')]
        if not math.isclose(parts[0] + parts[1], parts[2], abs_tol=1e-10):
            raise ValueError('Reference power partition is inconsistent')
    return result


def author_comparison(reference):
    with (REFERENCE / 'author_simulation_NOT_our_results.csv').open(encoding='utf-8-sig') as f:
        rows = list(csv.DictReader(f))
    output = []
    for row in rows:
        experiment = reference[row['case_id']]
        for probe in ('coil', 'core'):
            error = float(row['author_' + probe + '_probe_rise_K']) - float(
                experiment['experiment_' + probe + '_probe_rise_K'])
            output.append(dict(case_id=row['case_id'], probe=probe,
                               author_minus_experiment_K=error))
    return output


def compare_rows(rows, reference, metadata):
    if not rows:
        raise ValueError('No result rows supplied')
    seen = set()
    output = []
    rules = metadata['exploratory_screening_rules_project_chosen_not_paper_certification']
    for row in rows:
        case = row['case_id']
        if case not in reference:
            raise ValueError('Unknown case: ' + case)
        variant = row['variant_id'].strip()
        if not variant or (case, variant) in seen:
            raise ValueError('Missing or duplicate case/variant identifier')
        seen.add((case, variant))
        if row['measurement_basis'] != 'thermocouple_point_rise':
            raise ValueError('Compare thermocouple temperature RISE, not absolute/average/max temperature')
        if row['dimension'] not in ('2D', '3D'):
            raise ValueError('dimension must be 2D or 3D')
        if not re.fullmatch('[0-9a-fA-F]{64}', row['geometry_sha256']):
            raise ValueError('A real geometry SHA-256 must be recorded')
        if row['gap_configuration_status'] not in ('resolved', 'sensitivity_only'):
            raise ValueError('Gap configuration evidence status is required')
        d1, d2 = (number(row[k], k) for k in ('delta1_mm', 'delta2_mm'))
        if d1 <= 0 or d2 <= 0:
            raise ValueError('Gaps must be positive')
        if case == 'DC16' and not (math.isclose(d1, .6) and math.isclose(d2, 3.5)):
            raise ValueError('DC comparison uses the explicit experiment-specific 0.6/3.5 mm geometry')
        if case == 'AC23':
            allowed = metadata['case_specific_geometry']['AC23']['sensitivity_plan_mm']
            if not any(math.isclose(d1, a) and math.isclose(d2, b) for a, b in allowed):
                raise ValueError('AC geometry differs from the predeclared sensitivity plan')
            if row['gap_configuration_status'] != 'sensitivity_only':
                raise ValueError('AC gaps remain unresolved in this source packet')
        experiment = reference[case]
        powers = [number(row[k], k) for k in ('P_coil_full_device_W', 'P_core_full_device_W')]
        if any(p < 0 for p in powers):
            raise ValueError('Heat inputs must be nonnegative')
        if not all(math.isclose(p, float(experiment[k]), abs_tol=1e-8)
                   for p, k in zip(powers, ('P_coil_W', 'P_core_W'))):
            raise ValueError('Reference powers must be FULL-device prescribed inputs, not subdomain powers')
        total = math.fsum(powers)
        qout = number(row['Q_out_full_device_W'], 'Q_out_full_device_W')
        energy_error = 100 * abs(total - qout) / total
        mesh_change = number(row['mesh_change_max_probe_K'], 'mesh_change_max_probe_K')
        if mesh_change < 0:
            raise ValueError('Mesh change must be nonnegative')
        errors = {probe: number(row[probe + '_probe_rise_K'], probe) -
                  float(experiment['experiment_' + probe + '_probe_rise_K'])
                  for probe in ('coil', 'core')}
        screen = (max(map(abs, errors.values())) <= rules['max_probe_absolute_deviation_K']
                  and energy_error <= rules['max_full_device_energy_balance_relative_error_percent']
                  and mesh_change <= rules['max_probe_change_after_mesh_refinement_K'])
        output.append(dict(case_id=case, variant_id=variant,
            dimension=row['dimension'], delta1_mm=d1, delta2_mm=d2,
            predicted_probe_rise_K={p: float(row[p + '_probe_rise_K']) for p in ('coil', 'core')},
            prediction_minus_experiment_K=errors,
            full_device_energy_balance_error_percent=energy_error,
            mesh_change_max_probe_K=mesh_change,
            exploratory_numeric_screen_pass=screen,
            result_scope=('2D_PRECHECK_ONLY' if row['dimension'] == '2D' else
                          '3D_SENSITIVITY_ONLY' if case == 'AC23' else '3D_GEOMETRY_REVIEW_PENDING'),
            independent_reproduction_validated=False,
            eligible_as_existing_project_training_labels=False))
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--results', type=Path)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    reference = read_reference()
    metadata = json.loads((REFERENCE / 'metadata.json').read_text(encoding='utf-8'))
    report = dict(status='REFERENCE_AUDITED_NO_OWN_THERMAL_SOLVE',
                  source=metadata['source'],
                  author_comparison_NOT_our_results=author_comparison(reference),
                  our_results=[], independent_reproduction_validated=False,
                  eligible_as_existing_project_training_labels=False)
    if args.results:
        with args.results.open(encoding='utf-8-sig') as f:
            report['our_results'] = compare_rows(list(csv.DictReader(f)), reference, metadata)
        report['results_csv_sha256'] = hashlib.sha256(args.results.read_bytes()).hexdigest()
        report['status'] = 'RESULTS_COMPARED_NOT_AUTOMATICALLY_VALIDATED'
        actual_cases = {r['case_id'] for r in report['our_results']}
        ac_gaps = {(r['delta1_mm'], r['delta2_mm']) for r in report['our_results'] if r['case_id'] == 'AC23'}
        report['all_predeclared_cases_present'] = (actual_cases == {'DC16', 'AC23'}
            and all(any(math.isclose(a, x) and math.isclose(b, y) for a, b in ac_gaps)
                    for x, y in metadata['case_specific_geometry']['AC23']['sensitivity_plan_mm']))
    text = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + '\n'
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text, encoding='utf-8')
    print(text)


if __name__ == '__main__':
    main()
