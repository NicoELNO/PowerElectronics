"""Verify three-line cold connection using Würth's published electrical equivalent."""
import argparse
import csv
import hashlib
import itertools
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from concurrent.futures import ThreadPoolExecutor

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
SIM=ROOT/'simulation_FW'
sys.path.insert(0,str(SIM))
from coldplug_fw import build_case

PICO=9.173
INDUCTANCE=1.486
CORE_OHM=1082
FIT_COMMIT='1bee3b805fbf84138e07315c862fed2d44d68b33'

def write_rows(path, data):
    with path.open('w',newline='',encoding='utf-8-sig') as file:
        wr=csv.DictWriter(file,data[0]);wr.writeheader();wr.writerows(data)

def hotplug_source(work):
    # This fixture is part of the unmodified Group 15 handoff in simulation_FW/source.
    with zipfile.ZipFile(SIM/'source/reference_models.zip') as z:
        for n in z.namelist():
            if n.startswith('layout_e_bypass_selection/precharge/') and n.endswith('.py'):
                dest=work/Path(n).name
                dest.write_bytes(z.read(n))
    sys.path.insert(0,str(work));from hotplug import deck
    return deck

def bind(deck, inductance, cp, hot_resistance):
    # The local ES3D return and access route are independent extracted paths.
    # Always terminate Dfly at the actual terminal on the J1 side of the choke.
    def value(line, desired):
        x=line[0].split();x[3]=desired;return ' '.join(x)
    deck,n=re.subn(r'^Lfront\s+fw_lcon_core\s+raw[^\n]*',lambda m:value(m,f'{inductance:.12g}u'),deck,flags=re.M|re.I);assert n==1
    deck,n=re.subn(r'^Cfront\s+fw_lcon_pad1\s+raw[^\n]*',lambda m:value(m,f'{cp:.12g}p'),deck,flags=re.M|re.I);assert n==1
    deck,n=re.subn(r'^Rfw_winding\s+fw_lcon_pad1\s+fw_lcon_core[^\n]*',lambda m:value(m,f'{hot_resistance:.12g}m'),deck,flags=re.M|re.I);assert n==1
    def local(match):
        x=match[0].split();x[2]='fw_lcon_pad1';return ' '.join(x)
    deck,n=re.subn(r'^Dfly\s+\S+\s+\S+\s+dcatch[^\n]*',local,deck,flags=re.M|re.I);assert n==1
    # Remove any pre-bound copy of the electrical model's core-loss element.
    deck=re.sub(r'^R\S+\s+(?:fw_lcon_pad1\s+raw|raw\s+fw_lcon_pad1)\s+[^\n]*\n','',deck,flags=re.M|re.I)
    deck=deck.replace('\nRfw_winding','\nRvendor_loss fw_lcon_pad1 raw 1082\nRfw_winding',1)
    assert deck.count('Rvendor_loss')==1
    return deck

