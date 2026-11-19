"""Audit the returned S003 pilot without changing original run files.

Recompute all core B vectors directly from complex nodal A in model.ans,
verify actual FEM material labels and mesh, then rebuild the five result tables.
"""
from pathlib import Path
import argparse
import hashlib
import json
import math
import re

from run_member_a_local_mesh import (ROOT, INPUT_FILES, REVISION, read_plan,
    verify_case, comparisons, in_patch, fixed_probes, corner_patches,
    design_from_sample, expanded_geometry)
from run_member_a_mesh_designs import load_baseline, digest, write_csv
from run_member_a_air_check import all_case_hashes
from run_batch import read_csv
from analyze_designs_50 import parse_phasor


def same_table(actual, expected):
    if len(actual) != len(expected):
        raise ValueError('recomputed table row count differs')
    for i, (a, b) in enumerate(zip(actual, expected)):
        if set(a) != set(b):
            raise ValueError('recomputed table columns differ')
        for key, value in b.items():
            if isinstance(value, bool) or isinstance(value, str):
                equal = a[key] == str(value)
            else:
                equal = math.isclose(float(a[key]), value, rel_tol=2e-9, abs_tol=1e-12)
            if not equal:
                raise ValueError(f'recomputed table differs at row {i}, column {key}')


def fem_and_answer_audit(case, meta):
    fem = (case/'model.fem').read_text(errors='replace')
    material_sections = re.findall(r'<BeginBlock>(.*?)<EndBlock>', fem, re.S)
    names = [re.search(r'<BlockName>\s*=\s*"([^"]+)"', section).group(1) for section in material_sections]
    if names != ['Air', 'Copper', 'M-19 Steel']:
        raise ValueError('unexpected actual FEM materials')
    lines = fem.splitlines()
    header = next(i for i, line in enumerate(lines) if line.startswith('[NumBlockLabels]'))
    count = int(lines[header].split('=')[1])
    labels = [list(map(float, line.split())) for line in lines[header+1:header+1+count]]
    if count != 16 or sum(int(v[6]) == 1 for v in labels) != 9:
        raise ValueError('actual core partition labels differ')
    core_material = names.index('M-19 Steel')+1
    for patch in meta['corner_patches']:
        found = [v for v in labels if math.dist(v[:2], patch['label']) < 1e-10]
        if len(found) != 1:
            raise ValueError('missing actual patch label')
        label = found[0]
        if (int(label[2]) != core_material or int(label[4]) != 0 or label[5] != 0 or int(label[6]) != 1
                or not math.isclose(label[3], meta['local_mesh_size_m'], rel_tol=1e-12)):
            raise ValueError('actual patch material/circuit/mesh differs')
    answer = (case/'model.ans').read_text(errors='replace').splitlines()
    i = answer.index('[Solution]'); n = int(answer[i+1]); j = i+2+n
    nodes = [list(map(float, line.split()[:4])) for line in answer[i+2:j]]
    elements = [list(map(int, line.split()[:4])) for line in answer[j+1:j+1+int(answer[j])]]
    exported_nodes = read_csv(case/'export/mesh_nodes.csv')
    exported_elements = read_csv(case/'export/mesh_elements.csv')
    if len(nodes) != len(exported_nodes) or len(elements) != len(exported_elements):
        raise ValueError('answer/export counts differ')
    for k, (node, exported) in enumerate(zip(nodes, exported_nodes), 1):
        if int(exported['id']) != k or any(abs(node[t]-float(exported[('x', 'y')[t]])) > 6e-9 for t in (0, 1)):
            raise ValueError('original answer node differs from export')
    triangles = {}
    for k, (elem, exported) in enumerate(zip(elements, exported_elements), 1):
        if elem[:3] != [int(exported[key])-1 for key in ('n1', 'n2', 'n3')]:
            raise ValueError('original answer connectivity differs')
        if not 0 <= elem[3] < len(labels) or int(labels[elem[3]][6]) != int(exported['group']):
            raise ValueError('original answer material group differs')
        if int(exported['group']) == 1:
            if int(labels[elem[3]][2]) != core_material:
                raise ValueError('core element actually uses another material')
            triangles[k] = [nodes[t] for t in elem[:3]]
    maximum_error = 0.0
    core = read_csv(case/'export/core_centroids.csv')
    if len(core) != len(triangles):
        raise ValueError('original answer core coverage differs')
    for row in core:
        a, b, c = triangles[int(row['element_id'])]
        determinant = (b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0])
        if abs(determinant) < 1e-22:
            raise ValueError('degenerate original answer triangle')
        values = [complex(v[2], v[3]) for v in (a, b, c)]
        dx = ((values[1]-values[0])*(c[1]-a[1])-(values[2]-values[0])*(b[1]-a[1]))/determinant
        dy = ((b[0]-a[0])*(values[2]-values[0])-(c[0]-a[0])*(values[1]-values[0]))/determinant
        for actual, key in ((dy, 'Bx_T'), (-dx, 'By_T')):
            exported = parse_phasor(row[key]); error = abs(actual-exported)
            maximum_error = max(maximum_error, error)
            if error > 2e-8*max(1, abs(actual)):
                raise ValueError('B export differs from derivative of original nodal A')
    # Canonical actual triangle coordinates, not just counts or nominal sizes.
    signatures = {p['patch_id']: set() for p in meta['corner_patches']}
    for row in core:
        for patch in meta['corner_patches']:
            if in_patch((float(row['x_m']), float(row['y_m'])), patch):
                vertices = tuple(sorted((v[0], v[1]) for v in triangles[int(row['element_id'])]))
                signatures[patch['patch_id']].add(vertices)
    regions = []
    for patch in meta['corner_patches']:
        selected = [r for r in core if in_patch((float(r['x_m']), float(r['y_m'])), patch)]
        area = sum(float(r['area_m2']) for r in selected)
        integral = sum(float(r['area_m2'])*float(r['Bmag_T'])**2 for r in selected)
        if not math.isclose(area, patch['area_m2'], rel_tol=2e-6, abs_tol=1e-11):
            raise ValueError('fixed-area diagnostic region coverage differs')
        regions.append(dict(patch_id=patch['patch_id'], area_m2=area,
                            area_integral_B2_T2_m2=integral, fixed_area_RMS_B_T=math.sqrt(integral/area),
                            diagnostic_added_after_run=True, replaces_predeclared_criterion=False))
    material_sha = hashlib.sha256('\n'.join(v.strip() for v in material_sections).encode()).hexdigest()
    return dict(core_vectors_recomputed=len(core), maximum_B_vector_absolute_error_T=maximum_error,
                material_definitions_sha256=material_sha), signatures, regions


