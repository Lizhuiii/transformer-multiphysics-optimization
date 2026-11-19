"""Prepare/run a corner-patch study; default S003, two domains x three meshes.

No FEMM results are simulated by --prepare-only. --run requires Windows/FEMM.
The frozen magnetic builder is wrapped, never edited. Mesh partitions inside
the core have the SAME material, group and no boundary condition.
"""
from __future__ import annotations
import argparse
import json
import math
import shutil
import statistics
import sys
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

from build_femm_model import build_lua, run_lua_script, MODEL_REVISION, MESH_PRESETS, _n
from em_model import TransformerDesign
from run_member_a_air_check import expanded_geometry, centroid_export_lua, all_case_hashes
from run_member_a_mesh_designs import ROOT, load_baseline, digest, write_csv
from run_batch import read_csv

REVISION = 'corner-patch-air-v1'
PLAN_FILE = 'data/member_a_local_mesh_plan.json'
INPUT_FILES = (
    PLAN_FILE, 'data/benchmark_conditions.json', 'data/design_samples.csv',
    'data/mesh_designs50_baseline/manifest.json', 'code/build_femm_model.py',
    'code/em_model.py', 'code/run_batch.py', 'code/run_member_a_designs.py',
    'code/run_member_a_mesh_designs.py', 'code/run_member_a_air_check.py',
    'code/analyze_designs_50.py', 'code/run_member_a_local_mesh.py',
)


def read_plan(root=ROOT):
    p = json.loads((root/PLAN_FILE).read_text(encoding='utf-8'))
    if (p['study_revision'] != REVISION or p['air_margin_factors'] != [2, 4]
            or p['local_mesh_sizes_m'] != [.001, .0005, .00025]
            or p['patch_radius_m'] != .004
            or p['probe_horizontal_offsets_m'] != [.0005, .001, .002]
            or p['probe_vertical_offset_ratio'] != .73
            or p['comparison_relative_threshold'] != .01
            or p['formal_boundary_validation_automatic'] is not False):
        raise ValueError('plan changed: declare a new study revision before changing controls')
    return p


def design_from_sample(sample):
    d = TransformerDesign(**{k: float(sample[k]) for k in ('core_w', 'window_h', 'wire_r', 'h_conv')},
                          turns=int(sample['turns']), mmf_rms=50)
    d.validate()
    return d


def corner_patches(g, radius):
    patches = []
    c = g['core']
    for wi, name in enumerate(('left_window', 'right_window')):
        w = g[name]
        if 2*radius >= min(w[2]-w[0], w[3]-w[1]):
            raise ValueError('corner patches overlap')
        for ix, x in enumerate((w[0], w[2])):
            for iy, y in enumerate((w[1], w[3])):
                if not (c[0] < x-radius and x+radius < c[2] and c[1] < y-radius and y+radius < c[3]):
                    raise ValueError('patch crosses exterior core boundary')
                sx, sy = (-1 if ix == 0 else 1), (-1 if iy == 0 else 1)
                # Core-side L patch: [-r,r]^2 minus the window quadrant u<0,v<0.
                uv = [(0, -radius), (radius, -radius), (radius, radius), (-radius, radius), (-radius, 0)]
                path = [[x+sx*u, y+sy*v] for u, v in uv]
                patches.append(dict(patch_id=f'w{wi}_x{ix}_y{iy}', x_m=x, y_m=y,
                                    sx=sx, sy=sy, radius_m=radius, path=path,
                                    label=[x+sx*radius/2, y+sy*radius/2], area_m2=3*radius**2))
    # Patches must not capture the original core label or any winding label.
    for patch in patches:
        for key, point in g['labels'].items():
            if key != 'air_outside' and in_patch(point, patch):
                raise ValueError('patch contains an existing material label: '+key)
    return patches


def in_patch(point, patch, tolerance=1e-10):
    u = (point[0]-patch['x_m'])*patch['sx']
    v = (point[1]-patch['y_m'])*patch['sy']
    r = patch['radius_m']
    return abs(u) <= r+tolerance and abs(v) <= r+tolerance and (u >= -tolerance or v >= -tolerance)