def main(args):
    out=args.out.resolve();out.mkdir(exist_ok=True,parents=True)
    w=args.work.resolve();w.mkdir(exist_ok=True,parents=True)
    params=json.loads(args.params.read_text(encoding='utf-8-sig'))
    assert params['board_sha256']==hashlib.sha256(args.board.read_bytes()).hexdigest()
    factory=hotplug_source(w)
    src=Path(shutil.which(args.ngspice) or args.ngspice).resolve()
    assert src.is_file(),src
    def case(spec,maxstep=.75,capture=False):
        name,vin,edge,lead,ind,cap,diode,dcorner,rdcr=spec
        job=w/'cases'/(name+'_'+str(maxstep)+'ns');job.mkdir(exist_ok=True,parents=True)
        circuit=bind(build_case(factory,params,(vin,edge,lead,ind,cap,diode,dcorner),maxstep,capture),ind,cap,rdcr)
        signature=hashlib.sha256(circuit.encode('latin1')).hexdigest()
        (job/'case.cir').write_text(circuit,encoding='latin1')
        cache=job/'result.json'
        if cache.exists():
            last=json.loads(cache.read_text())
            if last.get('deck_sha256')==signature and (not capture or (job/'wave.dat').is_file()):return last,job
        run=subprocess.run([str(src),'-b','-o','run.log','case.cir'],cwd=job,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        log=(job/'run.log').read_text(errors='replace');assert run.returncode==0 and not re.search('aborted|fatal error|doAnalyses:.*timestep',log,re.I),job
        row=dict(case=name,J1_line_V=vin,source_edge_us=edge,cable_nH=lead,winding_uH=ind,Cp_pF=cap,ES3D_Cjo_pF=diode,device_corner=dcorner,Rwinding_mohm=rdcr,Rp_ohm=1082,tmax_ns=maxstep)
        keys={'peak':'J1_peak_A','lcon_max':'winding_max_V','lcon_min':'winding_min_V','max_conn':'J1_max_V','max_raw':'RAW_max_V','diode_max':'catch_max_A','diode_min':'catch_min_A','bus_max':'bus_max_V','bus_min':'bus_min_V','above60_s':'above60_s','above250_s':'above250_s','vds1':'VDS1_V','vds2':'VDS2_V','vgs1':'VGS1_V','vgs2':'VGS2_V'}
        for k,col in keys.items():
            m=re.search(r'^'+k+r'\s*=\s*([-+.\deE]+)(?:\s+at\s*=\s*([-+.\deE]+))?',log,re.M|re.I)
            assert m,(job,k);row[col]=float(m[1])
            if k in ('peak','lcon_max','lcon_min'):row[col+'_time_s']=float(m[2])
        row['peak_absolute_winding_V']=max(abs(row['winding_min_V']),abs(row['winding_max_V']))
        row['rating_margin_V']=250-row['peak_absolute_winding_V']
        row['deck_sha256']=signature
        cache.write_text(json.dumps(row));return row,job
    hot=params['guard_component']['R_winding_125C_mohm']
    grid=[]
    for v in (40,50,60):
        for edge,lead in itertools.product((.01,.1,1.),(20,100,300,1000)):
            for ind,cap,diode in itertools.product((1.275,1.725),(PICO/2,PICO,2*PICO),(70,190)):
                grid.append((f'{v}V_{len(grid):03}',v,edge,lead,ind,cap,diode,'high',hot))
            grid.append((f'{v}V_{len(grid):03}',v,edge,lead,INDUCTANCE,PICO,110,'typ',hot))
    with ThreadPoolExecutor(args.jobs) as pool:rows=[a for a,_ in pool.map(case,grid)]
    write_rows(out/'vendor_grid.csv',rows)
    names={c[0]:c for c in grid}
    checks={}
    for v in (40,50,60):
        vs=[r for r in rows if r['J1_line_V']==v]
        for metric in ('winding_max_V','winding_min_V','J1_peak_A'):
            winner=(min if metric=='winding_min_V' else max)(vs,key=lambda r:r[metric])
            orig=names[winner['case']]
            checks[f'{v}V_{metric}']=(f'{v}V_{metric}',*orig[1:])
    for tag,lead,old,legal in [('original_winding',300,1.8,1.725),('original_current',100,1.08,1.275)]:
        for v in (40,50,60):
            for suffix,ind,cap in [('historical_values',old,30),('WE_tolerance',legal,2*PICO)]:
                name=f'{tag}_{v}V_{suffix}';checks[name]=(name,v,.01,lead,ind,cap,190,'high',hot)
    wave=out/'witness';wave.mkdir(exist_ok=True)
    def refine(s):
        spec,step=s;r,j=case(spec,step,step==.12)
        if step==.12:
            d=wave/spec[0];d.mkdir(exist_ok=True,parents=True)
            for name in ('case.cir','run.log'):shutil.copyfile(j/name,d/name)
            import numpy as np
            data=np.loadtxt(j/'wave.dat',skiprows=1)
            extrema=[]
            for col in range(1,data.shape[1]):extrema.extend((np.argmax(data[:,col]),np.argmin(data[:,col])))
            idx=np.unique(np.r_[np.arange(0,len(data),max(1,len(data)//1000)),extrema,np.flatnonzero(data[:,0]<.75e-6)[::8]])
            np.savetxt(d/'waveform.csv',data[idx],delimiter=',',fmt='%.10g',header='t_s,winding_V,LFIL1_V,J1_A,J1_V,RAW_V,catch_A,bus_V',comments='')
        return r
    with ThreadPoolExecutor(args.jobs) as pool:refined=list(pool.map(refine,itertools.product(checks.values(),(.75,.375,.12))))
    write_rows(out/'vendor_witnesses.csv',refined)
    result={'board_sha256':params['board_sha256'],'vendor_library_commit':FIT_COMMIT,'grid_cases':len(grid),'matched_refinement_cases':len(refined),'lines':{}}
    for v in (40,50,60):
        vs=[r for r in rows+refined if r['J1_line_V']==v and 'historical_values' not in r['case']]
        result['lines'][str(v)]={k:(min if k in ('winding_min_V','rating_margin_V') else max)(vs,key=lambda r:r[k]) for k in ('J1_peak_A','winding_max_V','winding_min_V','above60_s','above250_s','rating_margin_V')}
    (out/'vendor_summary.json').write_text(json.dumps(result,indent=2))
    print([(v, r['J1_peak_A']['J1_peak_A'],r['winding_max_V']['winding_max_V']) for v,r in result['lines'].items()],flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--ngspice',default=os.getenv('NGSPICE') or shutil.which('ngspice_con') or 'ngspice')
    p.add_argument('--params',type=Path,default=ROOT/'extraction_FW/results/routed.json')
    p.add_argument('--board',type=Path,default=ROOT/'Group15_FullBridge.kicad_pcb')
    p.add_argument('--out',type=Path,default=HERE/'results');p.add_argument('--work',type=Path,default=Path(tempfile.gettempdir())/'group15-fw-vendor-plug')
    p.add_argument('--jobs',type=int,default=2);main(p.parse_args())
