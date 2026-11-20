"""Reproduce a RESEARCH-ONLY trace of Fig. 8, Zhang et al. (2011).

Raster extraction is not original experimental data or an approved loss model.
Requires numpy and Pillow. Does not modify any formal source or training label.
"""
import csv
import hashlib
import json
from pathlib import Path
import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'data/literature_candidates/zhang2011_m19g24_50hz'


def main():
    original = OUT / 'figure8_original.jpeg'
    rgb = np.asarray(Image.open(original).convert('RGB')).astype(int)
    if rgb.shape != (315, 470, 3):
        raise ValueError('Source image dimensions changed; recalibrate axes')
    r, g, b = rgb[:, :, 0], rgb[:, :, 1], rgb[:, :, 2]
    mask = (r > 130) & (b > 130) & (r-g > 35) & (b-g > 35)
    # Purple Experiment Total line only. Exclude legend and outside axes.
    mask[:10] = False
    mask[270:] = False
    mask[:, :54] = False
    mask[:, 400:] = False
    mask[35:126, 100:285] = False
    trace = [(x, float(np.median(np.where(mask[:, x])[0])))
             for x in range(54, 400) if mask[:, x].any()]
    xs, ys = np.asarray(trace).T
    rows = []
    for bp in range(2, 16):
        B = bp/10
        px = 53 + B/1.6 * (408-53)
        if not xs[0] <= px <= xs[-1]:
            raise ValueError('No extrapolation beyond detected purple line')
        py = float(np.interp(px, xs, ys))
        loss = (269-py)/260*4
        # A sensitivity scenario for choosing the trace +/-2 pixels, not a CI.
        left = float(np.interp(max(xs[0], px-2), xs, ys))
        right = float(np.interp(min(xs[-1], px+2), xs, ys))
        sensitivity = (2 + max(abs(left-py), abs(right-py)))/260*4
        rows.append(dict(B_peak_T=B, P_total_W_kg=round(loss, 2),
                         pixel_x=round(px, 4), pixel_y=round(py, 4),
                         two_pixel_selection_sensitivity_W_kg=round(sensitivity, 3)))
    if any(a['P_total_W_kg'] >= b['P_total_W_kg'] for a, b in zip(rows, rows[1:])):
        raise ValueError('Trace not monotone; inspect the source')
    with (OUT/'digitized_candidate.csv').open('w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader(); writer.writerows(rows)
    metadata = dict(
        title='A Novel Hysteresis Core Loss Model for Magnetic Laminations',
        authors=['Yu Zhang', 'Ming C. Cheng', 'Pragasen Pillay'],
        year=2011, doi='10.1109/TEC.2011.2160866',
        source_url='https://www.researchgate.net/publication/252056806_A_Novel_Hysteresis_Core_Loss_Model_for_Magnetic_Laminations',
        source_locator='Printed page 997, Fig. 8; PDF page 5 of 7, image xref 24',
        web_gallery_warning='ResearchGate gallery fig7 matches paper Fig.8; use original PDF caption.',
        material='M19', thickness_mm=.635, frequency_Hz=50,
        loss_unit='W/kg', B_definition='peak_of_measured_lamination_average_induction',
        curve='Experiment Total, purple dashed; NOT simulated separated components',
        data_kind='digitized_published_curve', review_status='research_candidate_only',
        density_kg_m3=None,
        test_conditions='Epstein frame; paper Section II-A notes imperfect sinusoidal control and ASTM-based loss calculation. Temperature not established here.',
        image_sha256=hashlib.sha256(original.read_bytes()).hexdigest(),
        calibration=dict(x0_px=53,x1_px=408,B0_T=0,B1_T=1.6,
                         y0_px=269,y1_px=9,P0_W_kg=0,P1_W_kg=4),
        method='RGB purple-line mask, legend exclusion, per-column median, linear interpolation across dashed-line gaps; output rounded to 0.01 W/kg.',
        selection_sensitivity_note='Per-row +/-2 pixel trace-selection scenario, not a confidence interval, experimental uncertainty, or complete digitization error bound.',
        B_min_T=.2, B_max_T=1.5, points=len(rows),
        formal_model_approved=False, extrapolation_allowed=False,
        complete_field_coverage=False, loss_labels_generated=False,
        missing=['Low-B coverage below 0.2 T',
                 'High-B coverage above 1.5 T; actual S003 field reaches about 1.975 T before conversion',
                 'Independent digitization review and experimental uncertainty',
                 'Project field-to-material induction and mass-density conventions'])
    (OUT/'metadata.json').write_text(json.dumps(metadata, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    print(json.dumps({'candidate_points':len(rows),'range_T':[.2,1.5],
                      'formal_model_approved':False,'first':rows[0],'last':rows[-1]}))


if __name__ == '__main__':
    main()
