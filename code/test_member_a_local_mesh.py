"""Offline invariants and synthetic mesh tests; no FEMM solve is claimed."""
import copy
import json
import math
import tempfile
import unittest
from pathlib import Path

from run_member_a_local_mesh import (ROOT, read_plan, corner_patches, fixed_probes,
    design_from_sample, expanded_geometry, local_lua, inspect_mesh, comparisons,
    relative_difference, unique_triangle, prepare_case, in_patch, write_csv)
from run_member_a_mesh_designs import load_baseline


class LocalMeshTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plan = read_plan()
        cls.cfg, cls.samples, _, _ = load_baseline()

    def test_patch_geometry_preserves_physical_domains_and_probe_positions(self):
        for sample in self.samples:
            d = design_from_sample(sample)
            a, b = (expanded_geometry(d, f) for f in (2, 4))
            for key in ('core', 'left_window', 'right_window', 'winding_regions'):
                self.assertEqual(a[key], b[key])
            patches = corner_patches(a, self.plan['patch_radius_m'])
            self.assertEqual(len(patches), 8)
            self.assertEqual(patches, corner_patches(b, self.plan['patch_radius_m']))
            probes = fixed_probes(patches, self.plan)
            self.assertEqual(len(probes), 24)
            self.assertEqual(len({p['probe_id'] for p in probes}), 24)
            for probe in probes:
                hits = [p for p in patches if in_patch((probe['x_m'], probe['y_m']), p)]
                self.assertEqual(len(hits), 1)

    def test_generation_material_and_excitation_are_preserved(self):
        with tempfile.TemporaryDirectory() as temp:
            for s in self.samples:
                for factor in (2, 4):
                    for level in range(3):
                        case = prepare_case(Path(temp), s, factor, level, self.plan)
                        lua = (case/'model.lua').read_text()
                        meta = json.loads((case/'design.json').read_text())
                        self.assertEqual(meta['design']['mmf_rms'], 50)
                        self.assertEqual(meta['design']['secondary_current_ratio'], 0)
                        self.assertEqual(lua.count('"M-19 Steel", "<None>"'), 9)
                        self.assertEqual(lua.count('mi_setsegmentprop("<None>"'), 48)
                        self.assertEqual(lua.count('mi_setsegmentprop("A0"'), 1)
                        self.assertIn('mi_addcircprop("secondary_left", 0, 1)', lua)
                        self.assertIn('mi_setblockprop(material, 0, mesh_size', lua)
                        self.assertLess(lua.index('-- Identical-material'), lua.index('mi_createmesh()'))
                        self.assertFalse((case/'model.ans').exists())
                        self.assertFalse((case/'fem_results.csv').exists())

    def test_changed_plan_rejected_before_generating_data(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); (root/'data').mkdir()
            plan = copy.deepcopy(self.plan); plan['local_mesh_sizes_m'][2] = .0003
            (root/'data/member_a_local_mesh_plan.json').write_text(json.dumps(plan))
            with self.assertRaisesRegex(ValueError, 'plan changed'):
                read_plan(root)

    def test_probe_ambiguity_and_bad_relative_comparisons_rejected(self):
        with self.assertRaisesRegex(ValueError, 'exactly one'):
            unique_triangle((0, 0), [(1, [(0, 0), (1, 0), (0, 1)]), (2, [(0, 0), (-1, 0), (0, -1)])])
        for value, ref in ((1, 0), (1, float('nan')), (float('inf'), 1)):
            with self.assertRaises(ValueError): relative_difference(value, ref)
        self.assertAlmostEqual(relative_difference(1.02, 1), .02)

    def synthetic_mesh(self, case, patches, h, value=1):
        nodes = []; elements = []; fields = []; lookup = {}
        def node(x, y):
            key = (round(x, 12), round(y, 12))
            if key not in lookup:
                lookup[key] = len(nodes)+1; nodes.append(dict(id=len(nodes)+1, x=x, y=y))
            return lookup[key]
        for p in patches:
            r = p['radius_m']; n = round(r/h)
            for i in range(-n, n):
                for j in range(-n, n):
                    if i < 0 and j < 0: continue
                    uv = [(i*h, j*h), ((i+1)*h, j*h), ((i+1)*h, (j+1)*h), (i*h, (j+1)*h)]
                    xy = [(p['x_m']+p['sx']*u, p['y_m']+p['sy']*v) for u, v in uv]
                    for indices in ((0, 1, 2), (0, 2, 3)):
                        tri = [xy[k] for k in indices]; ids = [node(*v) for v in tri]
                        elements.append(dict(n1=ids[0], n2=ids[1], n3=ids[2], group=1))
                        fields.append(dict(element_id=len(elements), x_m=sum(v[0] for v in tri)/3,
                                           y_m=sum(v[1] for v in tri)/3, area_m2=h*h/2,
                                           volume_m3=.12*h*h/2, Bx_T=value, By_T=0, Bmag_T=value))
        (case/'export').mkdir(parents=True)
        for name, rows in [('mesh_nodes.csv', nodes), ('mesh_elements.csv', elements), ('core_centroids.csv', fields)]:
            write_csv(case/'export'/name, rows)

    def test_actual_area_and_probe_extraction_on_independent_synthetic_mesh(self):
        d = design_from_sample(self.samples[2]); patches = corner_patches(expanded_geometry(d, 2), .004)
        summaries = []; all_local = []; all_probes = []
        with tempfile.TemporaryDirectory() as temp:
            for factor in (2, 4):
                for level, h in enumerate(self.plan['local_mesh_sizes_m']):
                    case = Path(temp)/str(factor)/str(level)
                    # Independent, nonaligned grids: requested FEMM sizes must
                    # not be mistaken for actual triangle sizes.
                    actual_h = .004/(7, 13, 23)[level]
                    self.synthetic_mesh(case, patches, actual_h, value=1+.001*(2-level))
                    local, probes = inspect_mesh(case, dict(corner_patches=patches), self.plan)
                    self.assertEqual(len(local), 8); self.assertEqual(len(probes), 24)
                    self.assertAlmostEqual(sum(v['area_m2'] for v in local), 8*3*.004**2)
                    tags = dict(sample_id='S003', air_margin_factor=factor, local_mesh_level=level)
                    all_local.extend(dict(**tags, **v) for v in local)
                    all_probes.extend(dict(**tags, **v) for v in probes)
                    summaries.append(dict(**tags, B_max_T=1+.001*(2-level), B_rms_T=1))
            rows, effectiveness = comparisons(summaries, all_probes, all_local, ['S003'], self.plan)
            self.assertEqual(len(rows), 7); self.assertEqual(len(effectiveness), 16)
            self.assertTrue(all(v['magnetic_pair_within_1pct'] for v in rows))
            self.assertTrue(all(v['measured_refinement_effective'] for v in effectiveness))
            summaries[-1]['B_max_T'] = 1.1
            changed, _ = comparisons(summaries, all_probes, all_local, ['S003'], self.plan)
            self.assertTrue(any(not v['magnetic_pair_within_1pct'] for v in changed))
            # Corrupt an exported cell area: the geometry audit must reject it.
            p = case/'export/core_centroids.csv'; text = p.read_text(encoding='utf-8-sig')
            lines = text.splitlines(); columns = lines[1].split(','); columns[3] = '99'
            lines[1] = ','.join(columns); p.write_text('\n'.join(lines))
            with self.assertRaisesRegex(ValueError, 'centroid/mesh'):
                inspect_mesh(case, dict(corner_patches=patches), self.plan)


if __name__ == '__main__': unittest.main()
