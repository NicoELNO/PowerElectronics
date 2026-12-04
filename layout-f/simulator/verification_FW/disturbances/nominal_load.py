"""Build and rerun the three nominal 4 ms load excursions from calibrated regulated case files."""
import argparse,csv,hashlib,re,shutil,subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import numpy as np
from make_line import physical_raw_endpoints
HERE=Path(__file__).resolve().parent
def make(source,dest):
    deck=physical_raw_endpoints(source.read_text(encoding='latin-1').split('.control')[0])
    assert re.search(r'^Racc_top\s+\S+\s+\S+\s+37999\.2(?:0*)$',deck,re.M)
    assert re.search(r'^Rf1\s+\S+\s+\S+\s+38000$',deck,re.M)
    assert 'Racc_leak ' not in deck,'The nominal precision integrator should not have a parallel resistor'
    assert all(t in deck for t in ['Xtl431 ','Gacc ','Racc_trim ','Rfw_winding fw_lcon_pad1'])
    deck=deck.replace(deck.splitlines()[0],'Layout FW | nominal two-loop converter 5 A release, 4 ms open, 5 A return')
    deck,n=re.subn(r'^Bload out s0 I=5$','Bload out s0 I=(time>20.00125m && time<24.00125m ? 1e-9*V(out,s0):5)',deck,flags=re.M)
    assert n==1
    deck=re.sub(r'^\s*\.tran[^\n]*',r'\n.tran 60n 32.00125m 18.9m 55n uic',deck,flags=re.M|re.I)
    deck=re.sub(r'^\.save[^\n]*\n','',deck,flags=re.M|re.I)
    deck+="""
.save v(out) v(mem) v(guarded) i(vprobe)
.control
set numdgt=12
run
let last=time[length(time)-1]
print last
meas tran j2before avg v(out) from=19.97125m to=20.00125m
meas tran peak_release max v(out) from=20.00125m to=24.00125m
meas tran return_v_min min v(out) from=24.00125m to=32.00125m
meas tran event_fault max v(mem) from=20.00125m to=32.00125m
meas tran precondition_start avg v(out) from=19.45m to=19.55m
meas tran precondition_end avg v(out) from=19.85m to=19.95m
linearize v(out) v(mem)
set wr_singlescale
wrdata load_uniform.dat v(out) v(mem)
quit
.endc
.end
"""
    dest.mkdir(parents=True,exist_ok=True)
    (dest/'case.cir').write_text(deck,encoding='latin-1')
    for f in ('reference.lib','spice.rc','.spiceinit'):
        if (source.parent/f).is_file():shutil.copy2(source.parent/f,dest/f)

def read_one_load(case, saved_waveform):
    log=(case/'run.log').read_text(encoding='latin-1')
    m={s[1]:float(s[2]) for s in re.finditer(r'^([a-z0-9_]+)\s*=\s*([-+.\deE]+)',log,re.M)}
    if m.get('last',0)<.032001 or any(n not in m for n in ('j2before','peak_release','return_v_min','event_fault')):
        raise ValueError(f'Incomplete load disturbance: {case}')
    t,j2,latch=np.loadtxt(case/'load_uniform.dat').T
    indices=np.flatnonzero(t>=.0199)[::8]
    if indices[-1]!=len(t)-1:indices=np.append(indices,len(t)-1)
    saved_waveform.parent.mkdir(parents=True,exist_ok=True)
    np.savetxt(saved_waveform,np.c_[t[indices],j2[indices],latch[indices]],delimiter=',',header='time_s,J2_V,latch_V',comments='',fmt='%.12g')
    return m

def collect(decks,out):
    summaries=[];wf=out/'load_waveforms';wf.mkdir(parents=True,exist_ok=True)
    for v in (40,50,60):
        m=read_one_load(decks/str(v),wf/f'{v}.csv')
        summaries.append({'line_V':v,'release_ms':20.00125,'restore_ms':24.00125,**m})
    with (out/'load.csv').open('w',newline='',encoding='utf-8-sig') as file:
        writer=csv.DictWriter(file,fieldnames=summaries[0]);writer.writeheader();writer.writerows(summaries)
    return summaries

def simulate(exe,decks,workspace,out,workers):
    def one(volts):
        src=decks/str(volts);dst=workspace/str(volts);dst.mkdir(parents=True,exist_ok=True)
        for f in ('case.cir','reference.lib','.spiceinit','spice.rc'):
            if (src/f).is_file() and (src/f).resolve()!=(dst/f).resolve():shutil.copyfile(src/f,dst/f)
        subprocess.run([str(exe),'-b','-o','run.log','case.cir'],cwd=dst,check=True)
    with ThreadPoolExecutor(max(1,workers)) as pool:list(pool.map(one,(40,50,60)))
    return collect(workspace,out)
if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--regulated-root',type=Path);parser.add_argument('--ngspice',type=Path)
    parser.add_argument('--decks',type=Path,default=HERE/'nominal_load_cases')
    parser.add_argument('--work',type=Path,required=True);parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--workers',type=int,default=2);args=parser.parse_args()
    if args.regulated_root:
        for v in (40,50,60):make(args.regulated_root/str(v)/'case.cir',args.decks/str(v))
    if args.ngspice:
        simulate(args.ngspice.resolve(),args.decks,args.work,args.out,args.workers)
