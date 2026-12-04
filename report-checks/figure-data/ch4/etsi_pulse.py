"""Reproduce the final-board cold-charge pulse-width screen in Chapter 4.

Usage: python3 etsi_pulse.py --release file.zip --output run_dir
With no --release the plot uses the reduced data saved beside this script.
"""
from pathlib import Path
import argparse, csv, re, zipfile, subprocess
from concurrent.futures import ThreadPoolExecutor
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
ROOT=Path(__file__).resolve().parent
TEST=(40,40.5,48,50,57,60)
def shortest_name(value):return f'{value:g}'
def simulate(line,net,root):
    target=root/f'plug_{line:g}';target.mkdir(parents=True,exist_ok=True)
    net=re.sub(r'^Vj j1 0 PWL\(0 0 0.01u 60\)$',f'Vj j1 0 PWL(0 0 0.01u {line:g})',net,flags=re.M)
    net=re.sub(r'(?im)^\s*\.tran[^\n]*',r'\n.tran 0.2u 12m 0 0.2u uic',net,count=1)
    net=net[:net.index('.control')]+'''.control
set numdgt=12
set wr_singlescale
run
let source=-i(vj)
wrdata charge.dat source
quit
.endc
.end
'''
    (target/'charge.cir').write_text(net)
    with (target/'charge.log').open('w') as f:subprocess.run(['ngspice','-b','charge.cir'],cwd=target,check=True,stdout=f,stderr=subprocess.STDOUT)
    t,i=np.loadtxt(target/'charge.dat',unpack=True)
    if t[-1]<.01199:raise RuntimeError('Incomplete charge replay')
    # Maximum elapsed span from first upward to last downward crossing = conservative
    # one-pulse envelope during the small initial ringing (Annex C.2).
    output=[]
    for level in np.unique(np.r_[np.geomspace(.01,.9999*max(i),430),1.25]):
        idx=np.flatnonzero(i>=level)
        if not len(idx) or idx[0]==0 or idx[-1]+1>=len(t):continue
        lo,hi=idx[0],idx[-1]; start=np.interp(level,i[lo-1:lo+1],t[lo-1:lo+1])
        end=np.interp(level,i[hi:hi+2][::-1],t[hi:hi+2][::-1])
        output.append((line,level,1e3*(end-start),level/1.25))
    return output
def plot(out):
    d=np.genfromtxt(out/'pulse_widths.csv',delimiter=',',names=True)
    guide=np.genfromtxt(ROOT/'etsi_figure4.csv',delimiter=',',names=True)
    plt.rcParams.update({'font.size':9,'axes.spines.top':False,'axes.spines.right':False,'pdf.fonttype':42})
    fig,ax=plt.subplots(figsize=(6.3,2.9),layout='constrained')
    ax.axvspan(.024,.1,color='.93')
    ax.plot(guide['width_ms'],guide['ratio'],c='.12',ls='--',lw=1.3,label='ETSI Fig. 4 (digitised)')
    for line,color in [(40.5,'#205779'),(48,'#ae5726'),(57,'#247357')]:
        case=d[d['input_V']==line];ax.plot(case['width_ms'],case['ratio'],label=f'{line:g} V',lw=1.55,c=color)
    ax.set(xscale='log',yscale='log',xlim=(.025,10),ylim=(.10,75),xlabel='Pulse width at the indicated current level (ms)',ylabel=r'J1 current / 1.25 A')
    ax.set_xticks([.03,.1,.3,1,3,10],labels=['0.03','0.1','0.3','1','3','10']);ax.set_yticks([.1,1,5,10,48],labels=['0.1','1','5','10','48'])
    ax.text(.051,.16,'Outside ETSI\ntime range',ha='center',fontsize=9)
    ax.grid(which='major',axis='y',color='.87',lw=.6);ax.legend(loc='lower left',bbox_to_anchor=(0,1.0),ncol=4,frameon=False,fontsize=9)
    fig.savefig(out/'fw8_etsi_final.pdf',bbox_inches='tight',pad_inches=.05)
def main():
    parser=argparse.ArgumentParser(description=__doc__)
    source=parser.add_mutually_exclusive_group()
    source.add_argument('--release',type=Path)
    source.add_argument('--simulate',action='store_true',help='Run the supplied 60 V cold-connection circuit at all six voltages')
    parser.add_argument('--output',type=Path,default=ROOT)
    args=parser.parse_args();out=args.output;out.mkdir(parents=True,exist_ok=True)
    if args.simulate or args.release:
        if args.release:
            with zipfile.ZipFile(args.release) as archive:
                circuit=archive.read('results/plug/witness/60V_J1_peak_A/case.cir').decode().replace('\r','')
        else:
            circuit=(ROOT/'cold_plug_60V.cir').read_text()
        with ThreadPoolExecutor(max_workers=3) as pool: data=list(pool.map(lambda v:simulate(v,circuit,out),TEST))
        with (out/'pulse_widths.csv').open('w') as f:
            w=csv.writer(f);w.writerow(('input_V','level_A','width_ms','ratio'));w.writerows(row for group in data for row in group)
    elif out!=ROOT:(out/'pulse_widths.csv').write_bytes((ROOT/'pulse_widths.csv').read_bytes())
    plot(out)
if __name__=='__main__':main()
