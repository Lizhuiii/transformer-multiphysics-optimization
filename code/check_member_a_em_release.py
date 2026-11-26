"""Check member A course-model source geometry and electromagnetic bookkeeping."""
import argparse
import csv
import json
import math
from pathlib import Path
import numpy as np

ROOT=Path(__file__).resolve().parents[1]


def check(directory):
    contract=json.loads((directory/'course_model_contract.json').read_text())
    if contract['physical_validation_passed'] or contract['temperature_feedback']:
        raise ValueError('Unsupported physical validation/feedback claim')
    curve=list(csv.DictReader((ROOT/'data/literature_candidates/zhang2011_m19g24_50hz/digitized_candidate.csv').open()))
    curve_B=np.array([float(r['B_peak_T']) for r in curve]);curve_p=np.array([float(r['P_total_W_kg']) for r in curve])
    polynomial=contract['loss_model']['raw_polynomial_coefficients']
    def endpoint_shape(B):
        return sum(a*B**n for a,n in zip(polynomial['coefficients'],polynomial['exponents']))
    rows=list(csv.DictReader((directory/'five_design_loss_accounting_MODEL_ESTIMATE.csv').open()))
    result=[]
    for row in rows:
        sid=row['sample_id'];interface=json.loads((directory/f'{sid}_MODEL_ESTIMATE.json').read_text())
        with np.load(directory/interface['core_field_file'],allow_pickle=False) as z:
            points,tri=z['nodes_m'],z['triangles'];xy=points[tri]
            a=xy[:,1]-xy[:,0];b=xy[:,2]-xy[:,0]
            volumes=abs(a[:,0]*b[:,1]-a[:,1]*b[:,0])*.5*contract['stack_depth_m']
            np.testing.assert_allclose(z['volume_m3'],volumes,rtol=3e-12,atol=1e-18)
            if len(np.unique(z['element_id']))!=len(tri):raise ValueError('Duplicate original element ids')
            bx,by=z['Bx_peak_T'],z['By_peak_T']
            matrices=np.stack((np.stack((bx.real,-bx.imag),axis=1),np.stack((by.real,-by.imag),axis=1)),axis=1)
            axes=np.linalg.svd(matrices,compute_uv=False)
            np.testing.assert_allclose(z['B_major_bulk_T'],axes[:,0],rtol=1e-10,atol=1e-12)
            np.testing.assert_allclose(z['B_minor_bulk_T'],axes[:,1],rtol=2e-5,atol=5e-8)
            np.testing.assert_allclose(z['B_steel_proxy_T'],axes[:,0]/contract['stacking_factor'],rtol=1e-10,atol=1e-12)
            steel=z['B_steel_proxy_T']
            if np.any(~np.isfinite(steel)) or np.any(steel<0) or np.any(steel>2.1):raise ValueError('B outside declared curve domain')
            specific=np.interp(steel,curve_B,curve_p)
            low=steel<curve_B[0];high=steel>curve_B[-1]
            specific[low]=curve_p[0]*endpoint_shape(steel[low])/endpoint_shape(curve_B[0])
            specific[high]=curve_p[-1]*endpoint_shape(steel[high])/endpoint_shape(curve_B[-1])
            np.testing.assert_allclose(z['specific_total_core_loss_W_kg'],specific,rtol=1e-10,atol=1e-12)
            np.testing.assert_allclose(z['q_core_W_m3'],z['specific_total_core_loss_W_kg']*contract['bulk_effective_mass_density_kg_m3'],rtol=1e-12)
            np.testing.assert_allclose(z['allocated_core_power_W'],z['q_core_W_m3']*volumes,rtol=3e-12,atol=1e-16)
            power=float(math.fsum(z['allocated_core_power_W']))
            if not np.all(np.isfinite(z['q_core_W_m3'])) or np.any(z['q_core_W_m3']<0):raise ValueError('Invalid spatial heat')
        source=interface['source_accounting']
        for k,v in row.items():
            if k.startswith('P_') and not math.isclose(float(v),source[k],rel_tol=1e-12,abs_tol=1e-12):raise ValueError('CSV/interface mismatch')
        copper_power=0
        for region in interface['copper_regions']:
            volume=(region['x_max_m']-region['x_min_m'])*(region['y_max_m']-region['y_min_m'])*region['depth_m']
            if not math.isclose(volume,region['region_volume_m3'],rel_tol=1e-12):raise ValueError('Copper volume mismatch')
            if not math.isclose(region['q_W_m3']*volume,region['allocated_power_W'],rel_tol=1e-12,abs_tol=1e-14):raise ValueError('Copper qV mismatch')
            copper_power+=region['allocated_power_W']
        for actual,expected in [(power,float(row['P_core_MODEL_ESTIMATE_W'])),
            (copper_power,source['P_cu_active_W']),
            (source['P_core_MODEL_ESTIMATE_W']+source['P_cu_full_W'],source['P_total_MODEL_ESTIMATE_W']),
            (source['P_mapped_2D_MODEL_ESTIMATE_W']+source['P_cu_end_unmapped_W'],source['P_total_MODEL_ESTIMATE_W'])]:
            if not math.isclose(actual,expected,rel_tol=1e-12,abs_tol=1e-12):raise ValueError('Power accounting failed')
        if source['thermal_solved'] or any(interface['eligibility'][k] for k in ('physical_validation_passed','hotspot_convergence_passed','complete_thermal_source_available','complete_training_label_available')):
            raise ValueError('Unsupported thermal or experimental claim')
        result.append(dict(sample_id=sid,core_elements=len(tri),P_core_MODEL_ESTIMATE_W=power,
            geometry_and_power_check_passed=True,ellipse_SVD_crosscheck_passed=True,
            declared_curve_and_copper_qV_check_passed=True,
            complete_thermal_label_available=False))
    if {r['sample_id'] for r in result}!={f'S{i:03}' for i in range(1,6)}:raise ValueError('Five designs required')
    return dict(status='PASS_DECLARED_COURSE_EM_MODEL_BOOKKEEPING_ONLY',checked_designs=5,cases=result,
                physical_validation_passed=False,thermal_solves_performed=0)


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--directory',type=Path,default=ROOT/'data/member_a_em_release_20261126');p.add_argument('--out',type=Path)
    args=p.parse_args();report=check(args.directory);text=json.dumps(report,indent=2)+'\n'
    if args.out:args.out.write_text(text)
    print(text)


if __name__=='__main__':main()
