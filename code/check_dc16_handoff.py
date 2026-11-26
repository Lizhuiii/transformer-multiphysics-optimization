"""Standard-library checks for DC16 review files; PASS is numerical readiness only."""
import argparse
import hashlib
import json
import math
from pathlib import Path


def check(root):
    handoff = json.loads((root / 'data/member_a_handoff_review_20261126/dc16_member_b_handoff.json').read_text(encoding='utf-8'))
    for item in handoff['files']:
        path = root / item['path']
        if path.stat().st_size != item['bytes'] or hashlib.sha256(path.read_bytes()).hexdigest() != item['sha256']:
            raise ValueError('Missing or changed review input: ' + item['path'])
    summary = json.loads((root / 'data/reference_cases/ei230va_dc16_3d_assumed_v1/raw_runs/mesh_1p25_amg/summary.json').read_text())
    checks = {
        'full_coil_power_16W': summary['P_coil_full_W'] == 16,
        'full_core_power_0W': summary['P_core_full_W'] == 0,
        'symmetry_factor_8': summary['symmetry_factor'] == 8,
        'source_integral_16W': math.isclose(summary['P_generated_full_W'], 16, rel_tol=0, abs_tol=1e-10),
        'coil_qV_16W': math.isclose(summary['q_coil_W_m3'] * summary['material_statistics']['coil']['volume_full_m3'], 16, rel_tol=0, abs_tol=1e-10),
        'full_device_heat_balance': abs(summary['Q_out_full_W'] - 16) / 16 * 100 < .001,
        'linear_residual': summary['relative_linear_residual_inf'] < 1e-6,
        'sensor_points_remain_unconfirmed': all(p['actual_experimental_sensor_coordinate_confirmed'] is False for p in summary['candidate_probes_NOT_confirmed_thermocouples']),
        'no_physical_validation_claim': summary['independent_reproduction_validated'] is False and handoff['physical_validation_passed'] is False,
        'no_original_training_eligibility': summary['eligible_as_existing_project_training_labels'] is False and handoff['eligible_for_original_project_training'] is False,
        'prescribed_power_no_feedback': summary['temperature_feedback'] is False,
    }
    if not all(checks.values()):
        raise ValueError('Review failed: ' + ', '.join(k for k,v in checks.items() if not v))
    return dict(status='PASS_NUMERICAL_REVIEW_INPUTS_ONLY', checks=checks,
                physical_validation_passed=False, eligible_for_original_project_training=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument('--out', type=Path)
    args = parser.parse_args()
    result = check(args.root)
    text = json.dumps(result, ensure_ascii=False, indent=2) + '\n'
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding='utf-8')
    print(text)


if __name__ == '__main__':
    main()