def verify(run, archive, root=ROOT):
    cfg, samples, _, _ = load_baseline(root=root); plan = read_plan(root)
    sample = next(s for s in samples if s['sample_id'] == 'S003')
    status = json.loads((run/'run_status.json').read_text(encoding='utf-8'))
    if (status['mode'] != 'solve' or status['study_revision'] != REVISION or status['sample_ids'] != ['S003']
            or status['overall'] != 'solved_sensitivity_reported_not_formal_validation'
            or status['planned_cases'] != 6 or status['actual_new_solves'] != 6
            or any(status[key] is not False for key in ('formal_boundary_validated', 'core_loss_calibrated', 'thermal_solved'))):
        raise ValueError('not a completed, correctly labelled S003 pilot')
    if set(status['input_sha256']) != set(INPUT_FILES):
        raise ValueError('unexpected input file set')
    for name, sha in status['input_sha256'].items():
        if digest(root/name) != sha or digest(run/'input_snapshot'/name) != sha:
            raise ValueError('input/source snapshot differs: '+name)
    expected = {f'S003/margin_{factor}/local_{level}' for factor in (2, 4) for level in range(3)}
    if len(status['completed_cases']) != 6 or set(status['completed_cases']) != expected or set(status['case_sha256']) != expected:
        raise ValueError('not exactly the six pilot cases')
    original_outputs = ('local_mesh_summary.csv', 'corner_mesh_actual.csv', 'fixed_probes.csv',
                        'sensitivity_comparison.csv', 'mesh_effectiveness.csv')
    if set(status['output_sha256']) != set(original_outputs):
        raise ValueError('unexpected output file set')
    for name, sha in status['output_sha256'].items():
        if digest(run/name) != sha:
            raise ValueError('original output hash differs: '+name)
    summaries, local, probes, audits, regions = [], [], [], [], []
    signatures = {}
    for factor in (2, 4):
        for level in range(3):
            label = f'S003/margin_{factor}/local_{level}'; case = run/f'margin_{factor}'/f'local_{level}'/'S003'
            if all_case_hashes(case) != status['case_sha256'][label]:
                raise ValueError('raw case file hash differs: '+label)
            st, lo, pr = verify_case(case, sample, cfg, factor, level, plan)
            audit, sig, region_values = fem_and_answer_audit(case, json.loads((case/'design.json').read_text()))
            summaries.append(st); local.extend(lo); probes.extend(pr)
            regions.extend(dict(sample_id='S003', air_margin_factor=factor, local_mesh_level=level, **v) for v in region_values)
            audits.append(dict(case=label, **audit)); signatures[factor, level] = sig
            print('Verified:', label, flush=True)
    if len({v['material_definitions_sha256'] for v in audits}) != 1:
        raise ValueError('actual material definitions changed between cases')
    compared, effectiveness = comparisons(summaries, probes, local, ['S003'], plan)
    regenerated = [summaries, local, probes, compared, effectiveness]
    for name, rows in zip(original_outputs, regenerated):
        same_table(read_csv(run/name), rows)
    for key, value in {
        'measured_refinement_all_effective': all(v['measured_refinement_effective'] for v in effectiveness),
        'magnetic_comparisons_all_within_1pct': all(v['magnetic_pair_within_1pct'] for v in compared),
        'fixed_probe_comparisons_all_within_1pct': all(v['fixed_probes_all_within_1pct'] for v in compared),
    }.items():
        if status[key] is not value:
            raise ValueError('recorded interpretation differs: '+key)
    case_plan = [dict(sample_id='S003', air_margin_factor=f, local_mesh_level=lev,
                      requested_local_mesh_m=h, status='planned_not_a_result')
                 for f in (2, 4) for lev, h in enumerate(plan['local_mesh_sizes_m'])]
    probe_plan = [dict(sample_id='S003', **p) for p in fixed_probes(corner_patches(expanded_geometry(design_from_sample(sample), 2), .004), plan)]
    same_table(read_csv(run/'case_plan.csv'), case_plan); same_table(read_csv(run/'fixed_probe_plan.csv'), probe_plan)
    matches = []
    for level in range(3):
        a, b = signatures[2, level], signatures[4, level]
        same = [name for name in a if a[name] == b[name]]
        matches.append(dict(sample_id='S003', local_mesh_level=level,
                            requested_local_mesh_m=plan['local_mesh_sizes_m'][level],
                            identical_corner_patches=len(same), total_corner_patches=8,
                            all_patch_triangles_identical=len(same) == 8))
    # Never export the historical copper estimate as a current result label.
    cleaned = [{k: v for k, v in row.items() if k != 'P_cu_W'} for row in summaries]
    by_region = {(v['air_margin_factor'], v['local_mesh_level'], v['patch_id']): v for v in regions}
    region_comparisons = []
    for row in compared:
        for patch in signatures[2, 0]:
            x = by_region[row['value_domain'], row['value_level'], patch]['fixed_area_RMS_B_T']
            ref = by_region[row['reference_domain'], row['reference_level'], patch]['fixed_area_RMS_B_T']
            region_comparisons.append(dict(sample_id='S003', comparison=row['comparison'],
                value_domain=row['value_domain'], reference_domain=row['reference_domain'],
                value_level=row['value_level'], reference_level=row['reference_level'], patch_id=patch,
                fixed_area_RMS_relative_difference=abs(x-ref)/ref,
                diagnostic_added_after_run=True, replaces_predeclared_criterion=False))
    manifest = dict(study_revision=REVISION, source_archive_name=archive.name,
                    source_archive_sha256=digest(archive), run_id=run.name,
                    verification='passed_hashes_actual_FEM_and_recomputed_nodal_A_gradients',
                    verified_cases=6, verified_designs=1, input_files_verified=12,
                    raw_case_files_verified=60, original_output_hashes_verified=5,
                    input_sha256=status['input_sha256'], case_sha256=status['case_sha256'],
                    original_run_status_sha256=digest(run/'run_status.json'),
                    original_output_sha256=status['output_sha256'], case_audits=audits,
                    core_vectors_recomputed=sum(v['core_vectors_recomputed'] for v in audits),
                    fixed_probe_values_verified=len(probes), local_patch_statistics_verified=len(local),
                    formal_boundary_validated=False, local_peak_mesh_converged_at_1pct=False,
                    full_temperature_training_ready=False, core_loss_calibrated=False, thermal_solved=False,
                    source_raw_files_modified=False, legacy_copper_excluded_from_checked_summary=True,
                    fixed_area_integrals_added_as_posthoc_diagnostic=True,
                    fixed_area_integrals_replace_acceptance_criterion=False,
                    interpretation='same-mesh domain sensitivity small at 0.5/0.25 mm; within-domain mesh sensitivity remains')
    return dict(summary=cleaned, corner_mesh=local, fixed_probes=probes, comparison=compared,
                effectiveness=effectiveness, domain_mesh_match=matches,
                region_integrals=regions, region_comparison=region_comparisons), manifest


