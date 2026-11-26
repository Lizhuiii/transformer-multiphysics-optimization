"""Predeclared DC geometry/boundary sensitivities and controlled-power AC23.

Uses the v1 thermal assembly and geometric helper functions. The frozen v1
solver, contract, experimental table and original magnetic inputs are unchanged.
No scenario is an identified experimental geometry or a formal training label.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import time

import gmsh
import numpy as np
import pyamg
from scipy.sparse import diags
from scipy.sparse.linalg import cg
from skfem import MeshTet, FacetBasis, ElementTetP1, BilinearForm, asm
from solve_ei230va_dc16_3d import assemble_thermal, MATERIAL

ROOT = Path(__file__).resolve().parents[1]
PLAN = ROOT / 'data/reference_cases/ei230va_followup_assumed_v2/study_plan.json'
BASE = ROOT / 'data/reference_cases/ei230va_dc16_3d_assumed_v1'


def rounded_quarter_surface(rx, ry, z):
    """Offset ring profile with either major-axis orientation (millimetres)."""
    occ = gmsh.model.occ
    if ry == 0:
        return occ.addRectangle(0, 0, z, 20 + rx, 20)
    disk = occ.addDisk(20, 20, z, max(rx, ry), min(rx, ry))
    if ry > rx:
        occ.rotate([(2, disk)], 20, 20, z, 0, 0, 1, math.pi / 2)
    pieces = [(2, occ.addRectangle(0, 0, z, 20 + rx, 20)),
              (2, occ.addRectangle(0, 0, z, 20, 20 + ry)), (2, disk)]
    fused, _ = occ.fuse(pieces[:1], pieces[1:])
    if len(fused) != 1:
        raise RuntimeError('Expected one rounded face')
    return fused[0][1]


def ring_volume(outer, inner, z, height):
    occ = gmsh.model.occ
    outside = rounded_quarter_surface(*outer, z)
    inside = rounded_quarter_surface(*inner, z)
    ring, _ = occ.cut([(2, outside)], [(2, inside)])
    volumes = [item for item in occ.extrude(ring, 0, 0, height) if item[0] == 3]
    if len(volumes) != 1:
        raise RuntimeError('Expected one ring volume')
    return volumes[0]


def build_variant_mesh(max_size_mm, directory, delta1_mm, end_y_scale):
    """Conforming OpenCASCADE partitions, symmetry octant, coordinates in SI."""
    gmsh.initialize()
    gmsh.option.setNumber('General.Terminal', 0)
    gmsh.option.setNumber('General.NumThreads', 1)
    gmsh.option.setNumber('Mesh.RandomFactor', 1e-9)
    gmsh.option.setNumber('Mesh.MeshSizeMin', max_size_mm / 8)
    gmsh.option.setNumber('Mesh.MeshSizeMax', max_size_mm)
    gmsh.option.setNumber('Mesh.MeshSizeFromPoints', 0)
    gmsh.option.setNumber('Mesh.MeshSizeFromCurvature', 24)
    gmsh.option.setNumber('Mesh.MeshSizeExtendFromBoundary', 0)
    gmsh.option.setNumber('Mesh.Algorithm3D', 1)
    gmsh.model.add('EI230VA_FOLLOWUP_ASSUMED_V2')
    try:
        occ = gmsh.model.occ
        core, _ = occ.cut([(3, occ.addBox(0, 0, 0, 60, 20, 50))],
                          [(3, occ.addBox(20, 0, 0, 20, 20, 30))])
        coil = ring_volume((16.5, 15.9 * end_y_scale), (delta1_mm + 1.8, 1.8), 0, 28.2)
        side = ring_volume((delta1_mm + 1.8, 1.8), (delta1_mm, 0), 0, 28.2)
        flange = ring_volume((16.5, 15.9 * end_y_scale), (delta1_mm, 0), 28.2, 1.8)
        inner_air = (3, occ.addBox(20, 0, 0, delta1_mm, 20, 30))
        outer_air = (3, occ.addBox(36.5, 0, 0, 3.5, 20, 30))
        objects = core + [coil, side, flange, inner_air, outer_air]
        parent_materials = [1] * len(core) + [2, 3, 3, 4, 4]
        _, maps = occ.fragment(objects[:1], objects[1:])
        volume_material = {}
        for mapped, material in zip(maps, parent_materials):
            for dim, tag in mapped:
                if dim != 3:
                    continue
                if tag in volume_material and volume_material[tag] != material:
                    raise RuntimeError('Overlapping material volumes')
                volume_material[tag] = material
        occ.synchronize()
        actual_volumes = {tag for dim, tag in gmsh.model.getEntities(3)}
        if actual_volumes != set(volume_material):
            raise RuntimeError('Unassigned CAD volume')
        cad = {name: math.fsum(occ.getMass(3, tag) for tag, material in volume_material.items()
                              if MATERIAL[material] == name) * 8e-9
               for name in MATERIAL.values()}
        if not math.isclose(cad['core'], .000384, rel_tol=0, abs_tol=1e-12):
            raise RuntimeError('Core CAD volume differs from the confirmed dimensions')
        gmsh.write(str(directory / 'geometry_octant.brep'))
        # Resolve the narrow inner gap independently of the bulk mesh size.
        def size_field(dim, tag, x, y, z, lc):
            near_gap = 19.85 <= x <= 20 + delta1_mm + .15 and y <= 20.1 and z <= 30.1
            return min(max_size_mm, max_size_mm / 4 if near_gap else max_size_mm)
        gmsh.model.mesh.setSizeCallback(size_field)
        gmsh.model.mesh.generate(3)
        gmsh.model.mesh.optimize('Netgen')
        node_tags, xyz, _ = gmsh.model.mesh.getNodes()
        order = np.argsort(node_tags)
        tags = node_tags[order]
        xyz = xyz.reshape(-1, 3)[order] * 1e-3
        tetrahedra, material_ids = [], []
        for volume, material in sorted(volume_material.items()):
            types, element_tags, node_lists = gmsh.model.mesh.getElements(3, volume)
            for typ, elem, conn in zip(types, element_tags, node_lists):
                if typ != 4:
                    raise RuntimeError('Only first-order tetrahedra are supported')
                nodes = np.searchsorted(tags, np.asarray(conn).reshape(-1, 4))
                tetrahedra.append(nodes)
                material_ids.extend([material] * len(elem))
        tets = np.concatenate(tetrahedra)
        used, inverse = np.unique(tets, return_inverse=True)
        xyz = xyz[used]
        tets = inverse.reshape(-1, 4)
        return MeshTet(xyz.T, tets.T), np.asarray(material_ids), cad
    finally:
        gmsh.finalize()


def gap_end_matrix(mesh, materials, h):
    facets = mesh.boundary_facets()
    vertices = mesh.p[:, mesh.facets[:, facets]]
    symmetry = np.any(np.all(np.abs(vertices) < 1e-12, axis=1), axis=0)
    adjacent = materials[mesh.f2t[0, facets]]
    caps = facets[(~symmetry) & (adjacent == 4)]
    fb = FacetBasis(mesh, ElementTetP1(), facets=caps, intorder=2)
    @BilinearForm
    def robin(u, v, w):
        return h * u * v
    return asm(robin, fb), fb


def solve_linear(A, source):
    A = A.tocsr()
    scale_values = 1 / np.sqrt(A.diagonal())
    scale = diags(scale_values)
    scaled = (scale @ A @ scale).tocsr()
    hierarchy = pyamg.smoothed_aggregation_solver(scaled, B=(1 / scale_values)[:, None], max_coarse=30)
    y, info = cg(scaled, scale_values * source, M=hierarchy.aspreconditioner(),
                 rtol=1e-11, atol=1e-15, maxiter=2000)
    if info != 0:
        raise RuntimeError('AMG CG did not converge: ' + str(info))
    return scale_values * y


def solve_variant(case, output, plan_bytes):
    if output.exists():
        raise FileExistsError('Use a new output directory: ' + str(output))
    if not (0 < case['delta1_mm'] < 14.7 and case['end_y_scale'] > 0 and case['mesh_mm'] > 0):
        raise ValueError('Invalid geometry or mesh parameter')
    if min(case['P_coil_full_W'], case['P_core_full_W'], case['gap_end_h_W_m2K']) < 0:
        raise ValueError('Negative power or boundary conductance')
    if case['P_coil_full_W'] + case['P_core_full_W'] <= 0:
        raise ValueError('Total power must be positive')
    output.mkdir(parents=True)
    started = time.perf_counter()
    plan = json.loads(plan_bytes)
    contract_bytes = (BASE / 'geometry_contract.json').read_bytes()
    if hashlib.sha256(contract_bytes).hexdigest() != plan['base_geometry_contract_sha256']:
        raise ValueError('Frozen v1 geometry contract changed')
    contract = json.loads(contract_bytes)
    reuse = case['delta1_mm'] == .6 and case['end_y_scale'] == 1 and case['mesh_mm'] in (2., 1.25)
    provenance = {}
    if reuse:
        run = 'mesh_2p0' if case['mesh_mm'] == 2 else 'mesh_1p25_amg'
        source_path = BASE / 'raw_runs' / run / 'field.npz'
        review = json.loads((BASE / 'review_manifest.json').read_text())
        expected = next(x['sha256'] for x in review['files'] if x['path'] == source_path.relative_to(ROOT).as_posix())
        if hashlib.sha256(source_path.read_bytes()).hexdigest() != expected:
            raise ValueError('Archived source mesh hash differs')
        with np.load(source_path) as data:
            mesh = MeshTet(data['points_m'], data['tetrahedra'])
            materials = data['material_id']
        provenance = dict(reused_mesh_path=source_path.relative_to(ROOT).as_posix(), reused_mesh_file_sha256=expected)
    else:
        mesh, materials, _ = build_variant_mesh(case['mesh_mm'], output, case['delta1_mm'], case['end_y_scale'])
    print(json.dumps(dict(case=case['id'], phase='mesh_ready', nodes=int(mesh.nvertices), tets=int(mesh.nelements))), flush=True)
    basis, K, H, coil_load, solid_fb, volumes, loads, q_coil, convective = assemble_thermal(
        mesh, materials, power_octant_W=case['P_coil_full_W'] / 8)
    q_core = case['P_core_full_W'] / (8 * volumes['core'])
    core_load = q_core * loads['core']
    source = coil_load + core_load
    Hg, gap_fb = gap_end_matrix(mesh, materials, case['gap_end_h_W_m2K'])
    A = K + H + Hg
    theta = solve_linear(A, source)
    residual = float(np.max(np.abs(A @ theta - source)) / np.max(np.abs(source)))
    q_out_solid = 8 * float(np.sum(10 * solid_fb.interpolate(theta).value * solid_fb.dx))
    q_out_gap = 8 * float(np.sum(case['gap_end_h_W_m2K'] * gap_fb.interpolate(theta).value * gap_fb.dx))
    generated = 8 * float(source.sum())
    balance = 100 * abs(q_out_solid + q_out_gap - generated) / generated
    if balance > .001 or residual > 1e-6 or not np.all(np.isfinite(theta)):
        raise RuntimeError('Numerical checks failed')
    evaluate = basis.interpolator(theta)
    probes = []
    for probe in contract['probes_are_hypotheses_not_confirmed_sensor_coordinates']:
        xyz = np.asarray(probe['xyz_mm'])[:, None] * 1e-3
        cell = int(mesh.element_finder()(*xyz)[0])
        if MATERIAL[int(materials[cell])] != probe['material']:
            raise ValueError('Candidate no longer in its declared material: ' + probe['id'])
        probes.append(dict(id=probe['id'], material=probe['material'], xyz_mm=probe['xyz_mm'],
                           rise_K=float(evaluate(xyz)[0]), confirmed_thermocouple=False))
    stats = {}
    for material, name in MATERIAL.items():
        nodes = np.unique(mesh.t[:, materials == material])
        stats[name] = dict(volume_full_m3=8 * volumes[name],
            mean_rise_K=float(loads[name] @ theta / volumes[name]),
            max_nodal_rise_K=float(theta[nodes].max()))
    result = dict(case=case, status='COMPUTED_ASSUMPTION_SENSITIVITY_NOT_EXPERIMENTAL_VALIDATION',
                  plan_sha256=hashlib.sha256(plan_bytes).hexdigest(),
                  solver_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                  base_solver_sha256=hashlib.sha256((ROOT / 'code/solve_ei230va_dc16_3d.py').read_bytes()).hexdigest(),
                  nodes=int(mesh.nvertices), tetrahedra=int(mesh.nelements),
                  P_generated_full_W=generated, P_coil_integrated_full_W=8 * float(coil_load.sum()),
                  P_core_integrated_full_W=8 * float(core_load.sum()),
                  Q_out_solid_full_W=q_out_solid, Q_out_gap_cap_full_W=q_out_gap,
                  Q_out_full_W=q_out_solid + q_out_gap, energy_balance_error_percent=balance,
                  relative_linear_residual_inf=residual,
                  q_coil_W_m3=q_coil, q_core_W_m3=q_core,
                  candidate_probes=probes, material_statistics=stats,
                  gap_cap_area_full_m2=8 * float(gap_fb.dx.sum()),
                  elapsed_seconds=time.perf_counter() - started,
                  exact_sensor_coordinates_confirmed=False, independent_reproduction_validated=False,
                  eligible_as_existing_project_training_labels=False, temperature_feedback=False,
                  source_power_derived_from_EM=False, **provenance)
    np.savez_compressed(output / 'field.npz', points_m=mesh.p, tetrahedra=mesh.t,
                        material_id=materials, rise_K=theta, absolute_C=theta + 20)
    (output / 'summary.json').write_text(json.dumps(result, indent=2, allow_nan=False) + '\n')
    (output / 'study_plan.json').write_bytes(plan_bytes)
    print(json.dumps(dict(case=case['id'], balance_percent=balance,
                          coil_mean_K=stats['coil']['mean_rise_K'], core_mean_K=stats['core']['mean_rise_K'],
                          elapsed_seconds=result['elapsed_seconds'])), flush=True)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--plan', type=Path, default=PLAN)
    parser.add_argument('--case', help='One predeclared case id; default runs all')
    parser.add_argument('--outdir', type=Path, required=True)
    args = parser.parse_args()
    plan_bytes = args.plan.read_bytes()
    cases = json.loads(plan_bytes)['runs']
    if args.case:
        cases = [case for case in cases if case['id'] == args.case]
        if not cases:
            parser.error('Unknown predeclared case')
    for case in cases:
        solve_variant(case, args.outdir / case['id'], plan_bytes)


if __name__ == '__main__':
    main()
