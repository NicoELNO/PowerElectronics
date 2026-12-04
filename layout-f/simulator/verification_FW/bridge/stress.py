"""Regenerate and replay Layout FW two-pulse/full half-bridge stress fixtures.

prepare needs the released Layout E 'simulation' directory; run only needs the
prepared cases and ngspice 47. See README.md for operating conditions.
"""
from pathlib import Path
import argparse, csv, json, os, re, shutil, subprocess
from concurrent.futures import ThreadPoolExecutor
import numpy as np
from recovery_edges import recovery_edges
from stress_cache import case_inputs, case_lock, certify, execution_programs, publish, reuse
here=Path(__file__).resolve().parent

def matrix(path):
 def one(name):
  with (path/name).open() as f:rows=list(csv.reader(f));return rows[0][1:],np.array([r[1:] for r in rows[1:]],float)
 k,l=one('partial_nH.csv');_,r=one('dc_resistance_mohm.csv');return k,l,r

def copper(gs,storage,temperature,revision):
 keys,L,R=storage;names=list(gs);Q=np.zeros((len(names),len(keys)))
 for i,n in enumerate(names):
  for x in gs[n][2]:Q[i,keys.index(x)]+=1
 hl=Q@L@Q.T+np.eye(len(names))*.015;hr=Q@R@Q.T*.001*(1+.00393*(temperature-20));out=[f'* Layout {revision} extracted copper. Series groups are projected as Q L Q^T and Q R Q^T.']
 for i,n in enumerate(names):
  a,b,_=gs[n];out.extend([f'Lpc{n} {a} in{n} {hl[i,i]:.8f}n',f'Rlk{n} {a} in{n} 1meg',f'Vcs{n} in{n} r{n} 0']);prev='r'+n
  for j,other in enumerate(names):
   if abs(hr[i,j])<1e-8:continue
   node=f'r{n}x{j}';out.append(f'Hr{n}_{other} {prev} {node} Vcs{other} {hr[i,j]:.9g}');prev=node
  out.append(f'Rlink{n} {prev} {b} 1u')
  for j in range(i):
   k=hl[i,j]/(hl[i,i]*hl[j,j])**.5
   if abs(k)>1e-7:out.append(f'Kc{n}_{names[j]} Lpc{n} Lpc{names[j]} {k:.8g}')
 return '\n'.join(out)

def source(v,z):
 # The external 20 mΩ / 100 nH test lead is inherited from E. Preserve its location outside J1.
 part=z['guard_component']
 # Use the Würth 74436410150 high-frequency equivalent with the DC winding
 # at its maximum 125 °C value. The original 1.5 µH lossless sensitivity is summarized separately.
 lines=[f'Vinput term c1n {v}', 'Rline term term2 20m','Lline term2 j1 100n',
        f'RaccessF j1 jg {part["R_PCB_125C_mohm"]+part["R_joints_assumed_mohm"]}m',
        f'LaccessF jg xguard {z["connector_loop_nh"]}n',
        f'RwindF xguard xwind {part["R_winding_125C_mohm"]}m',
        'LconF xwind raw 1.486u','CwindF xguard raw 9.173p','RcoreF xguard raw 1082',
        f'LcatchF raw xcatch {z["catch_loop_nh"]}n','DcatchF xcatch xguard DESFW',
        '.model DESFW D(Is=12n N=1.6 Rs=.028 Cjo=110p Vj=.8 M=.5 Tt=20n BV=200 IBV=1m)',
        'RpreF raw feed 10',f'RclosedF raw xbyp {z["bypass_mohm"]}m',
        f'LclosedF xbyp feed {z["bypass_loop_nh"]}n','VreverseF feed pa 0.045',
        f'RfiltF pa xfilt {z["filter_mohm"]}m',f'LfiltF xfilt bus {6800+z["filter_loop_nh"]}n']
 # Full 3x3 film PCB coupling, with packaged capacitor + resistor ESL added only to the diagonal.
 m=np.array(z['film_pcb_matrix_nh'])+np.diag(z['film_component_esl_nh']);
 for i,(l,r) in enumerate(zip(np.diag(m),z['film_trace_mohm']),1):
  lines.extend([f'LfilmF{i} pa lp{i} {l:.9f}n',f'RfilmF{i} lp{i} cp{i} {35+r:.7f}m',f'CfilmF{i} cp{i} c1n 10u ic={v-.045}']);
  for j in range(1,i):lines.append(f'KfilmF{i}{j} LfilmF{i} LfilmF{j} {m[i-1,j-1]/(l*m[j-1,j-1])**.5:.9g}')
 return '\n'.join(lines)

