"""Independent 3D P1 thermal FEM on explicitly assumed reference geometry.

This is NOT the author's CAD, an exact sensor reconstruction, or a validated
replacement for the project's original electromagnetic/thermal models.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import time

import gmsh
import numpy as np
from scipy.sparse import csr_matrix, diags
from scipy.sparse.linalg import cg, spsolve
from skfem import Basis, BilinearForm, FacetBasis, ElementTetP1, LinearForm, MeshTet, asm

ROOT = Path(__file__).resolve().parents[1]
CONTRACT = ROOT / 'data/reference_cases/ei230va_dc16_3d_assumed_v1/geometry_contract.json'
MATERIAL = {1: 'core', 2: 'coil', 3: 'spool', 4: 'air_gap'}


def rounded_quarter_surface(rx, ry, z):
    """Positive quadrant of a rounded rectangle offset from a 40x40 square."""
    occ = gmsh.model.occ
    if ry == 0:
        return occ.addRectangle(0, 0, z, 20 + rx, 20)
    shapes = [(2, occ.addRectangle(0, 0, z, 20 + rx, 20)),
              (2, occ.addRectangle(0, 0, z, 20, 20 + ry)),
              (2, occ.addDisk(20, 20, z, rx, ry))]
    out, _ = occ.fuse(shapes[:1], shapes[1:])
    if len(out) != 1 or out[0][0] != 2:
        raise RuntimeError('Rounded cross-section is not one connected face')
    return out[0][1]


def ring_volume(outer, inner, z, height):
    occ = gmsh.model.occ
    outside = rounded_quarter_surface(*outer, z)
    inside = rounded_quarter_surface(*inner, z)
    ring, _ = occ.cut([(2, outside)], [(2, inside)])
    extruded = occ.extrude(ring, 0, 0, height)
    volumes = [item for item in extruded if item[0] == 3]
    if len(volumes) != 1:
        raise RuntimeError('Expected one ring volume')
    return volumes[0]


def build_mesh(max_size_mm, directory):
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
    gmsh.model.add('EI230VA_DC16_ASSUMED_1_8')
    try:
        occ = gmsh.model.occ
        core, _ = occ.cut([(3, occ.addBox(0, 0, 0, 60, 20, 50))],
                          [(3, occ.addBox(20, 0, 0, 20, 20, 30))])
        coil = ring_volume((16.5, 15.9), (2.4, 1.8), 0, 28.2)
        side = ring_volume((2.4, 1.8), (.6, 0), 0, 28.2)
        flange = ring_volume((16.5, 15.9), (.6, 0), 28.2, 1.8)
        inner_air = (3, occ.addBox(20, 0, 0, .6, 20, 30))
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
            near_gap = 19.85 <= x <= 20.75 and y <= 20.1 and z <= 30.1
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


def assemble_thermal(mesh, materials, k_air=.026, power_octant_W=2.0, h=10.0):
    basis = Basis(mesh, ElementTetP1(), intorder=2)
    K = csr_matrix((basis.N, basis.N))
    conductivities = {1: (44.5, 2.5, 44.5), 2: (4, 4, 4),
                      3: (.06, .06, .06), 4: (k_air, k_air, k_air)}
    volume = {}
    volume_loads = {}
    @LinearForm
    def one(v, w):
        return v
    for material, name in MATERIAL.items():
        sub = basis.with_elements(np.flatnonzero(materials == material))
        k = conductivities[material]
        @BilinearForm
        def conduction(u, v, w):
            return sum(k[j] * u.grad[j] * v.grad[j] for j in range(3))
        K = K + asm(conduction, sub)
        volume_loads[name] = asm(one, sub)
        volume[name] = float(np.sum(sub.dx))
    facets = mesh.boundary_facets()
    vertices = mesh.p[:, mesh.facets[:, facets]]
    symmetry = np.any(np.all(np.abs(vertices) < 1e-12, axis=1), axis=0)
    adjacent_materials = materials[mesh.f2t[0, facets]]
    convective = facets[(~symmetry) & (adjacent_materials != 4)]
    @BilinearForm
    def convection(u, v, w):
        return h * u * v
    fb = FacetBasis(mesh, ElementTetP1(), facets=convective, intorder=2)
    H = asm(convection, fb)
    q = power_octant_W / volume['coil']
    load = q * volume_loads['coil']
    return basis, K, H, load, fb, volume, volume_loads, q, convective


def solve_case(max_size_mm, directory, k_air=.026, linear_solver='direct'):
    if directory.exists():
        raise FileExistsError('Use a new output directory: ' + str(directory))
    directory.mkdir(parents=True)
    started = time.perf_counter()
    contract_bytes = CONTRACT.read_bytes()
    contract = json.loads(contract_bytes)
    mesh, materials, cad = build_mesh(max_size_mm, directory)
    print(json.dumps(dict(phase='mesh_complete', nodes=int(mesh.nvertices),
                          tetrahedra=int(mesh.nelements))), flush=True)
    np.savez_compressed(directory/'mesh.npz', points_m=mesh.p, tetrahedra=mesh.t,
                        material_id=materials)
    basis, K, H, load, fb, volumes, volume_loads, q, convective = assemble_thermal(mesh, materials, k_air)
    A = (K + H).tocsc()
    iteration_count = 0
    print(json.dumps(dict(phase='linear_solve', solver=linear_solver)), flush=True)
    if linear_solver == 'direct':
        theta = spsolve(A, load, permc_spec='MMD_AT_PLUS_A')
    elif linear_solver == 'amg':
        import pyamg
        inverse_sqrt = 1 / np.sqrt(A.diagonal())
        scale = diags(inverse_sqrt)
        scaled = (scale @ A @ scale).tocsr()
        # The physical constant-temperature mode maps to sqrt(diag(A)).
        candidate = (1 / inverse_sqrt)[:, None]
        hierarchy = pyamg.smoothed_aggregation_solver(scaled, B=candidate, max_coarse=30)
        def count_iteration(x):
            nonlocal iteration_count
            iteration_count += 1
        y, info = cg(scaled, inverse_sqrt*load, M=hierarchy.aspreconditioner(),
                     rtol=1e-11, atol=1e-15, maxiter=2000, callback=count_iteration)
        if info != 0:
            raise RuntimeError('AMG-preconditioned CG did not converge: ' + str(info))
        theta = inverse_sqrt*y
    else:
        raise ValueError('Unknown linear solver')
    if not np.all(np.isfinite(theta)):
        raise RuntimeError('Non-finite temperature solution')
    # Independent quadrature of the Robin heat flux, not a reused source total.
    face_theta = fb.interpolate(theta).value
    q_out_octant = float(np.sum(10.0 * face_theta * fb.dx))
    q_generated_octant = float(np.sum(load))
    balance = 100 * abs(q_generated_octant - q_out_octant) / q_generated_octant
    relative_residual = float(np.max(np.abs(A @ theta - load)) / np.max(np.abs(load)))
    if balance > .001 or relative_residual > 1e-6:
        raise RuntimeError('Numerical balance/residual did not pass')
    evaluate = basis.interpolator(theta)
    proxies = []
    for probe in contract['probes_are_hypotheses_not_confirmed_sensor_coordinates']:
        xyz = np.asarray(probe['xyz_mm'], dtype=float)[:, None] * 1e-3
        value = float(evaluate(xyz)[0])
        material_id = next(k for k, name in MATERIAL.items() if name == probe['material'])
        cell = int(mesh.element_finder()(*xyz)[0])
        if int(materials[cell]) != material_id:
            raise RuntimeError('Candidate probe is outside its declared material: ' + probe['id'])
        # A point may lie on an interface/symmetry face; all adjacent node limits
        # are continuous. The listed candidate locations lie within their solids.
        proxies.append(dict(id=probe['id'], material=probe['material'], xyz_mm=probe['xyz_mm'],
                            rise_K=value, model_absolute_C=20 + value,
                            actual_experimental_sensor_coordinate_confirmed=False))
    material_statistics = {}
    for material, name in MATERIAL.items():
        nodes = np.unique(mesh.t[:, materials == material])
        material_statistics[name] = dict(volume_full_m3=8 * volumes[name],
            cad_volume_full_m3=cad[name], mean_rise_K=float(volume_loads[name] @ theta / volumes[name]),
            min_nodal_rise_K=float(theta[nodes].min()), max_nodal_rise_K=float(theta[nodes].max()))
    heat_out = {}
    for material, name in MATERIAL.items():
        selected = convective[materials[mesh.f2t[0, convective]] == material]
        if not len(selected):
            heat_out[name] = 0.0
            continue
        mf = FacetBasis(mesh, ElementTetP1(), facets=selected, intorder=2)
        heat_out[name] = 8 * float(np.sum(10 * mf.interpolate(theta).value * mf.dx))
    summary = dict(status='COMPUTED_ASSUMED_3D_GEOMETRY_NOT_EXPERIMENTALLY_VALIDATED',
        method='Conforming 3D linear tetrahedral FEM, Gmsh + scikit-fem + SciPy',
        geometry_contract_sha256=hashlib.sha256(contract_bytes).hexdigest(),
        max_size_mm=max_size_mm, k_air_W_mK=k_air,
        linear_solver=linear_solver, linear_iterations=iteration_count,
        nodes=int(mesh.nvertices), tetrahedra=int(mesh.nelements), symmetry_factor=8,
        P_coil_full_W=16.0, P_core_full_W=0.0,
        P_generated_full_W=8*q_generated_octant, Q_out_full_W=8*q_out_octant,
        energy_balance_error_percent=balance, relative_linear_residual_inf=relative_residual,
        q_coil_W_m3=q, material_statistics=material_statistics,
        convective_heat_out_full_W=heat_out, candidate_probes_NOT_confirmed_thermocouples=proxies,
        elapsed_seconds=time.perf_counter()-started,
        geometry_is_exact_paper_CAD=False, independent_reproduction_validated=False,
        eligible_as_existing_project_training_labels=False,
        experimental_temperatures_used_for_parameter_fitting=False,
        temperature_feedback=False, transient_2p5h_simulated=False)
    np.savez_compressed(directory/'field.npz', points_m=mesh.p, tetrahedra=mesh.t,
                        material_id=materials, rise_K=theta, absolute_C=theta+20)
    (directory/'summary.json').write_text(json.dumps(summary, indent=2, allow_nan=False)+'\n')
    (directory/'geometry_contract.json').write_bytes(contract_bytes)
    print(json.dumps({k:summary[k] for k in ('status','max_size_mm','k_air_W_mK','nodes','tetrahedra',
        'Q_out_full_W','energy_balance_error_percent','elapsed_seconds')}), flush=True)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mesh-mm', type=float, default=3.0)
    parser.add_argument('--k-air', type=float, default=.026)
    parser.add_argument('--linear-solver', choices=['direct', 'amg'], default='direct')
    parser.add_argument('--outdir', type=Path, required=True)
    args = parser.parse_args()
    if args.mesh_mm <= 0 or args.k_air <= 0:
        parser.error('Mesh size and air conductivity must be positive')
    solve_case(args.mesh_mm, args.outdir, args.k_air, args.linear_solver)


if __name__ == '__main__':
    main()