def fixed_probes(patches, plan):
    return [dict(probe_id=p['patch_id']+f'_d{d:.6f}', patch_id=p['patch_id'],
                 x_m=p['x_m']+p['sx']*d,
                 y_m=p['y_m']+p['sy']*plan['probe_vertical_offset_ratio']*d)
            for p in patches for d in plan['probe_horizontal_offsets_m']]


def segment(a, b):
    return f'add_segment({_n(a[0])}, {_n(a[1])}, {_n(b[0])}, {_n(b[1])})'


def split_window_lua(w, radius):
    # Explicitly split each original edge: do not depend on auto-splitting when
    # adding a node on an existing segment. The physical rectangle is unchanged.
    vertices = [(w[0], w[1]), (w[2], w[1]), (w[2], w[3]), (w[0], w[3])]
    lines = []
    for a, b in zip(vertices, vertices[1:]+vertices[:1]):
        length = math.dist(a, b)
        t = radius/length
        points = [a, tuple(a[k]+(b[k]-a[k])*t for k in (0, 1)),
                  tuple(b[k]-(b[k]-a[k])*t for k in (0, 1)), b]
        lines.extend(segment(x, y) for x, y in zip(points, points[1:]))
    return '\n'.join(lines)


def local_lua(d, g, case, sid, h, plan):
    lua = build_lua(d, g, case/'model.fem', case/'fem_results.csv', sid,
                    diagnostics_path=case/'diagnostics.csv', mesh_level='medium',
                    core_loss=None, export_data_dir=case/'export')
    for name in ('left_window', 'right_window'):
        original = 'add_rect('+', '.join(_n(v) for v in g[name])+')  -- '+name
        if lua.count(original) != 1:
            raise ValueError('frozen builder window anchor changed')
        lua = lua.replace(original, split_window_lua(g[name], plan['patch_radius_m']))
    controls = ['-- Identical-material L-shaped core partitions; no new physical boundary.']
    patches = corner_patches(g, plan['patch_radius_m'])
    for p in patches:
        for a, b in zip(p['path'], p['path'][1:]):
            controls.extend([segment(a, b), 'mi_clearselected()',
                             f'mi_selectsegment({_n((a[0]+b[0])/2)}, {_n((a[1]+b[1])/2)})',
                             f'mi_setsegmentprop("<None>", {_n(h)}, 0, 0, 0)', 'mi_clearselected()'])
        x, y = p['x_m'], p['y_m']
        # The two short window edges bordering this patch receive the same size.
        for a, b in (([x, y], p['path'][0]), ([x, y], p['path'][-1])):
            controls.extend([f'mi_selectsegment({_n((a[0]+b[0])/2)}, {_n((a[1]+b[1])/2)})',
                             f'mi_setsegmentprop("<None>", {_n(h)}, 0, 0, 0)', 'mi_clearselected()'])
        controls.append(f'add_block_label({_n(p["label"][0])}, {_n(p["label"][1])}, '
                        f'{json.dumps(d.core_material)}, "<None>", {_n(h)}, 1, 0)')
    anchor = '\nmi_createmesh()\n'
    if lua.count(anchor) != 1:
        raise ValueError('frozen builder meshing anchor changed')
    lua = lua.replace(anchor, '\n'+'\n'.join(controls)+anchor)
    return lua+'\n'+centroid_export_lua(case/'export/core_centroids.csv')+'\nmo_close()\n'


