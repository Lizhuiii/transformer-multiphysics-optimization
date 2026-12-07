"""Explicit MODEL ESTIMATES outside a published 50 Hz curve, for review only.

No formal receiver, thermal JSON, training label or material model is changed.
Extension is not new measured data and has NOT been validated outside 0.2-1.5 T.
"""
import argparse
import csv
import hashlib
import itertools
import json
import math
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT/'data/literature_candidates/zhang2011_m19g24_50hz/digitized_candidate.csv'
OUT = ROOT/'data/literature_candidates/50hz_extension_MODEL_ESTIMATE'
MODEL_NAMES = ('power_law', 'B2_B4', 'B2_B6')


def fit_models(B, p):
    alpha, log_a = np.polyfit(np.log(B), np.log(p), 1)
    if alpha <= 0:
        raise ValueError('Expected increasing nonnegative power law')
    models = {'power_law':dict(exponents=[float(alpha)], coefficients=[float(np.exp(log_a))])}
    for high in (4, 6):
        exponents = [2, high]
        X = np.column_stack([B**k for k in exponents])
        candidates = []
        # Exhaustive active sets for a two-coefficient NNLS problem.
        for active in ([0], [1], [0, 1]):
            solution = np.linalg.lstsq(X[:,active], p, rcond=None)[0]
            if np.all(solution >= 0):
                coeff = np.zeros(2);coeff[active] = solution
                candidates.append((float(np.sum((X@coeff-p)**2)), coeff))
        _, coeff = min(candidates, key=lambda v:v[0])
        models[f'B2_B{high}'] = dict(exponents=exponents, coefficients=coeff.tolist())
    return models


def predict(model, B):
    B = np.asarray(B)
    return sum(a*B**k for a,k in zip(model['coefficients'],model['exponents']))


def extend(name, models, B, source_B, source_p):
    B = np.asarray(B, dtype=float)
    if not np.all(np.isfinite(B)) or np.any((B < 0)|(B > 2.1)):
        raise ValueError('Diagnostic extension is restricted to 0-2.1 T')
    result = np.interp(B, source_B, source_p)
    model = models[name]
    low, high = B < source_B[0], B > source_B[-1]
    # Endpoint normalization is only a continuity convention, NOT evidence.
    result = np.where(low, source_p[0]*predict(model,B)/predict(model,source_B[0]), result)
    return np.where(high, source_p[-1]*predict(model,B)/predict(model,source_B[-1]), result)


