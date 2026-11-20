"""Audit original S003 fields to define required iron-loss input coverage.

Produces no loss or heat labels. --run-dir is the returned six-case pilot.
"""
from pathlib import Path
import argparse,csv,json,math,re,hashlib
from run_member_a_air_check import all_case_hashes, ellipse_axes
from analyze_designs_50 import parse_phasor

ROOT=Path(__file__).resolve().parents[1]


def prepare(run):
    manifest=json.loads((ROOT/'data/local_mesh_s003_sources.json').read_text())
    cases=[]
    for label,hashes in manifest['case_sha256'].items():
        sid,domain,level=label.split('/');case=run/domain/level/sid
        if all_case_hashes(case)!=hashes:raise ValueError('original raw case hash differs: '+label)
        fem=(case/'model.fem').read_text(errors='replace')
        block=next(s for s in re.findall(r'<BeginBlock>(.*?)<EndBlock>',fem,re.S) if '"M-19 Steel"' in s)
        fill=float(re.search(r'<LamFill>\s*=\s*([^\s]+)',block).group(1))
        thickness=float(re.search(r'<d_lam>\s*=\s*([^\s]+)',block).group(1))
        with (case/'export/core_centroids.csv').open(encoding='utf-8-sig') as f:elements=list(csv.DictReader(f))
        majors=[];ratios=[];volumes=[]
        for e in elements:
            major,minor=ellipse_axes(parse_phasor(e['Bx_T']),parse_phasor(e['By_T']))
            majors.append(major);ratios.append(minor/major if major else 0);volumes.append(float(e['volume_m3']))
        total=math.fsum(volumes)
        cases.append(dict(case=label,core_elements=len(elements),core_FE_volume_m3=total,
            material_thickness_mm=thickness,actual_lamination_fill_factor=fill,
            fundamental_major_min_T=min(majors),fundamental_major_max_T=max(majors),
            maximum_ellipse_minor_major_ratio=max(ratios),
            volume_fraction_fundamental_major_above_1p7_T=math.fsum(v for v,b in zip(volumes,majors) if b>1.7)/total,
            hypothetical_major_max_divided_by_fill_T=max(majors)/fill,
            hypothetical_conversion_reviewed=False))
    return dict(status='blocked_material_loss_data_and_field_mass_conventions_not_reviewed',
        study_scope='S003 six actual pilot cases; not all five designs',cases=cases,
        source_archive_sha256=manifest['source_archive_sha256'],
        source_manifest_sha256=hashlib.sha256((ROOT/'data/local_mesh_s003_sources.json').read_bytes()).hexdigest(),
        script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        loss_labels_generated=False,core_heat_labels_generated=False,complete_temperature_labels_generated=False,
        required_next_inputs=['reviewed 50 Hz M19 0.635 mm total-loss table covering actual converted elemental B range',
            'reviewed conversion from FEMM field definition to material alternating peak induction',
            'reviewed material mass per finite-element volume and applicable field-trajectory assumptions'],
        conversion_template=dict(review_status='blocked',source_locator=None,FE_B_definition=None,
            material_B_definition='alternating_peak_T',FE_volume_definition=None,
            field_to_material_B_scale=None,material_mass_per_FE_volume_kg_m3=None,
            reviewed_max_ellipse_minor_major_ratio=None),
        note='The divided-by-fill values are coverage scenarios, not an approved physical correction. No automatic 0.98 multiplication or division is applied.')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--run-dir',required=True,type=Path)
    p.add_argument('--out',type=Path,default=ROOT/'data/core_heat_mapping_readiness_20261120.json');a=p.parse_args()
    report=prepare(a.run_dir);a.out.write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps(dict(status=report['status'],verified_cases=len(report['cases']),
        B_major_max_T=max(v['fundamental_major_max_T'] for v in report['cases']),
        hypothetical_B_divided_by_fill_max_T=max(v['hypothetical_major_max_divided_by_fill_T'] for v in report['cases']),
        core_heat_labels_generated=False),indent=2))
