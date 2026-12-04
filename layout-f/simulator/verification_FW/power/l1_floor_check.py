"""Fit the two documented hot L1 bias floors and replay the high-line overload with the same initial physical current."""
import argparse
import csv
import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path

import numpy as np
from scipy.optimize import brentq, root

OUT=Path(__file__).resolve().parent


def fit(out=OUT):
    l0=10.8
    ibias=(6.50,8.50)
    target=(9.72,9.14)
    def errors(vec):
        x1,x2,b,c=vec
        x=np.array([x1,x2])
        return [*(x+b*x**3+c*x**5-ibias),*(l0/(1+3*b*x**2+5*c*x**4)-target)]
    res=root(errors,[6.27,8.0,.00094,-1e-8],tol=1e-12)
    assert res.success and max(abs(np.asarray(errors(res.x))))<1e-11
    x1,x2,b,c=map(float,res.x);old=.000942753290542676
    def direct(i,b,c):
        x=brentq(lambda p:p+b*p**3+c*p**5-i,0,20)
        return x,l0/(1+3*b*x*x+5*c*x**4),l0*x*1e-6/(6*71e-6)
    def row(test,law,b,c):
        x,inc,B=direct(test,b,c)
        return dict(model=law,bias_A=test,phi_state_A=x,incremental_uH=inc,B_T_on_Amin=B)
    rows=[row(i,law,b1,c1) for i in [0.,5.,6.5,8.5] for law,b1,c1 in [('released cubic',old,0),('exact two-floor law',b,c)]]
    out.mkdir(parents=True,exist_ok=True)
    with (out/'L1_hot_floor_fit.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=rows[0]);w.writeheader();w.writerows(rows)
    grid=np.linspace(0,8.5,8501)
    numeric=[(i,direct(i,old,0)[1]-direct(i,b,c)[1]) for i in grid]
    report=dict(L0_uH=l0,cubic_beta_per_A2=b,quintic_gamma_per_A4=c,positive_slope_through_10A=bool(1+3*b*10**2+5*c*10**4>0),
                difference_old_minus_exact_min_uH=min(v for _,v in numeric),difference_old_minus_exact_max_uH=max(v for _,v in numeric),
                source='Group15_PCB_Revision_Handoff_2026-11-23.zip / Group15_PCB_Revision/Verification_and_delivery.md, hot ETD29 bias checks')
    (out/'L1_hot_floor_fit.json').write_text(json.dumps(report,indent=2))
    return b,c


def run(parent,binary,out=OUT):
    b,c=fit(out);case=out/'L1_60V_exact_fit_overload';case.mkdir(exist_ok=True)
    base=(parent/'case.cir').read_text(encoding='latin1')
    for lib in [*parent.glob('*.lib'),parent/'.spiceinit',parent/'spice.rc']:
        if lib.exists():shutil.copyfile(lib,case/lib.name)
    old=.000942753290542676; d=base
    d,n=re.subn(r'(?im)^(Bchoke\s+\S+\s+\S+\s+)I=V\(phi\)\+[.\de+\-]+\*V\(phi\)\^3\s*\n',
                rf'\g<1>I=V(phi)+({b:.16g})*V(phi)^3+({c:.16g})*V(phi)^5\n',d);assert n==1
    def initial(m):
        x=float(m[2]);i=x+old*x**3;y=brentq(lambda q:q+b*q**3+c*q**5-i,0,10)
        return m[1]+f'{y:.15g}'
    d,n=re.subn(r'(?im)^(Cflux\s+phi\s+0\s+1\s+ic=)([.\de+\-]+)',initial,d);assert n==1
    (case/'case.cir').write_text(d,encoding='latin1')
    subprocess.run([binary,'-b','-o','run.log','case.cir'],cwd=case,check=True,stdout=subprocess.DEVNULL,
                   creationflags=getattr(subprocess,"BELOW_NORMAL_PRIORITY_CLASS",0))
    return score(parent,case,out)


def score(parent,case,out=OUT):
    keys=['eng_peak_output_current','eng_peak_flux_state','eng_peak_shunt_a','eng_guard_min','event_fault','comparator_at','latch_at']
    logs=[('two_floor',case/'run.log')]
    if (parent/'run.log').exists():logs.insert(0,('conservative_cubic',parent/'run.log'))
    rows=[]
    for model,path in logs:
        s=path.read_text(errors='replace');metrics={k:float(v) for k,v in re.findall(r'(?im)^(\w+)\s*=\s*([-.+\deE]+)',s)}
        if re.search(r'aborted|fatal error|doAnalyses:.*timestep',s,re.I):raise ValueError(f'Aborted overload: {path}')
        if model=='conservative_cubic' and 'eng_peak_output_current' not in metrics:continue
        assert all(k in metrics for k in keys) and metrics['event_fault']>4
        folder=path.parent
        deck=(folder/'case.cir').read_bytes()
        pcb=re.search(rb'(?i)board sha256 ([a-f0-9]{64})',deck)
        rows.append(dict(input_V=60,model=model,board_sha256=pcb[1].decode() if pcb else '',
                         simulation_sha256=hashlib.sha256(deck+(folder/'reference.lib').read_bytes()).hexdigest(),
                         **{k:metrics[k] for k in keys},max_before_latch_A=metrics.get('peak_before_latch',''),
                         max_before_gate_block_A=metrics.get('peak_before_block',''),
                         current_headroom_to_8p50_A=8.5-metrics['eng_peak_output_current'],
                         max_L1_B_T=10.8e-6*metrics['eng_peak_flux_state']/(6*71e-6)))
    with (out/'L1_floor_overload_comparison.csv').open('w',newline='') as f:
        wr=csv.DictWriter(f,fieldnames=rows[0]);wr.writeheader();wr.writerows(rows)
    print(rows)
    return rows


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--overload60',type=Path);p.add_argument('--ngspice',default='ngspice')
    p.add_argument('--out',type=Path,default=OUT)
    args=p.parse_args()
    if args.overload60:run(args.overload60.resolve(),str(Path(shutil.which(args.ngspice) or args.ngspice).resolve()),args.out.resolve())
    else:fit(args.out.resolve())