def main():
    from run_member_a_air_check import all_case_hashes, ellipse_axes
    from analyze_designs_50 import parse_phasor
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run-dir',type=Path)
    args = parser.parse_args()
    source = list(csv.DictReader(SOURCE.open(encoding='utf-8')))
    B = np.array([float(r['B_peak_T']) for r in source])
    p = np.array([float(r['P_total_W_kg']) for r in source])
    train = B >= .4  # Exclude the least-resolved source pixels from fitting.
    models = fit_models(B[train],p[train])
    # Real holdout test: the endpoint is not used to normalize test predictions.
    short = (B >= .4)&(B <= 1.2)
    held = B > 1.2
    hold_models = fit_models(B[short],p[short])
    holdout = {name:dict(B_T=B[held].tolist(),
                        raw_prediction_W_kg=predict(hold_models[name],B[held]).tolist(),
                        relative_error_percent=(100*(predict(hold_models[name],B[held])-p[held])/p[held]).tolist())
               for name in MODEL_NAMES}
    samples = sorted(set([0., .00005, .0001, .001, .005, .01, .02, .05, .1, .15]
                         + [i/20 for i in range(4,43)]))
    predictions = {name:extend(name,models,np.array(samples),B,p) for name in MODEL_NAMES}
    rows = []
    for i,x in enumerate(samples):
        values = [float(predictions[name][i]) for name in MODEL_NAMES]
        origin = ('theoretical_zero_boundary' if x == 0 else 'MODEL_ESTIMATE_low_B' if x < .2
                  else 'MODEL_ESTIMATE_high_B' if x > 1.5 else 'digitized_curve_interpolation')
        row = dict(B_peak_T=x, frequency_Hz=50, data_origin=origin)
        row.update({name+'_W_kg':v for name,v in zip(MODEL_NAMES,values)})
        row.update(model_spread_min_W_kg=min(values),model_spread_max_W_kg=max(values),
                   is_new_measured_data=False,formal_use_approved=False)
        rows.append(row)
    # Continuity, nonnegativity and conservation of all source points.
    for name in MODEL_NAMES:
        y = extend(name,models,np.array(samples),B,p)
        assert y[0] == 0 and np.all(np.diff(y) >= 0)
        assert np.allclose(extend(name,models,B,B,p),p,rtol=0,atol=1e-13)
        for edge in (.2,1.5):
            around = extend(name,models,np.array([edge-1e-8,edge,edge+1e-8]),B,p)
            assert np.ptp(around) < 1e-5
    sensitivity = []
    if args.run_dir:
        manifest=json.loads((ROOT/'data/local_mesh_s003_sources.json').read_text())
        for label,hashes in manifest['case_sha256'].items():
            sid,domain,level=label.split('/');case=args.run_dir/domain/level/sid
            if all_case_hashes(case) != hashes:
                raise ValueError('Original source files changed: '+label)
            with (case/'export/core_centroids.csv').open(encoding='utf-8-sig') as f:
                elements=list(csv.DictReader(f))
            major=np.array([ellipse_axes(parse_phasor(e['Bx_T']),parse_phasor(e['By_T']))[0] for e in elements])
            steel_B=major/.98
            mass=np.array([float(e['volume_m3']) for e in elements])*7650*.98
            low,high=steel_B<.2,steel_B>1.5
            for name in MODEL_NAMES:
                loss=extend(name,models,steel_B,B,p)
                parts=[math.fsum(mass[mask]*loss[mask]) for mask in (low,~(low|high),high)]
                sensitivity.append(dict(case=label,model=name,
                    conditional_low_B_estimated_W=parts[0],
                    conditional_in_range_curve_W=parts[1],
                    conditional_high_B_estimated_W=parts[2],
                    conditional_total_estimated_W=math.fsum(parts),
                    formal_use_approved=False))
    OUT.mkdir(parents=True,exist_ok=True)
    def write_csv(path, data):
        with path.open('w',newline='',encoding='utf-8') as f:
            writer=csv.DictWriter(f,fieldnames=data[0]);writer.writeheader();writer.writerows(data)
    write_csv(OUT/'extension_MODEL_ESTIMATE_NOT_MEASURED.csv',rows)
    if sensitivity:write_csv(OUT/'S003_conditional_model_sensitivity_NOT_LABELS.csv',sensitivity)
    meta=dict(
        status='MODEL_EXTENSION_CANDIDATE_ONLY_NOT_MEASURED_NOT_APPROVED',
        material='M19', thickness_mm=.635, loss_unit='W/kg',
        data_kind='model_extension_candidate', review_status='not_approved_for_formal_model',
        B_definition='conditional_steel_induction_proxy_peak_T',
        source_table_sha256=hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
        source='Zhang et al. 2011, paper Fig.8, digitized 50 Hz M19 G24 curve',
        source_url='https://www.researchgate.net/publication/252056806_A_Novel_Hysteresis_Core_Loss_Model_for_Magnetic_Laminations',
        frequency_Hz=50,range_T=[0,2.1],observed_source_range_T=[.2,1.5],
        models=models,coefficient_units='W/kg per T**exponent, fixed 50 Hz only',
        fitting_range_T=[.4,1.5],
        method='Source interpolation inside 0.2-1.5 T; three explicitly estimated endpoint-normalized extensions outside. Zero is a theoretical steady-state boundary.',
        holdout_method='Fit 0.4-1.2 T; predict 1.3-1.5 T without endpoint normalization or reading test values during fitting.',
        holdout=holdout,
        source_pixel_uncertainty_propagated=False,
        model_spread_is_not_confidence_or_physical_bound=True,
        limitations=['No new low-B or high-B experiment obtained',
                     'Holdout within existing range does not validate extrapolation to 2.1 T',
                     'Three models may all be wrong outside the source range',
                     'Nonnegative polynomial holdout fits can reduce to the same B**2 model; they are not independent validation',
                     'Temperature, density, non-sinusoidal and rotational applicability remain unresolved',
                     'Conditional integrals use B_major/0.98 and density 7650 kg/m3 as assumptions, and are not thermal/training labels'],
        separated_hysteresis_eddy_claim_allowed=False,
        formal_core_heat_exported=False,training_labels_generated=False,
        user_has_approved_use_in_formal_model=False,
        samples=rows,conditional_sensitivity=sensitivity)
    (OUT/'metadata.json').write_text(json.dumps(meta,ensure_ascii=False,indent=2)+'\n')
    grid=np.linspace(0,2.1,800)
    fig,axes=plt.subplots(1,2,figsize=(10,4.1),layout='constrained')
    for ax in axes:
        ax.axvspan(0,.2,color='#f5b942',alpha=.2)
        ax.axvspan(1.5,2.1,color='#f5b942',alpha=.2,label='MODEL ESTIMATE region')
        ax.plot(B,p,'ko',ms=3,label='Digitized source, 0.2-1.5 T')
        for name in MODEL_NAMES:ax.plot(grid,extend(name,models,grid,B,p),lw=1.2,label=name)
        ax.set(xlabel='Steel induction proxy (T)',ylabel='50 Hz total loss (W/kg)')
        ax.grid(alpha=.2)
    axes[0].set(xlim=(0,2.1),title='Review candidate: NOT new measurements')
    axes[0].legend(fontsize=7)
    axes[1].set(xlim=(0,.25),ylim=(0,.14),title='Low-B estimates and theoretical zero')
    fig.savefig(OUT/'extension_MODEL_ESTIMATE.png',dpi=160);plt.close(fig)
    print(json.dumps({'status':meta['status'],'points':len(rows),
        'estimates_at_2p1_T':{name:float(predictions[name][-1]) for name in MODEL_NAMES},
        'finest_case_sensitivity':[r for r in sensitivity if r['case']=='S003/margin_2/local_2']}))


if __name__=='__main__':main()
