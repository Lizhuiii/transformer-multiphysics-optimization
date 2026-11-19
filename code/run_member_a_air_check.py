"""Isolated air-boundary study and element-centroid complex-field export.

Does not modify the frozen magnetic builder. --run requires Windows + FEMM.
15 solves: five designs at original, twice and four times original air margins.
"""
from __future__ import annotations
from pathlib import Path
from dataclasses import asdict
from datetime import datetime
import argparse,copy,csv,hashlib,json,math,shutil,sys
from build_femm_model import build_geometry,build_lua,run_lua_script,MODEL_REVISION,MESH_PRESETS
from em_model import TransformerDesign
from run_member_a_designs import check_solved
from run_batch import read_csv
from run_member_a_mesh_designs import ROOT,load_baseline,write_csv,digest
from analyze_designs_50 import parse_phasor

STUDY_REVISION='air-margin-v1-centroid-export'
FACTORS=(1,2,4)


def expanded_geometry(design,factor):
    if factor not in FACTORS:raise ValueError('supported margin factors are 1, 2 and 4')
    g=copy.deepcopy(build_geometry(design));c=g['core'];margin=g['air_margin_m']*factor
    g['air']=[c[0]-margin,c[1]-margin,c[2]+margin,c[3]+margin]
    g['air_margin_m']=margin;g['labels']['air_outside']=[0,g['air'][3]-margin/2]
    return g


def centroid_export_lua(path):
    return '\n'.join([
        'mo_smooth("off")',
        'local cf = openfile('+json.dumps(path.as_posix())+', "w")',
        'if cf == nil then error("cannot open core centroid export") end',
        'write(cf,"element_id,x_m,y_m,area_m2,volume_m3,Bx_T,By_T,Bmag_T\\n")',
        'local pt,pf,dep = mo_getprobleminfo()',
        'for k=1,mo_numelements() do',
        '  local n1,n2,n3,x,y,area,group = mo_getelement(k)',
        '  if group == 1 then',
        '    local A,Bx,By = mo_getpointvalues(x,y)',
        '    if Bx == nil or By == nil then error("missing core field") end',
        '    local B = sqrt(abs(Bx)^2+abs(By)^2)',
        '    write(cf,format("%d,%.12g,%.12g,%.12g,%.12g,%.12g,%.12g,%.12g\\n",k,x,y,abs(area),abs(area)*dep,Bx,By,B))',
        '  end','end','closefile(cf)',''])


def ellipse_axes(bx,by):
    # B(t)=Re(bhat)*cos(wt)-Im(bhat)*sin(wt); singular values of [Re,-Im].
    a=bx.real**2+by.real**2;b=bx.imag**2+by.imag**2
    cross=-(bx.real*bx.imag+by.real*by.imag)
    disc=math.hypot(a-b,2*cross)
    major=math.sqrt(max(0,(a+b+disc)/2));minor=math.sqrt(max(0,(a+b-disc)/2))
    return major,minor


def core_field_stats(path,expected):
    with path.open(encoding='utf-8-sig',newline='') as f:rows=list(csv.DictReader(f))
    if not rows:raise ValueError('empty core centroid export')
    volume=0.;b2=0.;maximum=0.;major_max=0.;above=0.;rotating=0.;seen=set()
    for row in rows:
        eid=int(row['element_id'])
        if eid in seen:raise ValueError('duplicate core element')
        seen.add(eid)
        vol=float(row['volume_m3']);area=float(row['area_m2']);x=float(row['x_m']);y=float(row['y_m'])
        if not all(math.isfinite(v) for v in (vol,area,x,y)) or vol<=0 or area<=0 or not math.isclose(vol,.12*area,rel_tol=1e-8):
            raise ValueError('invalid core geometry/volume')
        bx,by=parse_phasor(row['Bx_T']),parse_phasor(row['By_T']);bn=math.sqrt(abs(bx)**2+abs(by)**2)
        if not math.isclose(bn,float(row['Bmag_T']),rel_tol=1e-8,abs_tol=1e-12):raise ValueError('phasor magnitude differs')
        major,minor=ellipse_axes(bx,by)
        volume+=vol;b2+=vol*bn*bn;maximum=max(maximum,bn);major_max=max(major_max,major)
        if bn>1.5:above+=vol
        if major>1e-12 and minor/major>.05:rotating+=vol
    result=dict(core_elements=len(rows),core_volume_m3=volume,B_max_T=maximum,B_rms_T=math.sqrt(b2/volume),
        B_ellipse_major_max_T=major_max,volume_fraction_Bnorm_gt_1p5_T=above/volume,
        volume_fraction_ellipse_ratio_gt_0p05=rotating/volume)
    for key in ('core_volume_m3','B_max_T','B_rms_T'):
        if not math.isclose(result[key],float(expected[key]),rel_tol=2e-8,abs_tol=1e-11):
            raise ValueError('centroid export does not reproduce diagnostics: '+key)
    return result


