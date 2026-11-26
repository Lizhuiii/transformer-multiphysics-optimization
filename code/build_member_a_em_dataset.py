"""Join the five canonical designs with A's declared electromagnetic estimates."""
import csv
import hashlib
import json
import math
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'data/member_a_em_release_20261126'


def main():
    source = ROOT / 'data/design_samples.csv'
    designs = {r['sample_id']: r for r in csv.DictReader(source.open())}
    cases = {r['sample_id']: r for r in csv.DictReader((DATA / 'case_loss_integrals_MODEL_ESTIMATE.csv').open()) if r['release_case'] == 'True'}
    accounting = list(csv.DictReader((DATA / 'five_design_loss_accounting_MODEL_ESTIMATE.csv').open()))
    rows = []
    for result in accounting:
        sid = result['sample_id']; d = designs[sid]; case = cases[sid]
        current = 50 / int(d['turns'])
        with np.load(DATA / 'fields' / (sid + '_core_MODEL_ESTIMATE.npz'), allow_pickle=False) as z:
            phasor_max = float(np.sqrt(abs(z['Bx_peak_T'])**2 + abs(z['By_peak_T'])**2).max())
        rows.append(dict(d, frequency_Hz=50, mmf_rms_Aturn=50, mesh='fine_original_air_domain',
            primary_current_rms_A=current, secondary_current_rms_A=0,
            J_primary_rms_A_m2=current / (math.pi * float(d['wire_r'])**2),
            B_peak_phasor_norm_max_T=phasor_max, B_bulk_major_max_T=case['B_bulk_major_max_T'],
            B_steel_proxy_max_T=case['B_steel_proxy_max_T'], core_volume_m3=case['core_volume_m3'],
            **{k:v for k,v in result.items() if k != 'sample_id'},
            model_revision='COURSE_EM_LOSS50_ASSUMED_V1', electromagnetic_model_estimate_available=True,
            T_max_C='', temperature_label_present=False, complete_training_label_available=False,
            physical_validation_passed=False))
    target = DATA / 'electromagnetic_design_dataset_MODEL_ESTIMATE.csv'
    with target.open('w', newline='', encoding='utf-8') as f:
        writer=csv.DictWriter(f, fieldnames=list(rows[0])); writer.writeheader(); writer.writerows(rows)
    metadata=dict(rows=len(rows), design_source='data/design_samples.csv',
        design_source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
        dataset_sha256=hashlib.sha256(target.read_bytes()).hexdigest(),
        length_unit='m', power_unit='W', current_unit='RMS A', field_unit='peak T',
        h_conv='Copied design metadata only; not used by the electromagnetic postprocessor',
        B_peak_phasor_norm='sqrt(abs(Bx)^2+abs(By)^2), not necessarily maximum instantaneous vector magnitude',
        training_scope='Five electromagnetic model estimates; no temperature labels or adequate training-sample claim')
    (DATA / 'electromagnetic_design_dataset_metadata.json').write_text(json.dumps(metadata,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps(metadata,ensure_ascii=False))


if __name__ == '__main__': main()
