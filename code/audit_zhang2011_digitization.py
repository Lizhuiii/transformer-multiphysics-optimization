"""Sensitivity audit of published raster data; never produces formal labels."""
import csv
import hashlib
import itertools
import json
from pathlib import Path
import numpy as np
from PIL import Image
import matplotlib
matplotlib.use('Agg')
from matplotlib.colors import rgb_to_hsv
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT/'data/literature_candidates/zhang2011_m19g24_50hz'


def extract_traces(rgb):
    r, g, b = rgb[:, :, 0], rgb[:, :, 1], rgb[:, :, 2]
    hsv = rgb_to_hsv(rgb/255)
    masks = {
        'rgb35': (r > 130) & (b > 130) & (r-g > 35) & (b-g > 35),
        'rgb50': (r > 150) & (b > 150) & (r-g > 50) & (b-g > 50),
        'hsv': (hsv[:, :, 0] > .76) & (hsv[:, :, 0] < .91)
               & (hsv[:, :, 1] > .30) & (hsv[:, :, 2] > .50)}
    traces = {}
    for name, mask in masks.items():
        mask[:10] = False; mask[270:] = False
        mask[:, :54] = False; mask[:, 400:] = False
        mask[35:126, 100:285] = False
        xs = np.where(mask.any(axis=0))[0]
        ys = np.array([np.median(np.where(mask[:, x])[0]) for x in xs])
        traces[name] = (xs, ys)
    return traces


def loss_at(B, xs, ys, calibration=(53, 408, 269, 9), stroke=0):
    x0, x1, y0, y1 = calibration
    x = x0+B/1.6*(x1-x0)
    if not xs[0] <= x <= xs[-1]:
        return None  # Missing scenario, never clamp to endpoint.
    y = float(np.interp(x, xs, ys))+stroke
    return (y0-y)/(y0-y1)*4


def main():
    image = OUT/'figure8_original.jpeg'
    rgb = np.asarray(Image.open(image).convert('RGB')).astype(int)
    if rgb.shape != (315, 470, 3):
        raise ValueError('Recalibration required for a different source raster')
    traces = extract_traces(rgb)
    sample_B = [.1, .15]+[i/10 for i in range(2, 16)]
    rows = []
    # Discrete +/-1 pixel axis placements and +/-1 pixel stroke selection.
    scenarios = list(itertools.product((-1, 0, 1), repeat=5))
    for B in sample_B:
        nominal = loss_at(B, *traces['rgb35'])
        if nominal is None:
            raise ValueError('Nominal sample outside trace')
        vals = []
        for xs, ys in traces.values():
            for dx0, dx1, dy0, dy1, stroke in scenarios:
                val = loss_at(B, xs, ys,
                              (53+dx0, 408+dx1, 269+dy0, 9+dy1), stroke)
                if val is not None: vals.append(val)
        lo, hi = min(vals), max(vals)
        span = max(abs(lo-nominal), abs(hi-nominal))
        rows.append(dict(B_peak_T=B, candidate_W_kg=round(nominal, 4),
                         scenario_min_W_kg=round(lo, 4), scenario_max_W_kg=round(hi, 4),
                         max_deviation_W_kg=round(span, 4),
                         max_deviation_percent_of_nominal=round(100*span/nominal, 2),
                         valid_scenarios=len(vals), total_scenarios=3*len(scenarios),
                         near_axis_unresolved=lo <= 0))
    with (OUT/'digitization_sensitivity.csv').open('w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=rows[0]);writer.writeheader();writer.writerows(rows)
    nominal_vals = [r['candidate_W_kg'] for r in rows]
    assert all(v > 0 for v in nominal_vals)
    assert all(a < b for a, b in zip(nominal_vals, nominal_vals[1:]))
    fig, axes = plt.subplots(1, 2, figsize=(10, 4.2), layout='constrained')
    xs = [r['B_peak_T'] for r in rows]
    for ax in axes:
        ax.plot(xs, nominal_vals, 'o-', ms=3, label='Digitized experiment curve')
        ax.fill_between(xs, [r['scenario_min_W_kg'] for r in rows],
                        [r['scenario_max_W_kg'] for r in rows], alpha=.2,
                        label='Pixel/mask scenarios (not a CI)')
        ax.set(xlabel='Lamination induction peak (T)', ylabel='Total loss (W/kg)')
        ax.grid(alpha=.2)
    axes[0].legend(fontsize=8);axes[0].set_title('Research candidate: 50 Hz, M19 G24')
    axes[1].set(xlim=(.08, .42), ylim=(-.03, .4), title='Low induction: limited raster resolution')
    fig.savefig(OUT/'digitization_sensitivity.png', dpi=160);plt.close(fig)
    report = dict(
        status='digitization_sensitivity_reviewed_not_physical_validation',
        image_sha256=hashlib.sha256(image.read_bytes()).hexdigest(),
        original_14_point_table_preserved=True,
        additional_low_B_samples='0.10 and 0.15 T, research only; not raw measurements',
        uncertainty_scope='Three color masks; +/-1 px per axis endpoint; +/-1 px line position. Scenario extrema, NOT confidence bounds.',
        limitations=['No original numerical measurements or laboratory uncertainty',
                     'Interpolation across visible dashed-line gaps is still needed',
                     'Only valid scenarios included: high endpoint is censored when axis perturbation moves past visible trace',
                     'No samples below 0.10 T or above 1.50 T are asserted',
                     'No near-zero extension or physical loss bound inferred from this raster'],
        number_of_points=len(rows), independent_reading_completed=False,
        formal_loss_model_approved=False, rows=rows)
    (OUT/'digitization_sensitivity.json').write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n')
    print(json.dumps({'points':len(rows),'low_B':rows[:2],
                      'max_nominal_relative_scenario_deviation_percent':max(r['max_deviation_percent_of_nominal'] for r in rows)}))


if __name__ == '__main__':
    main()