def plot(rows, root):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(2, 2, figsize=(10, 7), layout='constrained')
    sizes = [1, .5, .25]
    for factor, marker in ((2, 'o'), (4, 's')):
        values = [v for v in rows['summary'] if v['air_margin_factor'] == factor]
        axes[0, 0].plot(sizes, [v['B_max_T'] for v in values], marker=marker, label=f'Air margin {factor}x')
        axes[0, 1].plot(sizes, [v['B_rms_T'] for v in values], marker=marker, label=f'Air margin {factor}x')
    for ax in axes[0]:
        ax.invert_xaxis(); ax.set_xticks(sizes); ax.set_xlabel('Requested local size (mm)'); ax.legend(fontsize=8); ax.grid(alpha=.2)
    axes[0, 0].set_title('Peak remains mesh sensitive'); axes[0, 0].set_ylabel('Maximum phasor norm (T)')
    axes[0, 1].set_title('Spatial RMS varies little'); axes[0, 1].set_ylabel('Volume spatial RMS (T)')
    for ax, kind, title in [(axes[1, 0], 'domain_same_local_mesh', 'Same local size: 2x vs 4x domain'),
                             (axes[1, 1], 'mesh_same_domain', 'Same domain: successive local sizes')]:
        values = [v for v in rows['comparison'] if v['comparison'] == kind]
        labels = [f'{sizes[v["value_level"]]:g} mm' if kind.startswith('domain') else
                  f'{v["value_domain"]}x: {sizes[v["value_level"]]:g} to {sizes[v["reference_level"]]:g}' for v in values]
        x = list(range(len(values))); width=.35
        ax.bar([i-width/2 for i in x], [v['B_max_T_relative_difference']*100 for v in values], width, label='Maximum B')
        ax.bar([i+width/2 for i in x], [v['max_fixed_probe_relative_difference']*100 for v in values], width, label='Worst fixed probe')
        ax.axhline(1, ls='--', color='#9f3b32', label='1% comparison line')
        ax.set_xticks(x, labels, rotation=12); ax.set_ylabel('Relative difference (%)'); ax.set_title(title, fontsize=10); ax.legend(fontsize=7); ax.grid(axis='y', alpha=.2)
    fig.suptitle('S003 | 6 actual FEMM solves | 50 Hz, 50 RMS A-turn | no formal convergence claim')
    fig.savefig(root/'figures/local_mesh_s003_checked.png', dpi=180); plt.close(fig)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run-dir', type=Path, required=True); p.add_argument('--archive', type=Path, required=True)
    p.add_argument('--library-file-id')
    a = p.parse_args()
    rows, manifest = verify(a.run_dir, a.archive)
    paths = []
    for name, table in rows.items():
        path = ROOT/f'data/local_mesh_s003_{name}_checked.csv'; write_csv(path, table); paths.append(path)
    plot(rows, ROOT); paths.append(ROOT/'figures/local_mesh_s003_checked.png')
    manifest['analysis_script_sha256'] = digest(Path(__file__))
    manifest['source_library_file_id'] = a.library_file_id
    manifest['output_sha256'] = {p.relative_to(ROOT).as_posix(): digest(p) for p in paths}
    (ROOT/'data/local_mesh_s003_sources.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    print(json.dumps({k: v for k, v in manifest.items() if k not in ('input_sha256', 'case_sha256', 'original_output_sha256', 'case_audits', 'output_sha256')}, indent=2))


if __name__ == '__main__':
    main()