def prepare_case(out, sample, factor, level, plan):
    sid = sample['sample_id']
    case = out/f'margin_{factor}'/f'local_{level}'/sid
    case.mkdir(parents=True, exist_ok=True)
    d = design_from_sample(sample); g = expanded_geometry(d, factor)
    h = plan['local_mesh_sizes_m'][level]
    lua = local_lua(d, g, case, sid, h, plan)
    (case/'model.lua').write_text(lua, encoding='utf-8')
    meta = dict(sample_id=sid, design=asdict(d), summary=d.summary(), geometry=g,
                model_revision=MODEL_REVISION, mesh_level='medium', mesh_sizes_m=MESH_PRESETS['medium'],
                core_loss=None, study_revision=REVISION, air_margin_factor=factor,
                local_mesh_level=level, local_mesh_size_m=h,
                corner_patches=corner_patches(g, plan['patch_radius_m']),
                copper_result_status='legacy_formula_only_use_copper_v2_separately',
                generator_lua_sha256=digest(case/'model.lua'))
    (case/'design.json').write_text(json.dumps(meta, indent=2), encoding='utf-8')
    return case


def unique_triangle(point, triangles):
    hits = []
    x, y = point
    for eid, tri in triangles:
        if not (min(p[0] for p in tri)-2e-9 <= x <= max(p[0] for p in tri)+2e-9
                and min(p[1] for p in tri)-2e-9 <= y <= max(p[1] for p in tri)+2e-9):
            continue
        a, b, c = tri
        ux, uy = b[0]-a[0], b[1]-a[1]; vx, vy = c[0]-a[0], c[1]-a[1]
        determinant = ux*vy-uy*vx
        if abs(determinant) < 1e-22:
            raise ValueError('degenerate core triangle')
        zx, zy = x-a[0], y-a[1]
        s = (zx*vy-zy*vx)/determinant; t = (ux*zy-uy*zx)/determinant
        if min(s, t, 1-s-t) >= -1e-7:
            hits.append(eid)
    if len(hits) != 1:
        raise ValueError(f'probe needs exactly one containing core triangle: {point}, hits={len(hits)}')
    return hits[0]


def inspect_mesh(case, meta, plan):
    fields = read_csv(case/'export/core_centroids.csv')
    nodes = {int(n['id']): (float(n['x']), float(n['y'])) for n in read_csv(case/'export/mesh_nodes.csv')}
    elements = read_csv(case/'export/mesh_elements.csv')
    triangles = []
    by_id = {}
    for row in fields:
        eid = int(row['element_id']); elem = elements[eid-1]
        tri = [nodes[int(elem[n])] for n in ('n1', 'n2', 'n3')]
        centroid = [sum(p[k] for p in tri)/3 for k in (0, 1)]
        a, b, c = tri
        area = abs((b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0]))/2
        if (int(elem['group']) != 1 or area <= 0
                or not math.isclose(area, float(row['area_m2']), rel_tol=5e-5, abs_tol=3e-12)
                or any(abs(centroid[k]-float(row[('x_m', 'y_m')[k]])) > 3e-9 for k in (0, 1))):
            raise ValueError('core centroid/mesh mismatch')
        by_id[eid] = row; triangles.append((eid, tri))
    patches = meta['corner_patches']; local = []
    for p in patches:
        selected = [v for v in fields if in_patch((float(v['x_m']), float(v['y_m'])), p)]
        area = sum(float(v['area_m2']) for v in selected)
        if not selected or not math.isclose(area, p['area_m2'], rel_tol=2e-6, abs_tol=1e-11):
            raise ValueError('actual patch area/coverage differs: '+p['patch_id'])
        ids = {int(v['element_id']) for v in selected}
        edges = [math.dist(t[i], t[(i+1) % 3]) for eid, t in triangles if eid in ids for i in range(3)]
        local.append(dict(patch_id=p['patch_id'], elements=len(selected), area_m2=area,
                          median_element_area_m2=statistics.median(float(v['area_m2']) for v in selected),
                          max_element_area_m2=max(float(v['area_m2']) for v in selected),
                          max_edge_m=max(edges)))
    probes = []
    for p in fixed_probes(patches, plan):
        eid = unique_triangle((p['x_m'], p['y_m']), triangles)
        probes.append(dict(**p, element_id=eid, B_T=float(by_id[eid]['Bmag_T'])))
    return local, probes


