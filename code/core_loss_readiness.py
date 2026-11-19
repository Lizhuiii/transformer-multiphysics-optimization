"""Validate a literature loss table before it can be used by this project.

A missing table returns blocked. No coefficients or loss labels are invented.
This checks suitability metadata, not the truth of a cited experiment.
"""
import argparse,csv,json,math
from pathlib import Path

REQUIRED=dict(material='M19',thickness_mm=.635,frequency_Hz=50,loss_unit='W/kg',B_definition='alternating_peak_T',
    model_use='total_core_loss_only',data_kind='published_numeric_table',review_status='reviewed_for_this_project')


def validate_table(meta,rows,required_B_max=None):
    for key,value in REQUIRED.items():
        if meta.get(key)!=value:raise ValueError('unsupported or unreviewed '+key)
    if not isinstance(meta.get('source_url'),str) or not meta['source_url'].startswith('https://'):
        raise ValueError('missing source URL')
    if not meta.get('source_locator') or not meta.get('test_conditions'):
        raise ValueError('missing source location/test conditions')
    density=meta.get('density_kg_m3')
    if not isinstance(density,(int,float)) or not math.isfinite(density) or density<=0:raise ValueError('missing density')
    points=[]
    for row in rows:
        b,p=float(row['B_peak_T']),float(row['P_total_W_kg'])
        if not math.isfinite(b) or not math.isfinite(p) or b<0 or p<0:raise ValueError('invalid data value')
        points.append((b,p))
    if len(points)<3 or any(points[i+1][0]<=points[i][0] for i in range(len(points)-1)):
        raise ValueError('need at least three ordered unique B points')
    if any(points[i+1][1]<points[i][1] for i in range(len(points)-1)):raise ValueError('nonmonotone loss table needs manual review')
    if required_B_max is not None and points[-1][0]<required_B_max:raise ValueError('field exceeds table range; extrapolation disabled')
    return points


def interpolate_in_range(points,b):
    if not math.isfinite(b) or not points[0][0]<=b<=points[-1][0]:raise ValueError('outside reviewed data range')
    for (b0,p0),(b1,p1) in zip(points,points[1:]):
        if b0<=b<=b1:return p0+(p1-p0)*(b-b0)/(b1-b0)
    raise ValueError('invalid interpolation table')


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--manifest',type=Path,required=True);p.add_argument('--table',type=Path);p.add_argument('--required-b-max',type=float);p.add_argument('--out',type=Path,required=True);a=p.parse_args()
    meta=json.loads(a.manifest.read_text());report=dict(status='blocked',loss_labels_generated=False,thermal_labels_generated=False)
    try:
        if a.table is None:raise ValueError('no reviewed numeric loss table supplied')
        with a.table.open(encoding='utf-8-sig',newline='') as f:rows=list(csv.DictReader(f))
        points=validate_table(meta,rows,a.required_b_max)
        report.update(status='metadata_and_range_checks_passed_not_physical_validation',points=len(points),B_min_T=points[0][0],B_max_T=points[-1][0],requires_element_level_trajectory_check=True)
    except (ValueError,KeyError,OSError) as exc:report['reason']=str(exc)
    a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps(report,indent=2),encoding='utf-8');print(json.dumps(report))


if __name__=='__main__':main()