def comparison(sid,values):
    ref=values[4]
    row={'sample_id':sid,'criterion':.01,'reference_margin_factor':4}
    for factor in (1,2):
        for key in ('B_max_T','B_rms_T'):
            row[f'factor{factor}_{key}_relative_error']=abs(values[factor][key]-ref[key])/abs(ref[key])
    row['factor2_within_1pct_of_factor4']=all(row[f'factor2_{key}_relative_error']<=.01 for key in ('B_max_T','B_rms_T'))
    return row


def prepare_case(out,sample,config,factor):
    sid=sample['sample_id'];case=out/f'margin_{factor}'/sid;case.mkdir(parents=True,exist_ok=True)
    d=TransformerDesign(core_w=float(sample['core_w']),window_h=float(sample['window_h']),turns=int(sample['turns']),wire_r=float(sample['wire_r']),h_conv=float(sample['h_conv']),mmf_rms=50)
    d.validate();g=expanded_geometry(d,factor);exports=case/'export'
    lua=build_lua(d,g,case/'model.fem',case/'fem_results.csv',sid,diagnostics_path=case/'diagnostics.csv',mesh_level='medium',core_loss=None,export_data_dir=exports)
    lua+='\n'+centroid_export_lua(exports/'core_centroids.csv')
    (case/'model.lua').write_text(lua,encoding='utf-8')
    meta=dict(sample_id=sid,design=asdict(d),summary=d.summary(),geometry=g,mesh_level='medium',model_revision=MODEL_REVISION,
        mesh_sizes_m=MESH_PRESETS['medium'],core_loss=None,study_revision=STUDY_REVISION,air_margin_factor=factor,
        copper_result_status='legacy_formula_only_use_copper_v2_separately')
    (case/'design.json').write_text(json.dumps(meta,indent=2),encoding='utf-8')
    return case


def verify_case(case,sample,config,factor):
    meta=json.loads((case/'design.json').read_text())
    if meta['study_revision']!=STUDY_REVISION or meta['air_margin_factor']!=factor:raise ValueError('experiment label mismatch')
    d=TransformerDesign(**meta['design'])
    if meta['geometry']!=json.loads(json.dumps(expanded_geometry(d,factor))):raise ValueError('air/core geometry differs')
    _,stats=check_solved(case,sample,config)
    stats.update(core_field_stats(case/'export/core_centroids.csv',stats))
    nodes=read_csv(case/'export/mesh_nodes.csv');elements=read_csv(case/'export/mesh_elements.csv')
    node_ids={int(v['id']) for v in nodes}
    if len(node_ids)!=len(nodes) or len(nodes)!=stats['nodes'] or len(elements)!=stats['elements'] or any(int(e[k]) not in node_ids for e in elements for k in ('n1','n2','n3')):
        raise ValueError('mesh connectivity/count differs')
    expected_core={k for k,e in enumerate(elements,1) if int(e['group'])==1}
    actual_core={int(e['element_id']) for e in read_csv(case/'export/core_centroids.csv')}
    if actual_core!=expected_core:raise ValueError('core export does not cover exactly the core mesh')
    return stats