def verify_case(case, sample, cfg, factor, level, plan):
    meta = json.loads((case/'design.json').read_text(encoding='utf-8'))
    d = design_from_sample(sample); g = expanded_geometry(d, factor)
    if (meta['study_revision'] != REVISION or meta['air_margin_factor'] != factor
            or meta['core_loss'] is not None or meta['mesh_sizes_m'] != MESH_PRESETS['medium']
            or meta['design'] != asdict(d) or meta['geometry'] != json.loads(json.dumps(g))
            or meta['local_mesh_level'] != level
            or meta['local_mesh_size_m'] != plan['local_mesh_sizes_m'][level]
            or meta['corner_patches'] != corner_patches(g, plan['patch_radius_m'])
            or meta['generator_lua_sha256'] != digest(case/'model.lua')):
        raise ValueError('case controls differ from frozen plan')
    # Reuse existing excitation and solution checks, then verify this study's
    # partition geometry and actual local cells independently.
    from run_member_a_designs import check_solved
    from run_member_a_air_check import core_field_stats
    _, stats = check_solved(case, sample, cfg)
    stats.update(core_field_stats(case/'export/core_centroids.csv', stats))
    nodes = read_csv(case/'export/mesh_nodes.csv'); elements = read_csv(case/'export/mesh_elements.csv')
    node_ids = {int(n['id']) for n in nodes}
    expected = {i for i, e in enumerate(elements, 1) if int(e['group']) == 1}
    actual = {int(e['element_id']) for e in read_csv(case/'export/core_centroids.csv')}
    if (len(nodes) != len(node_ids) or len(nodes) != stats['nodes'] or len(elements) != stats['elements']
            or expected != actual or any(int(e[n]) not in node_ids for e in elements for n in ('n1', 'n2', 'n3'))):
        raise ValueError('mesh counts/connectivity/coverage differ')
    w = g['core']; holes = (g['left_window'], g['right_window'])
    volume = ((w[2]-w[0])*(w[3]-w[1])-sum((v[2]-v[0])*(v[3]-v[1]) for v in holes))*d.stack_depth
    if not math.isclose(stats['core_volume_m3'], volume, rel_tol=2e-8, abs_tol=1e-11):
        raise ValueError('core partition changed total material volume')
    local, probes = inspect_mesh(case, meta, plan)
    peak = max(read_csv(case/'export/core_centroids.csv'), key=lambda v: float(v['Bmag_T']))
    distance = min(math.hypot(float(peak['x_m'])-p['x_m'], float(peak['y_m'])-p['y_m']) for p in meta['corner_patches'])
    tags = dict(sample_id=sample['sample_id'], air_margin_factor=factor, local_mesh_level=level,
                requested_local_mesh_m=plan['local_mesh_sizes_m'][level])
    stats.update(tags, peak_x_m=float(peak['x_m']), peak_y_m=float(peak['y_m']),
                 peak_area_m2=float(peak['area_m2']), peak_corner_distance_m=distance)
    return stats, [dict(**tags, **v) for v in local], [dict(**tags, **v) for v in probes]


def relative_difference(value, reference):
    if not all(math.isfinite(x) for x in (value, reference)) or reference <= 0 or value < 0:
        raise ValueError('relative comparison requires finite nonnegative value and positive reference')
    return abs(value-reference)/reference


