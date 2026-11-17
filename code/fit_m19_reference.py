"""Fit a candidate 29-gauge loss model. Never marks the current 24-gauge FEM data valid."""
import csv
import json
from pathlib import Path
import numpy as np
from scipy.optimize import least_squares
ROOT=Path(__file__).resolve().parents[1]

def main():
    path=ROOT/'data/m19_29g_reference.csv'
    with path.open(newline='') as f: rows=list(csv.DictReader(f))
    b=np.array([float(r['B_peak_T']) for r in rows]);freq=np.array([float(r['frequency_Hz']) for r in rows])
    y=np.array([float(r['loss_W_kg']) for r in rows])
    # Positive coefficients, log residuals so low-B points are not ignored.
    def prediction(v):
        kh,ke=np.exp(v[:2]);alpha=v[2]
        return kh*freq*b**alpha+ke*freq**2*b**2
    fit=least_squares(lambda v:np.log(prediction(v)/y),
        [np.log(.015),np.log(.0001),1.8],bounds=([-20,-20,1], [5,5,3]))
    if not fit.success:raise RuntimeError(fit.message)
    kh,ke=np.exp(fit.x[:2]);alpha=float(fit.x[2]);pred=prediction(fit.x)
    density=7650.0
    result=dict(status='reference_candidate_only_not_current_model_calibration',
        source='MIT OCW Lamination Steels Third Edition, M-19 29 gauge, table p.5',
        thickness_mm=0.3556,density_kg_m3=density,B_range_T=[float(b.min()),float(b.max())],
        frequency_range_Hz=[float(freq.min()),float(freq.max())],
        fit_method='positive two-term loss separation, log least squares',
        kh_W_kg_Hz_Talpha=float(kh),alpha=alpha,ke_W_kg_Hz2_T2=float(ke),
        kh_W_m3_Hz_Talpha=float(kh*density),ke_W_m3_Hz2_T2=float(ke*density),
        fit_MAPE_pct=float(np.mean(abs(pred/y-1))*100),
        fit_max_relative_error_pct=float(np.max(abs(pred/y-1))*100),
        qualification='in-sample fit only; empirical separation, not measured hysteresis/eddy components; no extrapolation to 2.5 T or thickness 0.635 mm')
    out=ROOT/'data/m19_29g_candidate_fit.json'
    out.write_text(json.dumps(result,indent=2)+'\n')
    with (ROOT/'data/m19_29g_fit_check.csv').open('w',newline='') as f:
        w=csv.writer(f);w.writerow(['B_peak_T','frequency_Hz','source_W_kg','fit_W_kg','relative_error_pct'])
        for bi,fi,yi,pi in zip(b,freq,y,pred):w.writerow([bi,fi,yi,pi,100*(pi/yi-1)])
    print(json.dumps(result,indent=2))
if __name__=='__main__':main()