def all_case_hashes(case):
    names=['model.lua','design.json','model.fem','model.ans','diagnostics.csv','fem_results.csv',
        'export/core_centroids.csv','export/fields.csv','export/mesh_nodes.csv','export/mesh_elements.csv']
    return {name:digest(case/name) for name in names}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    modes=p.add_mutually_exclusive_group(required=True)
    modes.add_argument('--run',action='store_true');modes.add_argument('--prepare-only',action='store_true');modes.add_argument('--analyze',type=Path)
    p.add_argument('--outdir',type=Path);p.add_argument('--resume',type=Path)
    a=p.parse_args()
    if a.resume and (not a.run or a.outdir):p.error('--resume requires --run without --outdir')
    cfg,samples,medium,_=load_baseline()
    inputs={name:digest(ROOT/name) for name in ['code/build_femm_model.py','code/em_model.py','code/run_member_a_air_check.py','data/benchmark_conditions.json','data/design_samples.csv','data/mesh_designs50_baseline/manifest.json']}
    if a.run and sys.platform!='win32':p.error('FEMM solving requires Windows')
    out=(a.analyze or a.resume or a.outdir or ROOT/'results/member_a_air_check_50'/datetime.now().strftime('%Y%m%d_%H%M%S_%f')).resolve()
    if a.analyze or a.resume:
        status=json.loads((out/'run_status.json').read_text())
        if status['mode']!='solve' or status['input_sha256']!=inputs:raise ValueError('input snapshot differs; cannot reuse this run')
    else:
        out.mkdir(parents=True,exist_ok=False)
        status=dict(mode='solve' if a.run else 'prepare_only',study_revision=STUDY_REVISION,input_sha256=inputs,completed_cases=[],case_sha256={},overall='in_progress',core_loss_calibrated=False,thermal_solved=False)
        (out/'benchmark_conditions.json').write_bytes((ROOT/'data/benchmark_conditions.json').read_bytes())
        (out/'design_samples.csv').write_bytes((ROOT/'data/design_samples.csv').read_bytes())
    def save():(out/'run_status.json').write_text(json.dumps(status,indent=2),encoding='utf-8')
    save();allstats=[];comparisons=[]
    print('Output:',out,flush=True)
    try:
        for index,(s,factor) in enumerate(((s,f) for s in samples for f in FACTORS),1):
            label=s['sample_id']+f'/margin_{factor}';case=out/f'margin_{factor}'/s['sample_id']
            if a.analyze or label in status['completed_cases']:
                if status['case_sha256'].get(label)!=all_case_hashes(case):raise ValueError('completed case hash differs: '+label)
            else:
                case=prepare_case(out,s,cfg,factor)
                print(f'[{index}/15] {label}: '+('solving' if a.run else 'preparing only'),flush=True)
                if a.run:
                    required=(case/'model.ans',case/'diagnostics.csv',case/'export/core_centroids.csv')
                    previous={path:path.stat().st_mtime_ns if path.exists() else None for path in required}
                    run_lua_script(case/'model.lua',expected_outputs=required)
                    if any(not path.exists() or path.stat().st_mtime_ns==previous[path] for path in required):
                        raise ValueError('solver did not refresh required output files')
                    verify_case(case,s,cfg,factor);status['case_sha256'][label]=all_case_hashes(case)
                status['completed_cases'].append(label);save()
            if a.run or a.analyze:
                stats=verify_case(case,s,cfg,factor);stats['air_margin_factor']=factor;allstats.append(stats)
        if a.run or a.analyze:
            for s in samples:
                sid=s['sample_id'];by={int(v['air_margin_factor']):v for v in allstats if v['sample_id']==sid}
                for key in ('B_max_T','B_rms_T','core_volume_m3'):
                    if not math.isclose(by[1][key],float(medium[sid][key]),rel_tol=1e-6,abs_tol=1e-10):raise ValueError('original margin repeat differs from frozen result: '+sid+' '+key)
                for v in by.values():
                    if not math.isclose(v['core_volume_m3'],by[1]['core_volume_m3'],rel_tol=1e-9):raise ValueError('core volume changed')
                comparisons.append(comparison(sid,by))
            write_csv(out/'air_summary.csv',allstats);write_csv(out/'air_comparison.csv',comparisons)
            status.update(overall='solved_air_compared_loss_uncalibrated',all_factor2_within_1pct=all(v['factor2_within_1pct_of_factor4'] for v in comparisons));save()
            if a.run:print('UPLOAD THIS ZIP:',shutil.make_archive(str(out),'zip',root_dir=out.parent,base_dir=out.name))
        else:status['overall']='prepared_not_solved';save()
    except Exception as exc:
        status.update(overall='failed',error=str(exc));save();print('FAILED:',exc,file=sys.stderr);return 1
    print('Finished:',status['overall']);return 0


if __name__=='__main__':raise SystemExit(main())
