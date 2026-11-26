"""Summarize all predeclared EI reference variants without selecting a best fit."""
import argparse
import csv
import hashlib
import json
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parents[1]


def analyze(summaries, out, run_dir=None):
    out.mkdir(parents=True, exist_ok=True)
    cases = {s['case']['id']: s for s in summaries}
    plan_bytes = (ROOT / 'data/reference_cases/ei230va_followup_assumed_v2/study_plan.json').read_bytes()
    plan = json.loads(plan_bytes)
    if set(cases) != {s['id'] for s in plan['runs']}:
        raise ValueError('Incomplete or unexpected scenario set')
    if any(s['plan_sha256'] != hashlib.sha256(plan_bytes).hexdigest() for s in summaries):
        raise ValueError('A run does not match the predeclared plan')
    for s in summaries:
        if s['case'] != next(c for c in plan['runs'] if c['id'] == s['case']['id']):
            raise ValueError('Run parameters differ from frozen case')
        for source, expected in [('P_coil_integrated_full_W', s['case']['P_coil_full_W']),
                                 ('P_core_integrated_full_W', s['case']['P_core_full_W'])]:
            if not np.isclose(s[source], expected, rtol=0, atol=1e-10):
                raise ValueError('Source normalization failed')
    def probes(s):
        return {p['id']: p['rise_K'] for p in s['candidate_probes']}
    baseline = probes(cases['dc16_baseline_check'])
    sensitivity = []
    for name in ['dc16_gap_cap_h10', 'dc16_end_y_0p8', 'dc16_end_y_1p2']:
        delta = {p: value - baseline[p] for p, value in probes(cases[name]).items()}
        sensitivity.append(dict(case_id=name, candidate_change_K=delta,
                                max_candidate_absolute_change_K=max(abs(x) for x in delta.values())))
    mesh = []
    for gap in ['0p6', '0p2']:
        medium = probes(cases[f'ac23_d1_{gap}_medium'])
        fine = probes(cases[f'ac23_d1_{gap}_fine'])
        delta = {p: fine[p] - medium[p] for p in fine}
        mesh.append(dict(delta1_mm=.6 if gap == '0p6' else .2,
                         per_candidate_change_K=delta,
                         max_candidate_absolute_change_K=max(abs(x) for x in delta.values())))
    rows = []
    for s in summaries:
        c = s['case']
        row = dict(case_id=c['id'], delta1_mm=c['delta1_mm'], end_y_scale=c['end_y_scale'],
                   gap_cap_h=c['gap_end_h_W_m2K'], mesh_mm=c['mesh_mm'], nodes=s['nodes'],
                   tetrahedra=s['tetrahedra'], P_coil_W=c['P_coil_full_W'], P_core_W=c['P_core_full_W'],
                   coil_mean_rise_K=s['material_statistics']['coil']['mean_rise_K'],
                   core_mean_rise_K=s['material_statistics']['core']['mean_rise_K'],
                   Q_out_W=s['Q_out_full_W'], energy_error_percent=s['energy_balance_error_percent'])
        row.update(probes(s)); rows.append(row)
    with (out / 'all_variants_NOT_VALIDATED.csv').open('w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0])); writer.writeheader(); writer.writerows(rows)
    review = dict(status='ALL_PREDECLARED_VARIANTS_COMPUTED_NOT_EXPERIMENTAL_VALIDATION',
                  plan_sha256=hashlib.sha256(plan_bytes).hexdigest(), completed_runs=len(summaries),
                  max_energy_balance_error_percent=max(s['energy_balance_error_percent'] for s in summaries),
                  DC_candidate_sensitivity=sensitivity, AC_mesh_comparisons=mesh,
                  physical_validation_passed=False, exact_sensor_coordinates_confirmed=False,
                  contact_resistance_identified=False, uncertainty_bounds_established=False,
                  original_project_training_eligible_count=0,
                  note='DC endpoint/air-cap and AC gap variants are assumptions. Fixed candidate points remain hypotheses. Mesh checks are not experimental validation.')
    candidate_field = ((run_dir / 'dc16_baseline_check/field.npz') if run_dir else
                       ROOT / 'data/reference_cases/ei230va_followup_assumed_v2/raw_fields/dc16_baseline_check.npz')
    original_field = ROOT / 'data/reference_cases/ei230va_dc16_3d_assumed_v1/raw_runs/mesh_1p25_amg/field.npz'
    if candidate_field.exists() and original_field.exists():
        with np.load(candidate_field) as new, np.load(original_field) as old:
            same = np.array_equal(new['points_m'], old['points_m']) and np.array_equal(new['tetrahedra'], old['tetrahedra'])
            review['v1_baseline_identical_mesh'] = bool(same)
            if same:
                review['v1_baseline_max_nodal_difference_K'] = float(np.max(abs(new['rise_K'] - old['rise_K'])))
    (out / 'run_summaries_NOT_VALIDATED.json').write_text(json.dumps(summaries, indent=2) + '\n')
    (out / 'numerical_review_NOT_VALIDATED.json').write_text(json.dumps(review, indent=2) + '\n')
    names = ['dc16_baseline_check','dc16_gap_cap_h10','dc16_end_y_0p8','dc16_end_y_1p2']
    short = ['Base', 'Gap cap h=10', 'End Y x0.8', 'End Y x1.2']
    probe_ids = list(baseline)
    fig, axes = plt.subplots(2, 2, figsize=(12, 8), layout='constrained')
    for j, pid in enumerate(probe_ids):
        axes[0,0].plot(range(4), [probes(cases[n])[pid] - baseline[pid] for n in names], 'o-', label=pid)
    axes[0,0].set(xticks=range(4), xticklabels=short, ylabel='Candidate rise change vs base (K)', title='DC16: assumption sensitivity')
    axes[0,0].tick_params(axis='x', labelrotation=15)
    axes[0,0].legend(fontsize=7)
    labels = ['Cw','Ce','Kx','Kf','Ky']
    for gap, marker in [('0p2','s'),('0p6','o')]:
        values = probes(cases[f'ac23_d1_{gap}_fine'])
        axes[0,1].plot(range(5), [values[p] for p in probe_ids], marker+'-', label='delta1='+gap.replace('p','.')+' mm')
    axes[0,1].set(xticks=range(5), xticklabels=labels, ylabel='Candidate temperature rise (K)', title='AC23: both assumed gaps reported')
    axes[0,1].legend()
    for i, m in enumerate(mesh):
        axes[1,0].bar(np.arange(5) + (i-.5)*.3, [abs(m['per_candidate_change_K'][p]) for p in probe_ids], width=.3, label=f"delta1={m['delta1_mm']} mm")
    axes[1,0].set(xticks=range(5), xticklabels=labels, ylabel='Absolute 2 to 1.25 mm change (K)', title='AC23: point mesh stability')
    axes[1,0].legend()
    axes[1,1].bar(range(8), [r['P_coil_W'] + r['P_core_W'] for r in rows], color='#b5c8d6', label='Generated')
    axes[1,1].plot(range(8), [r['Q_out_W'] for r in rows], 'k.', label='Integrated heat out')
    axes[1,1].set(xticks=range(8), xticklabels=['DC base','DC cap','DC Y-.2','DC Y+.2','AC .6 M','AC .6 F','AC .2 M','AC .2 F'], ylabel='Full-device power (W)', title='Power normalization and balance')
    axes[1,1].tick_params(axis='x', labelrotation=35); axes[1,1].legend()
    fig.suptitle('Assumed reference geometry; candidates are NOT identified thermocouples', fontsize=12)
    fig.savefig(out / 'dc_ac_followup_review.png', dpi=180); plt.close(fig)
    return review


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--run-dir', type=Path)
    group.add_argument('--summaries', type=Path)
    parser.add_argument('--outdir', type=Path, required=True)
    args = parser.parse_args()
    summaries = (json.loads(args.summaries.read_text()) if args.summaries else
                 [json.loads(p.read_text()) for p in sorted(args.run_dir.glob('*/summary.json'))])
    # Preserve the frozen plan ordering for tables and plots.
    order = {c['id']: i for i,c in enumerate(json.loads((ROOT / 'data/reference_cases/ei230va_followup_assumed_v2/study_plan.json').read_text())['runs'])}
    summaries.sort(key=lambda s: order[s['case']['id']])
    print(json.dumps(analyze(summaries, args.outdir, args.run_dir), indent=2))


if __name__ == '__main__':
    main()
