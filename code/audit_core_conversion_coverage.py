"""Check conditional lamination conversion and actual field coverage, no labels."""
import argparse
import csv
import hashlib
import json
import math
import re
from pathlib import Path
import numpy as np
from run_member_a_air_check import all_case_hashes, ellipse_axes
from analyze_designs_50 import parse_phasor

ROOT = Path(__file__).resolve().parents[1]


def audit(run):
    source = ROOT/'data/local_mesh_s003_sources.json'
    manifest = json.loads(source.read_text())
    cases = []
    for label, expected in manifest['case_sha256'].items():
        sid, domain, level = label.split('/')
        case = run/domain/level/sid
        if all_case_hashes(case) != expected:
            raise ValueError('Source files changed: '+label)
        fem = (case/'model.fem').read_text(errors='replace')
        block = next(v for v in re.findall(r'<BeginBlock>(.*?)<EndBlock>', fem, re.S)
                     if '"M-19 Steel"' in v)
        get = lambda name: float(re.search('<'+name+r'>\s*=\s*([^\s]+)', block).group(1))
        fill, thickness, lamtype = get('LamFill'), get('d_lam'), get('LamType')
        if not (lamtype == 0 and thickness > 0 and 0 < fill <= 1):
            raise ValueError('Unsupported lamination orientation or fill')
        with (case/'export/core_centroids.csv').open(encoding='utf-8-sig') as f:
            rows = list(csv.DictReader(f))
        v = np.array([float(e['volume_m3']) for e in rows])
        area = np.array([float(e['area_m2']) for e in rows])
        if not np.allclose(v, area*.12, rtol=1e-8, atol=1e-15):
            raise ValueError('Volumes are not bulk area times stack depth')
        bx = np.array([parse_phasor(e['Bx_T']) for e in rows])
        by = np.array([parse_phasor(e['By_T']) for e in rows])
        matrix = np.stack((np.stack((bx.real, -bx.imag), axis=1),
                           np.stack((by.real, -by.imag), axis=1)), axis=1)
        axes = np.linalg.svd(matrix, compute_uv=False)
        analytic = np.array([ellipse_axes(x,y) for x,y in zip(bx,by)])
        difference = float(np.max(abs(axes[:, 0]-analytic[:, 0])))
        if difference > 2e-12:
            raise ValueError('Independent SVD disagrees with ellipse major')
        # FE bulk B to thickness-averaged induction in steel: conditional
        # in-plane equivalent model, neglecting flux in interlaminar insulation.
        material_B = axes[:, 0]/fill
        volume = math.fsum(v)
        fraction = lambda mask: math.fsum(v[mask])/volume
        ratio = np.divide(axes[:, 1], axes[:, 0], out=np.zeros(len(v)), where=axes[:, 0]>0)
        cases.append(dict(case=label, elements=len(rows), fill_factor=fill,
                          thickness_mm=thickness, LamType=int(lamtype),
                          bulk_volume_m3=volume,
                          major_SVD_max_difference_T=difference,
                          bulk_major_min_T=float(axes[:,0].min()),
                          bulk_major_max_T=float(axes[:,0].max()),
                          conditional_steel_B_min_T=float(material_B.min()),
                          conditional_steel_B_max_T=float(material_B.max()),
                          volume_fraction_steel_B_lt_0p1=fraction(material_B<.1),
                          volume_fraction_steel_B_lt_0p2=fraction(material_B<.2),
                          volume_fraction_steel_B_gt_1p5=fraction(material_B>1.5),
                          volume_fraction_steel_B_gt_1p8=fraction(material_B>1.8),
                          volume_fraction_steel_B_in_0p2_to_1p5=fraction((material_B>=.2)&(material_B<=1.5)),
                          ellipse_minor_major_max=float(ratio.max()),
                          volume_fraction_ellipse_ratio_gt_0p01=fraction(ratio>.01)))
    return dict(
        status='conditional_conversion_convention_checked_loss_table_incomplete',
        source_manifest_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
        source_archive_sha256=manifest['source_archive_sha256'],
        script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        scope='S003 six cases only; not all five designs', cases=cases,
        conversion=dict(
            FE_B_definition='Peak complex fundamental, no extra sqrt(2)',
            vector_peak_definition='Largest singular value of [Re(B), -Im(B)]',
            volume_definition='Bulk core FE area times 0.12 m stack depth',
            convention='In-plane equivalent laminate with insulation flux neglected',
            conditional_steel_B_formula='B_major_bulk / c',
            conditional_mass_per_bulk_volume_formula='rho_steel * c',
            conditional_q_formula='rho_steel * c * p_total(B_major_bulk / c, 50 Hz)',
            c=.98, field_to_material_B_scale=1/.98,
            rho_steel_example_kg_m3=7650, material_mass_per_bulk_volume_example_kg_m3=7650*.98,
            density_status='Literature assumption from Akiror Table 2-1, not measured for Zhang specimen',
            numeric_convention_reviewed=True, approved_for_formal_heat_export=False,
            remaining_applicability=['Nonlinear harmonic fundamental may differ from actual time-domain B peak',
                                     'Sinusoidal alternating loss curve does not validate rotational or distorted waveforms',
                                     'Density, experimental uncertainty and test temperature need material-specific justification',
                                     'No extra FEMM eddy power may be added to a total-loss-table heat source']),
        sources=[dict(url='https://www.femm.info/doku/doku.php?id=FAQ',locator='Questions 2 and 3'),
                 dict(url='https://www.femm.info/Archives/doc/manual.pdf',locator='Appendix A.2, equations A.5-A.11'),
                 dict(url='https://spectrum.library.concordia.ca/974740/1/Akiror_MSc_F2012.pdf',locator='Table 2-1')],
        formal_loss_labels_generated=False, core_heat_labels_generated=False)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run-dir', required=True, type=Path)
    args = parser.parse_args()
    report = audit(args.run_dir)
    (ROOT/'data/core_heat_conversion_review_20261120.json').write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n')
    with (ROOT/'data/core_heat_conversion_coverage_20261120.csv').open('w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=report['cases'][0]);writer.writeheader();writer.writerows(report['cases'])
    print(json.dumps({'status':report['status'],'cases':len(report['cases']),
                      'maximum_conditional_steel_B_T':max(v['conditional_steel_B_max_T'] for v in report['cases']),
                      'finest_cases':[v for v in report['cases'] if v['case'].endswith('local_2')]}))
