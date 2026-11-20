"""Extract 60 Hz comparison data; NEVER convert it to a 50 Hz loss table.

Reads cached workbook cells only; no workbook macros are executed.
"""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import openpyxl

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT/'data/literature_candidates/protolam_m19g24_60hz'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workbook', required=True, type=Path)
    args = parser.parse_args()
    book = openpyxl.load_workbook(args.workbook, read_only=True, data_only=True)
    sheet = book['si-fe cl']
    if sheet['BA1'].value != 'M-19 FP 24 Ga 60 Hz':
        raise ValueError('Expected source header changed')
    rows = []
    for i in range(12, 29):
        B, P = sheet.cell(i, 1).value, sheet.cell(i, 53).value
        if not isinstance(B, (int,float)) or not isinstance(P, (int,float)):
            raise ValueError('Missing source numeric value')
        rows.append(dict(B_peak_T=B/10000, frequency_Hz=60,
                         P_total_W_lb=P, P_total_W_kg=P/.45359237,
                         source_B_cell='A'+str(i), source_loss_cell='BA'+str(i)))
    # Cached values cross-checked against the original ARMNOAC1.xls 24-gauge
    # W/lb block at 10,13,15,16,17 kG, which establishes the chart units.
    checkpoints = {1.0:.804,1.3:1.319,1.5:1.84,1.6:2.145,1.7:2.413}
    for row in rows:
        if row['B_peak_T'] in checkpoints:
            assert abs(row['P_total_W_lb']-checkpoints[row['B_peak_T']]) < 1e-9
    OUT.mkdir(parents=True, exist_ok=True)
    with (OUT/'reference_60hz.csv').open('w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=rows[0]);writer.writeheader();writer.writerows(rows)
    report = dict(
        material='M19', processing='Fully Processed', gauge=24,
        thickness_mm=.635, frequency_Hz=60, data_kind='vendor_compiled_reference_table',
        source_url='https://www.protolam.com/downloads/',
        archive_link='https://www.protolam.com/wp-content/uploads/Matlpropnew.zip',
        source_file=args.workbook.name,
        source_locator='si-fe cl!A12:A28 and BA12:BA28; header BA1',
        source_workbook_sha256=hashlib.sha256(args.workbook.read_bytes()).hexdigest(),
        raw_induction_unit='gauss', raw_loss_unit='W/lb',
        unit_conversion='T = gauss/10000; W/kg = W/lb/0.45359237',
        points=len(rows), B_min_T=rows[0]['B_peak_T'], B_max_T=rows[-1]['B_peak_T'],
        original_Armco_crosscheck='ARMNOAC1.xls Sheet 1 A26:B30; 24 gauge, typical 60 Hz. Matches compiled values within 0.0005 W/lb rounding.',
        exclusions=['Wrong frequency for current 50 Hz model',
                    'Does not cover below 0.2 T or above 1.8 T',
                    'Vendor compilation, not a new independent measurement of Zhang specimen',
                    'No frequency scaling, sample splicing or extrapolation performed'],
        formal_model_approved=False, converted_to_50Hz=False, loss_labels_generated=False)
    (OUT/'metadata.json').write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n')
    print(json.dumps(dict(points=len(rows), range_T=[rows[0]['B_peak_T'],rows[-1]['B_peak_T']],
                          frequency_Hz=60, converted_to_50Hz=False)))


if __name__ == '__main__':
    main()