def comparisons(summaries, probes, local, ids, plan):
    by = {(v['sample_id'], v['air_margin_factor'], v['local_mesh_level']): v for v in summaries}
    pb = {(v['sample_id'], v['air_margin_factor'], v['local_mesh_level'], v['probe_id']): v for v in probes}
    rows = []
    for sid in ids:
        pairs = [('domain_same_local_mesh', (sid, 2, lev), (sid, 4, lev)) for lev in range(3)]
        pairs += [('mesh_same_domain', (sid, factor, lev), (sid, factor, lev+1)) for factor in (2, 4) for lev in range(2)]
        for kind, a, b in pairs:
            errors = {key+'_relative_difference': relative_difference(float(by[a][key]), float(by[b][key]))
                      for key in ('B_max_T', 'B_rms_T')}
            names = sorted(v['probe_id'] for v in probes if (v['sample_id'], v['air_margin_factor'], v['local_mesh_level']) == a)
            pe = [relative_difference(pb[(*a, name)]['B_T'], pb[(*b, name)]['B_T']) for name in names]
            if len(names) != 24 or len(set(names)) != 24:
                raise ValueError('expected 24 fixed probes per case')
            rows.append(dict(sample_id=sid, comparison=kind, value_domain=a[1], reference_domain=b[1],
                             value_level=a[2], reference_level=b[2], **errors,
                             max_fixed_probe_relative_difference=max(pe),
                             probes_exceeding_1pct=sum(x > .01 for x in pe),
                             magnetic_pair_within_1pct=all(x <= .01 for x in errors.values()),
                             fixed_probes_all_within_1pct=all(x <= .01 for x in pe)))
    effectiveness = []
    for sid in ids:
        for factor in (2, 4):
            for patch in sorted({v['patch_id'] for v in local}):
                ordered = sorted((v for v in local if v['sample_id'] == sid and v['air_margin_factor'] == factor and v['patch_id'] == patch), key=lambda v: v['local_mesh_level'])
                effective = len(ordered) == 3 and all(a['elements'] < b['elements'] and a['median_element_area_m2'] > b['median_element_area_m2'] for a, b in zip(ordered, ordered[1:]))
                effectiveness.append(dict(sample_id=sid, air_margin_factor=factor, patch_id=patch,
                                          measured_refinement_effective=effective))
    return rows, effectiveness


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument('--prepare-only', action='store_true'); modes.add_argument('--run', action='store_true')
    modes.add_argument('--analyze', type=Path)
    parser.add_argument('--samples', help='default S003; all or comma-separated frozen sample IDs')
    parser.add_argument('--outdir', type=Path); parser.add_argument('--resume', type=Path)
    a = parser.parse_args(argv)
    if a.resume and (not a.run or a.outdir) or a.analyze and a.outdir:
        parser.error('--resume requires --run without --outdir; --analyze disallows --outdir')
    if a.run and sys.platform != 'win32':
        parser.error('FEMM solve requires Windows; use --prepare-only on this system')
    if a.run:
        try:
            import win32com.client  # noqa: F401
        except ImportError:
            parser.error('pywin32 is missing; install requirements with the same Python interpreter')
    cfg, samples, _, _ = load_baseline(); plan = read_plan()
    inputs = {name: digest(ROOT/name) for name in INPUT_FILES}
    existing = a.analyze or a.resume
    old = json.loads((existing/'run_status.json').read_text(encoding='utf-8')) if existing else None
    ids = (old['sample_ids'] if old and a.samples is None else
           cfg['sample_ids'] if a.samples == 'all' else
           a.samples.split(',') if a.samples else plan['pilot_sample_ids'])
    if not ids or len(set(ids)) != len(ids) or any(sid not in cfg['sample_ids'] for sid in ids):
        parser.error('samples must be unique frozen IDs S001 to S005')
    out = (existing or a.outdir or ROOT/'results/member_a_local_mesh_50'/datetime.now().strftime('%Y%m%d_%H%M%S_%f')).resolve()
    if old:
        if old['mode'] != 'solve' or old['study_revision'] != REVISION or old['input_sha256'] != inputs or old['sample_ids'] != ids:
            raise ValueError('resume/analyze input, plan or sample selection differs')
        for name, sha in inputs.items():
            if digest(out/'input_snapshot'/name) != sha:
                raise ValueError('run input snapshot differs: '+name)
        status = old
    else:
        out.mkdir(parents=True, exist_ok=False)
        for name in INPUT_FILES:
            p = out/'input_snapshot'/name; p.parent.mkdir(parents=True, exist_ok=True); shutil.copy2(ROOT/name, p)
        status = dict(study_revision=REVISION, mode='solve' if a.run else 'prepare_only', sample_ids=ids,
                      input_sha256=inputs, completed_cases=[], case_sha256={}, planned_cases=len(ids)*6,
                      overall='in_progress', actual_new_solves=0, formal_boundary_validated=False,
                      core_loss_calibrated=False, thermal_solved=False)
    def save():
        (out/'run_status.json').write_text(json.dumps(status, indent=2), encoding='utf-8')
    save(); print('Output:', out, flush=True)
    summary, local, probes = [], [], []
    selected = [next(s for s in samples if s['sample_id'] == sid) for sid in ids]
    case_plan = [dict(sample_id=s['sample_id'], air_margin_factor=f, local_mesh_level=lev,
                      requested_local_mesh_m=h, status='planned_not_a_result')
                 for s in selected for f in (2, 4) for lev, h in enumerate(plan['local_mesh_sizes_m'])]
    probe_plan = [dict(sample_id=s['sample_id'], **probe)
                  for s in selected
                  for probe in fixed_probes(corner_patches(expanded_geometry(design_from_sample(s), 2), plan['patch_radius_m']), plan)]
    write_csv(out/'case_plan.csv', case_plan); write_csv(out/'fixed_probe_plan.csv', probe_plan)
    try:
        for index, (s, factor, lev) in enumerate(((s, f, lev) for s in selected for f in (2, 4) for lev in range(3)), 1):
            label = f'{s["sample_id"]}/margin_{factor}/local_{lev}'
            case = out/f'margin_{factor}'/f'local_{lev}'/s['sample_id']
            print(f'[{index}/{len(ids)*6}] {label}', flush=True)
            if a.analyze or label in status['completed_cases']:
                if status['case_sha256'].get(label) != all_case_hashes(case):
                    raise ValueError('completed case changed: '+label)
            else:
                case = prepare_case(out, s, factor, lev, plan)
                if a.run:
                    required = tuple(case/name for name in ('model.ans', 'diagnostics.csv', 'fem_results.csv', 'export/core_centroids.csv', 'export/mesh_nodes.csv', 'export/mesh_elements.csv'))
                    previous = {p: p.stat().st_mtime_ns if p.exists() else None for p in required}
                    run_lua_script(case/'model.lua', expected_outputs=required)
                    if any(not p.exists() or p.stat().st_mtime_ns == previous[p] for p in required):
                        raise ValueError('FEMM did not refresh all required output files')
                    verify_case(case, s, cfg, factor, lev, plan)
                    status['case_sha256'][label] = all_case_hashes(case)
                    status['actual_new_solves'] += 1
                status['completed_cases'].append(label); save()
            if a.run or a.analyze:
                st, lo, pr = verify_case(case, s, cfg, factor, lev, plan)
                summary.append(st); local.extend(lo); probes.extend(pr)
        if a.run or a.analyze:
            compared, effectiveness = comparisons(summary, probes, local, ids, plan)
            outputs = {'local_mesh_summary.csv': summary, 'corner_mesh_actual.csv': local,
                       'fixed_probes.csv': probes, 'sensitivity_comparison.csv': compared,
                       'mesh_effectiveness.csv': effectiveness}
            for name, rows in outputs.items():
                write_csv(out/name, rows)
            status.update(overall='solved_sensitivity_reported_not_formal_validation',
                          measured_refinement_all_effective=all(v['measured_refinement_effective'] for v in effectiveness),
                          magnetic_comparisons_all_within_1pct=all(v['magnetic_pair_within_1pct'] for v in compared),
                          fixed_probe_comparisons_all_within_1pct=all(v['fixed_probes_all_within_1pct'] for v in compared),
                          output_sha256={name: digest(out/name) for name in outputs})
        else:
            status['overall'] = 'prepared_not_solved'
        status.pop('error', None); save()
        if a.run:
            print('UPLOAD THIS ZIP:', shutil.make_archive(str(out), 'zip', root_dir=out.parent, base_dir=out.name), flush=True)
    except Exception as exc:
        status.update(overall='failed', error=str(exc)); save()
        print('FAILED:', exc, '\nKeep this output folder for --resume.', file=sys.stderr)
        return 1
    print('Finished:', status['overall'], flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
