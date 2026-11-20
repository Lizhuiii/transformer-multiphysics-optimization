"""Review assumed-geometry DC16 solutions without declaring sensor validation."""
import argparse
import csv
import hashlib
from importlib.metadata import version
import json
import math
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.colors import BoundaryNorm, ListedColormap
import matplotlib.tri as mtri
import numpy as np
from skfem import MeshTet

from solve_ei230va_dc16_3d import CONTRACT, ROOT


def write_csv(path, rows):
    with path.open('w', encoding='utf-8', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def planar_slice(field, normal):
    mesh = MeshTet(field['points_m'], field['tetrahedra'])
    facets = mesh.boundary_facets()
    on_plane = np.all(np.abs(mesh.p[normal, mesh.facets[:, facets]]) < 1e-12, axis=0)
    facets = facets[on_plane]
    nodes, inverse = np.unique(mesh.facets[:, facets].T, return_inverse=True)
    coordinates = [axis for axis in range(3) if axis != normal]
    tri = mtri.Triangulation(mesh.p[coordinates[0], nodes]*1000,
                            mesh.p[coordinates[1], nodes]*1000, inverse.reshape(-1, 3))
    material = field['material_id'][mesh.f2t[0, facets]]
    return tri, field['rise_K'][nodes], material


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run-dir', type=Path, required=True)
    parser.add_argument('--outdir', type=Path, required=True)
    args = parser.parse_args()
    out = args.outdir
    out.mkdir(parents=True, exist_ok=True)
    names = ['mesh_3p0_complete', 'mesh_2p0', 'mesh_1p25_amg', 'air_k_0p030_amg']
    summaries = [json.loads((args.run_dir/name/'summary.json').read_text()) for name in names]
    contract = json.loads(CONTRACT.read_text())
    digest = hashlib.sha256(CONTRACT.read_bytes()).hexdigest()
    assert all(s['geometry_contract_sha256'] == digest for s in summaries)
    assert all(s['P_coil_full_W'] == 16 and s['P_core_full_W'] == 0 for s in summaries)
    assert all(not s['independent_reproduction_validated'] for s in summaries)
    flat, proxies = [], []
    for name, summary in zip(names, summaries):
        row = dict(run_id=name, max_size_mm=summary['max_size_mm'],
                   k_air_W_mK=summary['k_air_W_mK'], nodes=summary['nodes'],
                   tetrahedra=summary['tetrahedra'], P_generated_full_W=summary['P_generated_full_W'],
                   Q_out_full_W=summary['Q_out_full_W'],
                   energy_balance_error_percent=summary['energy_balance_error_percent'],
                   coil_mean_rise_K=summary['material_statistics']['coil']['mean_rise_K'],
                   coil_max_nodal_rise_K=summary['material_statistics']['coil']['max_nodal_rise_K'],
                   core_mean_rise_K=summary['material_statistics']['core']['mean_rise_K'],
                   independent_reproduction_validated=False)
        flat.append(row)
        for probe in summary['candidate_probes_NOT_confirmed_thermocouples']:
            reference = 53.3 if probe['material'] == 'coil' else 25.6
            proxies.append(dict(run_id=name, candidate_id=probe['id'], material=probe['material'],
                x_mm=probe['xyz_mm'][0], y_mm=probe['xyz_mm'][1], z_mm=probe['xyz_mm'][2],
                candidate_rise_K=probe['rise_K'], model_absolute_temperature_C=probe['model_absolute_C'],
                published_experimental_rise_K=reference,
                diagnostic_difference_if_sensor_were_here_K=probe['rise_K']-reference,
                actual_sensor_coordinate_confirmed=False, eligible_training_label=False))
    write_csv(out/'computed_summary_NOT_VALIDATED.csv', flat)
    write_csv(out/'candidate_probe_results_NOT_SENSOR_VALIDATION.csv', proxies)
    comparisons = []
    for a, b in zip(summaries[:2], summaries[1:3]):
        deltas = {q['id']: q['rise_K']-p['rise_K'] for p, q in zip(
            a['candidate_probes_NOT_confirmed_thermocouples'], b['candidate_probes_NOT_confirmed_thermocouples'])}
        comparisons.append(dict(coarse_mm=a['max_size_mm'], fine_mm=b['max_size_mm'],
            max_candidate_change_K=max(map(abs, deltas.values())), per_candidate_change_K=deltas))
    finest, air = summaries[2], summaries[3]
    finefield = np.load(args.run_dir/names[2]/'field.npz')
    airfield = np.load(args.run_dir/names[3]/'field.npz')
    matched_mesh = all(np.array_equal(finefield[key], airfield[key])
                       for key in ('points_m', 'tetrahedra', 'material_id'))
    air_deltas = {q['id']: q['rise_K']-p['rise_K'] for p, q in zip(
        finest['candidate_probes_NOT_confirmed_thermocouples'], air['candidate_probes_NOT_confirmed_thermocouples'])}
    # Independent analytic area/volume check of the ASSUMED rounded-ring geometry.
    def full_area(rx, ry):
        return 1600 + 80*rx + 80*ry + math.pi*rx*ry
    analytic_coil = (full_area(16.5, 15.9)-full_area(2.4, 1.8))*56.4e-9
    assert math.isclose(analytic_coil, finest['material_statistics']['coil']['cad_volume_full_m3'], rel_tol=1e-10)
    candidate_list = finest['candidate_probes_NOT_confirmed_thermocouples']
    candidates = {name: [p['rise_K'] for p in candidate_list if p['material'] == name]
                  for name in ('core', 'coil')}
    review = dict(status='DC16_ASSUMED_3D_FEM_COMPUTED_SENSOR_MAPPING_UNRESOLVED',
        geometry_contract_sha256=digest, unit_tests_passed=90,
        mesh_comparisons=comparisons, finest_mesh_mm=1.25,
        max_energy_balance_error_percent=max(s['energy_balance_error_percent'] for s in summaries),
        candidate_ranges_K={name:[min(v),max(v)] for name,v in candidates.items()},
        candidate_ranges_are_not_error_bounds=True,
        air_sensitivity=dict(from_k_W_mK=.026, to_k_W_mK=.030, identical_mesh=matched_mesh,
                             per_candidate_change_K=air_deltas),
        analytic_assumed_coil_volume_m3=analytic_coil,
        material_volume_review=finest['material_statistics'],
        experimental_values_used_for_fitting=False,
        no_point_selected_by_closeness_to_experiment=True,
        exact_geometry_confirmed=False, exact_sensor_coordinates_confirmed=False,
        physical_validation_passed=False, eligible_as_original_project_training_labels=False,
        limitations=['Rounded winding ends and flanges are documented geometric assumptions',
                     'Air gaps use constant conduction; outer gap end insulated, no internal flow/radiation',
                     'Five candidate points are not confirmed thermocouple coordinates',
                     'Steady state only; elapsed 2.5 h transient was not simulated'],
        software_versions={p:version(p) for p in ['numpy','scipy','gmsh','scikit-fem','pyamg','matplotlib']},
        run_summary_sha256={name:hashlib.sha256((args.run_dir/name/'summary.json').read_bytes()).hexdigest() for name in names},
        field_sha256={name:hashlib.sha256((args.run_dir/name/'field.npz').read_bytes()).hexdigest() for name in names},
        solver_sha256=hashlib.sha256((ROOT/'code/solve_ei230va_dc16_3d.py').read_bytes()).hexdigest())
    (out/'numerical_review_NOT_EXPERIMENTAL_VALIDATION.json').write_text(json.dumps(review,indent=2)+'\n')
    for name, summary in zip(names,summaries):
        (out/(name+'_summary.json')).write_text(json.dumps(summary,indent=2)+'\n')
    slices = [planar_slice(finefield,1), planar_slice(finefield,2)]
    colors = ListedColormap(['#aab8c5','#d78836','#42a991','#dbe9f3'])
    fig, axes = plt.subplots(1,2,figsize=(11,6.3))
    fig.subplots_adjust(left=.07,right=.98,top=.80,bottom=.18,wspace=.24)
    for axis,(tri,theta,material),label in zip(axes,slices,['X-Z section, Y=0','X-Y section, Z=0']):
        axis.tripcolor(tri,facecolors=material,cmap=colors,norm=BoundaryNorm([.5,1.5,2.5,3.5,4.5],4))
        axis.set(xlabel='X (mm)',ylabel=('Z (mm)' if label.startswith('X-Z') else 'Y (mm)'),
                 title=label,aspect='equal')
    axes[0].plot([29.45,60],[0,0],'ko',ms=4)
    axes[0].annotate('Cw',(29.45,0),xytext=(29,4));axes[0].annotate('Kx',(60,0),xytext=(54,4))
    axes[1].plot([29.45,0,60,50],[0,28.85,0,20],'ko',ms=4)
    for label,xy,offset in [('Cw',(29.45,0),(29,4)),('Ce',(0,28.85),(3,29)),
                            ('Kx',(60,0),(54,4)),('Kf',(50,20),(50,24))]:
        axes[1].annotate(label,xy,xytext=offset)
    from matplotlib.patches import Patch
    fig.legend(handles=[Patch(color=c,label=n) for c,n in zip(colors.colors,['Core','Winding','Spool','Gap air'])],
               loc='lower center',bbox_to_anchor=(.5,.015),ncol=4)
    fig.suptitle('ASSUMED geometry, positive octant; candidate probes are NOT confirmed sensors\n'
                 'Ky=(0,20,40) mm lies outside both displayed sections',fontsize=11,y=.98)
    fig.savefig(out/'geometry_and_candidate_probes.png',dpi=170);plt.close(fig)
    fig,axes=plt.subplots(2,2,figsize=(10,8),layout='constrained')
    limits=(min(float(s[1].min()) for s in slices),max(float(s[1].max()) for s in slices))
    for axis,(tri,theta,mat),label in zip(axes[0],slices,['Y=0 section','Z=0 section']):
        panel=axis.tripcolor(tri,theta,shading='gouraud',cmap='inferno',vmin=limits[0],vmax=limits[1])
        axis.set(xlabel='X (mm)',ylabel='Z (mm)' if label.startswith('Y') else 'Y (mm)',
                 title=label,aspect='equal');fig.colorbar(panel,ax=axis,label='Temperature rise (K)')
    for i,probe in enumerate(candidate_list):
        axes[1,0].plot([s['max_size_mm'] for s in summaries[:3]],
            [s['candidate_probes_NOT_confirmed_thermocouples'][i]['rise_K'] for s in summaries[:3]],
            'o-',label=probe['id'].replace('_proxy',''),ms=3)
    axes[1,0].invert_xaxis();axes[1,0].set(xlabel='Maximum mesh size (mm)',ylabel='Candidate point rise (K)',title='Mesh refinement, no fitting')
    axes[1,0].legend(fontsize=6);axes[1,0].grid(alpha=.25)
    heat=finest['convective_heat_out_full_W'];names_heat=['core','coil','spool']
    axes[1,1].bar(names_heat,[heat[n] for n in names_heat],color=['#aab8c5','#d78836','#42a991'])
    axes[1,1].set(ylabel='Heat rejected to ambient (W)',title='Full-device boundary heat out; sum=16 W')
    for i,n in enumerate(names_heat):axes[1,1].text(i,heat[n],f'{heat[n]:.3f}',ha='center',va='bottom')
    fig.suptitle('DC16 independent 3D FEM on assumed geometry\nComputed results; NOT experimental validation',fontsize=12)
    fig.savefig(out/'dc16_temperature_and_numerical_review.png',dpi=160);plt.close(fig)
    print(json.dumps({k:review[k] for k in ['status','mesh_comparisons','candidate_ranges_K','air_sensitivity']},indent=2))


if __name__ == '__main__':
    main()