def prepare(args):
 e=Path(args.layout_e);out=Path(args.output);z=json.loads(Path(args.routed).read_text());m=Path(args.mesh);st=json.loads((m/'manifest.json').read_text());mh=st['board_sha256'];assert mh==z['board_sha256'],(mh,z['board_sha256']);group='edge_mesh' if st['energy_iterations'] else 'dc_mesh';old=matrix(e/'extraction'/group);fitted=matrix(m); families=['recovery','fitted_SS14'] if group=='dc_mesh' else ['field_sensitivity','slew_convergence'];
 for family in families:
  for original in sorted((e/'cases'/family).glob('*/case.cir')):
   # Keep converged released witnesses. All-hot unscored recovery is covered by fitted SS14 or numerical history.
   status=json.loads((original.parent/'status.json').read_text());
   if not status.get('end_s') or status['end_s']<5.6499e-6 or status['measure_error']:continue
   s=original.read_text(encoding='latin1');match=re.search(r'^\* Layout E extracted copper\..*?\n(?!(?:Lpc|Rlk|Vcs|Hr|Rlink|Kc))',s,re.S|re.M);assert match,original
   oldnet=match[0].rstrip('\n');g={}
   for n,a in re.findall(r'^Lpc(\w+) (\w+) ',oldnet,re.M):
    b=re.search(r'^Rlink'+n+r' \w+ (\w+) 1u',oldnet,re.M)[1];i=n[1:];seq=['U'+i,'Y'+i] if n.startswith('F') else ['ZH'+i,'ZM'+i,'ZL'+i] if n.startswith('Z') else [n];g[n]=(a,b,seq)
   temp=next(t for t in (100,27,25) if oldnet==copper(g,old,t,'E'))
   for vv in ([40,50,60] if (family=='fitted_SS14' and original.parent.name in ['A_125_2_2_2_mirror','B_125_4_2_2_allhot']) else [60]):
    p=out/f'{vv}V'/family/original.parent.name;p.mkdir(parents=True,exist_ok=True);new=s[:match.start()]+copper(g,fitted,temp,'FW')+'\n'+s[match.end():];new=new.replace('Vinput term c1n 60\nRline term term2 20m\nLline term2 bus 100n',source(vv,z));assert 'RclosedF' in new
    for n in ['Cbulk','Cc5','Cc6']:new=re.sub('(?m)^('+n+r' [^\n]*ic=)60',lambda a:a[1]+str(vv-.045),new)
    new=re.sub(r'^\* Layout E board SHA256 [a-z0-9]+',f'* Layout FW board SHA256 {mh}',new,flags=re.M);new=new.replace('Group 15 bridge Layout E','Group 15 bridge Layout FW');new=new.replace("* The input source/ceramics use the same values as the archived bridge replay.","* FW filtered, precharged input including three damped branches; original bridge MLCC values.")
    with case_lock(p):
     publish(p/'case.cir',new.replace('\n',os.linesep).encode('latin1'))
     for support in [*original.parent.glob('*.lib'),original.parent/'.spiceinit']:
      if support.exists():publish(p/support.name,support.read_bytes())

