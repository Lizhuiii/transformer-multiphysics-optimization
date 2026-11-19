from pathlib import Path
import csv,json,math,hashlib,argparse,numpy as np
repo=Path(__file__).resolve().parents[1]
p=argparse.ArgumentParser(description='Diagnose peak elements and fixed-probe piecewise-constant fields; not a boundary-convergence proof.')
p.add_argument('--run-dir',type=Path,required=True)
a=p.parse_args();root=a.run_dir
manifest=json.loads((repo/'data/air50_sources.json').read_text())
from run_member_a_air_check import all_case_hashes
for label,expected in manifest['case_sha256'].items():
 sid,factor=label.split('/')
 if all_case_hashes(root/factor/sid)!=expected:raise ValueError('raw case changed: '+label)
def rows(p):
 with p.open(encoding='utf-8-sig') as f:return list(csv.DictReader(f))
peakrows=[];probes=[];summary=[]
for sid in ('S001','S002','S003','S004','S005'):
 vals={}
 for factor in (1,2,4):
  case=root/f'margin_{factor}'/sid;g=json.loads((case/'design.json').read_text())['geometry']
  core=rows(case/'export/core_centroids.csv');peak=max(core,key=lambda x:float(x['Bmag_T']));corners=[(x,y) for w in (g['left_window'],g['right_window']) for x in (w[0],w[2]) for y in (w[1],w[3])]
  dist=min(math.hypot(float(peak['x_m'])-x,float(peak['y_m'])-y) for x,y in corners)
  peakrows.append(dict(sample_id=sid,air_margin_factor=factor,element_id=int(peak['element_id']),B_max_T=float(peak['Bmag_T']),x_m=float(peak['x_m']),y_m=float(peak['y_m']),area_mm2=float(peak['area_m2'])*1e6,nearest_window_corner_distance_mm=dist*1000))
  if factor==1:continue
  nodes={int(v['id']):[float(v['x']),float(v['y'])] for v in rows(case/'export/mesh_nodes.csv')};ele=rows(case/'export/mesh_elements.csv');ids=[int(v['element_id']) for v in core];tri=np.array([[nodes[int(ele[k-1][n])] for n in ('n1','n2','n3')] for k in ids]);a=tri[:,0];u=tri[:,1]-a;v=tri[:,2]-a;cross=lambda x,y:x[:,0]*y[:,1]-x[:,1]*y[:,0];det=cross(u,v);out=[]
  if np.any(np.abs(det)<1e-20):raise ValueError('degenerate exported triangle')
  recorded=np.array([[float(c['x_m']),float(c['y_m'])] for c in core])
  if not np.allclose(tri.mean(axis=1),recorded,rtol=0,atol=2e-9):raise ValueError('centroid/mesh mismatch')
  if not np.allclose(np.abs(det)/2,np.array([float(c['area_m2']) for c in core]),rtol=2e-5,atol=2e-12):raise ValueError('area/mesh mismatch')
  for wi,w in enumerate((g['left_window'],g['right_window'])):
   for ix,x in enumerate((w[0],w[2])):
    for iy,y in enumerate((w[1],w[3])):
     for d in (.0005,.001,.002):
      # Asymmetric x/y offsets avoid the exact diagonal through corner triangles.
      point=np.array([x+(-1 if ix==0 else 1)*d,y+(-1 if iy==0 else 1)*.73*d]);z=point-a;s=cross(z,v)/det;t=cross(u,z)/det;hit=np.where((s>=-1e-7)&(t>=-1e-7)&(s+t<=1+1e-7))[0]
      if len(hit)!=1:raise ValueError((sid,factor,point.tolist(),len(hit)))
      k=int(hit[0]);value=float(core[k]['Bmag_T']);out.append(value)
      probes.append(dict(sample_id=sid,air_margin_factor=factor,window_index=wi,corner_x_side=ix,corner_y_side=iy,horizontal_offset_mm=d*1000,vertical_offset_mm=.73*d*1000,x_m=point[0],y_m=point[1],element_id=ids[k],B_piecewise_constant_T=value))
  vals[factor]=out
 err=np.abs(np.array(vals[2])-vals[4])/vals[4]*100
 summary.append(dict(sample_id=sid,probe_count=24,max_fixed_probe_difference_percent=float(max(err)),median_fixed_probe_difference_percent=float(np.median(err)),probes_exceeding_1pct=int(sum(err>1))))
print(json.dumps(summary,indent=2))
out=repo/'data/air_mesh_diagnosis';out.mkdir(exist_ok=True)
for name,data in [('peak_locations.csv',peakrows),('fixed_probes.csv',probes),('fixed_probe_summary.csv',summary)]:
 with (out/name).open('w',encoding='utf-8-sig',newline='') as f:
  w=csv.DictWriter(f,fieldnames=list(data[0]));w.writeheader();w.writerows(data)
provenance=dict(source_air50_manifest_sha256=hashlib.sha256((repo/'data/air50_sources.json').read_bytes()).hexdigest(),analysis_script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),verified_raw_case_hashes=150,raw_cases=15,fixed_probe_values=240,fixed_probe_comparisons=120,probe_horizontal_offsets_mm=[0.5,1,2],probe_vertical_offset_ratio=0.73,probe_rule='offset into core from each of eight window corners; no smoothing; unique containing triangle',boundary_criterion_changed=False,boundary_criterion_passed=False,new_FEMM_solves=0,causal_boundary_error_isolated=False)
provenance['output_sha256']={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in out.glob('*.csv')}
(out/'sources.json').write_text(json.dumps(provenance,indent=2),encoding='utf-8')
