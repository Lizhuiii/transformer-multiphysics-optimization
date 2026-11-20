"""Check member A's current handoff and report downstream blockers.

This is a status audit of the partial copper-v2 interface, not a solver or a
training-label generator. It never changes original JSON, losses or valid flags.
"""
from pathlib import Path
import argparse
import csv
import hashlib
import json
import math

ROOT = Path(__file__).resolve().parents[1]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def rows(path):
    with path.open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def finite(value):
    try:
        return math.isfinite(float(value))
    except (ValueError, TypeError):
        return False


def report(root=ROOT):
    cfg = json.loads((root/'data/benchmark_conditions.json').read_text())
    provenance = json.loads((root/'data/copper_v2_sources.json').read_text())
    copper = {v['sample_id']: v for v in rows(root/'data/copper_v2_50.csv')}
    baseline = rows(root/'data/fem_results_v2_benchmark50.csv')
    if [v['sample_id'] for v in baseline] != cfg['sample_ids'] or set(copper) != set(cfg['sample_ids']):
        raise ValueError('baseline/copper sample IDs differ')
    inputs = ['data/benchmark_conditions.json', 'data/copper_v2_sources.json',
              'data/copper_v2_50.csv', 'data/fem_results_v2_benchmark50.csv',
              'data/core_loss_requirements.json', 'data/design_samples_lhs.csv']
    if sha(root/'data/copper_v2_50.csv') != provenance['output_sha256']['data/copper_v2_50.csv']:
        raise ValueError('copper table provenance mismatch')
    receipts = []
    for sid in cfg['sample_ids']:
        name = f'data/thermal_active_copper_v2_50/{sid}.json'; path = root/name
        if sha(path) != provenance['output_sha256'][name]:
            raise ValueError('formal interface hash differs: '+sid)
        j = json.loads(path.read_text()); src = j['source']; excitation = j['excitation']
        if (j['sample_id'] != sid or j['interface_version'] != 'thermal-active-copper-v2'
                or j['magnetic_revision'] != cfg['model_revision']
                or excitation['frequency_Hz'] != 50 or excitation['mmf_rms_Aturn'] != 50
                or excitation['secondary_current_rms_A'] != 0):
            raise ValueError('interface version/working condition differs: '+sid)
        full, active, end = [src[k] for k in ('full_winding_copper_W', 'mapped_active_copper_W', 'endturn_copper_not_mapped_W')]
        if not all(finite(v) and v >= 0 for v in (full, active, end)) or not math.isclose(full, active+end, rel_tol=1e-12):
            raise ValueError('invalid copper power decomposition')
        regions = src['regions']
        if {v['region'] for v in regions} != {'primary_left', 'primary_right', 'secondary_left', 'secondary_right'} or len(regions) != 4:
            raise ValueError('unexpected winding region set')
        for v in regions:
            volume = (v['x_max_m']-v['x_min_m'])*(v['y_max_m']-v['y_min_m'])*v['depth_m']
            if not finite(volume) or volume <= 0 or not math.isclose(volume, v['region_volume_m3'], rel_tol=1e-12):
                raise ValueError('winding volume differs')
            expected = active/2 if v['region'].startswith('primary') else 0
            if (not finite(v['q_W_m3']) or v['q_W_m3'] < 0
                    or not math.isclose(v['allocated_power_W'], expected, rel_tol=1e-12, abs_tol=1e-15)
                    or not math.isclose(v['q_W_m3']*volume, expected, rel_tol=1e-12, abs_tol=1e-15)):
                raise ValueError('winding source allocation/integral differs')
        row = copper[sid]
        for key, value in [('P_cu_open_full_winding_W', full), ('P_cu_open_active_2d_W', active), ('P_cu_open_endturn_unmapped_W', end)]:
            if not math.isclose(float(row[key]), value, rel_tol=1e-12):
                raise ValueError('JSON/table power differs')
        validity = j['validity']
        reasons = []
        if src['core_heat_W'] is None: reasons.append('missing_reviewed_core_heat')
        if not validity['complete_copper_heat_mapped']: reasons.append('endturn_thermal_path_not_in_2d_interface')
        if not validity['thermal_solved']: reasons.append('no_complete_temperature_label_in_A_input')
        if j['thermal_conditions']['resistivity_reference_temperature_C'] is None: reasons.append('resistivity_reference_temperature_not_frozen')
        receipts.append(dict(sample_id=sid, path=name, sha256=sha(path), interface_version=j['interface_version'],
                             full_winding_copper_W=full, mapped_active_copper_W=active,
                             endturn_copper_not_mapped_W=end, ready_for_B_active_source_software_test=True,
                             usable_as_complete_transformer_heat_source=validity['usable_as_complete_transformer_heat_source'],
                             complete_result_blockers=reasons))
        inputs.append(name)
    eligible = [v['sample_id'] for v in baseline if v['valid'] == '1' and finite(v['P_total']) and finite(v['T_max'])
                and next(x for x in receipts if x['sample_id'] == v['sample_id'])['usable_as_complete_transformer_heat_source']]
    requirements = json.loads((root/'data/core_loss_requirements.json').read_text())
    return dict(snapshot_date='2026-11-20', audit_scope='A formal inputs and current baseline labels; not a new physical solve',
        interfaces_verified=5, ready_for_B_active_source_software_test=True,
        ready_for_complete_temperature_prediction=all(v['usable_as_complete_transformer_heat_source'] for v in receipts),
        complete_training_eligible_baseline_count=len(eligible), baseline_design_count=len(baseline),
        lhs_candidates=len(rows(root/'data/design_samples_lhs.csv')), lhs_candidates_are_labelled_results=False,
        core_loss_review_status=requirements['review_status'],
        formal_inputs=receipts, eligible_baseline_ids=eligible,
        priority_order=[
            dict(priority=0, owner='A', task='review_matching_core_loss_model_and_export_spatial_heat',
                 blocks=['B_complete_heat_source', 'C_formal_total_loss_labels']),
            dict(priority=0, owner='A+B', task='freeze_endturn_heat_treatment_and_thermal_conditions',
                 A_part='supply_full_active_endturn_powers_and_resistivity_assumptions',
                 B_part='define_thermal_paths_materials_boundaries_and_balance', blocks=['complete_temperature_labels']),
            dict(priority=1, owner='A+B', task='deliver_first_complete_five_designs_before_scaling_sampling',
                 blocks=['C_training_with_real_labels']),
        ],
        can_start_without_waiting_for_complete_A_results=dict(
            B=['read_five_original_JSONs_and_record_hashes', 'active_source_heat_balance_and_grid_tests',
               'thermal_parameter_boundary_end_region_models', 'coupling_driver_with_explicit_test_stubs'],
            C=['data_validation_and_provenance_checks', 'MLP_training_evaluation_and_NSGA_II_code',
               'synthetic_pipeline_tests_labelled_as_synthetic']),
        publication_gate='Neither finite copper-only temperature nor a valid flag alone establishes full training eligibility.',
        source_sha256={name: sha(root/name) for name in inputs})


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--out', type=Path, default=ROOT/'data/member_a_downstream_readiness_20261120.json')
    a = p.parse_args(); value = report()
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({k: v for k, v in value.items() if k not in ('formal_inputs', 'source_sha256', 'priority_order', 'can_start_without_waiting_for_complete_A_results')}, ensure_ascii=False, indent=2))