def run(args):
 out=Path(args.output).resolve();binary=shutil.which(args.ngspice) or str(Path(args.ngspice).resolve());base=out/'bridge_forced_results.csv'
 programs=execution_programs(binary)
 def run_native(p):
  text=p.read_text(encoding='latin1');mh=re.search(r'Layout FW board SHA256 ([0-9a-f]+)',text)[1];folder=p.parent;stat=[folder.parent.parent.name,folder.parent.name,folder.name,mh];prefix=p.parent.name
  fine=[]
  for k in range(3):
   if k==0:mode='original';deck=p
   elif k==1:mode='gear';s=re.sub(r'method=(?:trap|gear)','method=gear',text,flags=re.I);s=re.sub(r'(?im)^(\.tran\s+)\.1n(\s+\S+\s+\S+\s+)\.1n',r'\g<1>.05n\g<2>.05n',s);deck=folder/'retry_gear.cir';deck.write_text(s,encoding='latin1')
   else:mode='klu';s=s.replace('.control\nrun','.control\noption klu\nrun');deck=folder/'retry_klu.cir';deck.write_text(s,encoding='latin1')
   ld=folder/(mode+'.log');rc=subprocess.run([binary,'-b','-o',ld.name,deck.name],cwd=folder,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL);log=ld.read_text(errors='replace');end=re.search(r'end_time\s*=\s*([-+\d.eE]+)',log);fine.append(mode)
   if rc.returncode==0 and end and float(end[1])>=5.6499e-6 and not re.search('timestep too small|simulation\\(s\\) aborted|fatal error|^error:',log,re.I|re.M):break
   partial=folder/'traces.dat'
   if partial.is_file():shutil.copyfile(partial,folder/(mode+'.partial.dat'))
  else:
   row=stat+['incomplete','/'.join(fine)]+['']*13;(folder/'stress_result.json').write_text(json.dumps(row));return row
  t=np.loadtxt(folder/'traces.dat');dt=np.diff(t[:,0]);mask=dt>5e-15
  devices=('Q1','Q2') if 'LpcV1 bus' in text else ('Q3','Q4') if 'LpcV3 bus' in text else None
  if not devices:raise ValueError(f'Unknown half-bridge mapping in {p}')
  recovery_edges(t,float(stat[0][:-1]),devices,mh,folder)
  def slew(cols):return max(np.max(np.diff(t[:,jj])[mask]/dt[mask]*1e-9) for jj in cols)
  r=[t[-1,0],t[:,1:3].max(),t[:,3:5].max(),t[:,5:7].min(),t[:,5:7].max(),t[:,9:11].max(),t[:,13:15].max(),slew([3,4]),slew([1,2]),max(np.max(np.interp(t[:,0]+1e-9,t[:,0],t[:,j])-t[:,j]) for j in [3,4]),t[:,33].min() if t.shape[1]>=37 else '',t[:,34].max() if t.shape[1]>=37 else '',t[:,34].min() if t.shape[1]>=37 else ''];
  # Decimated traces for inspection plus every extremum and derivative witness; full samples regenerate from each saved deck.
  inds=set(np.arange(0,len(t),max(1,len(t)//400)).tolist());inds.update([len(t)-1]);
  for j in range(1,15):inds.update([np.argmax(t[:,j]),np.argmin(t[:,j])]);
  for j in range(1,5):inds.add(np.where(mask)[0][np.argmax(np.diff(t[:,j])[mask]/dt[mask])]);
  np.savetxt(folder/'waveform.csv',t[sorted(inds),:15],delimiter=',',fmt='%.8e',header='t_s,Vds_die_H,Vds_die_L,Vds_lead_H,Vds_lead_L,Vgs_die_H,Vgs_die_L,Vgs_lead_H,Vgs_lead_L,Vblock_H,Vblock_L,Vseries_H,Vseries_L,Vfree_H,Vfree_L',comments='');(folder/'traces.dat').unlink();print('/'.join(stat[:3]),mode,round(r[1],3),flush=True);row=stat+['complete','/'.join(fine)]+r;(folder/'stress_result.json').write_text(json.dumps(row));return row
 def simulate(p):
  with case_lock(p.parent):
   inputs=case_inputs(p)
   row=reuse(p.parent,inputs,programs)
   if row is not None:
    print('/'.join(row[:3]),'verified prior replay',flush=True)
    return row
   row=run_native(p)
   certify(p.parent,row,inputs,programs)
   return row
 paths=sorted(out.glob('*V/*/*/case.cir'),key=lambda p:(0 if p.parent.parent.parent.name=='60V' else 1,0 if p.parent.name in ['A_25_4_2_2','B_125_4_2_2_allhot','A_125_2_2_2_mirror'] else 1,str(p)))
 if args.families:paths=[p for p in paths if p.parent.parent.name in args.families.split(',')]
 with ThreadPoolExecutor(args.jobs) as pool:list(pool.map(simulate,paths))
 rows=[json.loads(p.read_text()) for p in sorted(out.glob('*V/*/*/stress_result.json'))]
 with base.open('w',newline='') as f:w=csv.writer(f);w.writerow(['Vin','fixture','name','board_sha256','convergence','solver_attempts','end_s','die_Vds_max_V','lead_Vds_max_V','die_Vgs_min_V','die_Vgs_max_V','block_reverse_V','freewheel_reverse_V','lead_max_rising_V_per_ns','die_max_rising_V_per_ns','lead_rising_1ns_window_V_per_ns','driver_HS_min_V','driver_HB_HS_max_V','driver_HB_HS_min_V']);w.writerows(rows)
if __name__=='__main__':
 pa=argparse.ArgumentParser(description=__doc__);cmd=pa.add_subparsers(dest='cmd',required=True);p=cmd.add_parser('prepare');p.add_argument('--layout-e',required=True);p.add_argument('--routed',required=True);p.add_argument('--mesh',required=True);p.add_argument('--output',default='cases');p=cmd.add_parser('run');p.add_argument('--ngspice',default='ngspice');p.add_argument('--jobs',type=int,default=3);p.add_argument('--families',help='Comma-separated fixtures for a partial replay.');p.add_argument('--output',default='cases');args=pa.parse_args();(prepare if args.cmd=='prepare' else run)(args)

