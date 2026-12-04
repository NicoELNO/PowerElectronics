"""Replot Chapter 4 receiver, damping and impedance results at print size.
python3 filter_verification_plot.py [--release Group15_Layout_F_Final_Routed_Verification.zip] [--out figure.pdf]
"""
import argparse, csv
from io import TextIOWrapper
from pathlib import Path
from zipfile import ZipFile
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
ROOT=Path(__file__).resolve().parent

def extract(archive):
    def save(name,rows,keys):
        with (ROOT/name).open('w',newline='') as fh:
            out=csv.DictWriter(fh,fieldnames=keys,extrasaction='ignore')
            out.writeheader();out.writerows(rows)
    with ZipFile(archive) as z:
        def read(name):return list(csv.DictReader(TextIOWrapper(z.open('results/'+name+'.csv'),encoding='utf-8-sig')))
        rx=read('receiver/limiting_receiver_60V_spectrum')
        save('filter_receiver.csv',[r for r in rx if .15e6<=float(r['frequency_Hz'])<=30e6],['frequency_Hz','one_port_dBuV','average_reference_dBuV'])
        damp=read('damping/response')
        save('filter_damping.csv',[r for r in damp if r['case'] in ('fitted','shorted') and r['test']=='transfer' and 1e3<=float(r['frequency_Hz'])<=80e3],['case','frequency_Hz','bus_dB'])
        imp=read('impedance/three_impedance_sweep')
        save('filter_impedance.csv',[r for r in imp if r['case']=='40V_ZDduty'],['Hz','Zo_ohm','ZN_ohm','ZD_duty_ohm'])

def plot(path):
    def read(name):return np.genfromtxt(ROOT/name,delimiter=',',names=True,dtype=None,encoding='utf-8')
    dark='#253745';blue='#196478';orange='#a94920'
    plt.rcParams.update({'font.size':9.2,'axes.titlesize':10.2,'axes.titlelocation':'left','axes.labelsize':9.3,'legend.fontsize':9.0,'xtick.labelsize':9.0,'ytick.labelsize':9.0,'axes.spines.right':False,'axes.spines.top':False,'axes.linewidth':.8,'pdf.fonttype':42,'legend.frameon':False})
    fig,axes=plt.subplots(3,1,figsize=(6.15,7.15),layout='constrained')
    fig.set_constrained_layout_pads(h_pad=.09,w_pad=.035,hspace=.07,wspace=.02)
    a,b,c=axes
    r=read('filter_receiver.csv');f=r['frequency_Hz']/1e6;y=r['one_port_dBuV']
    a.semilogx(f,y,'o',color=blue,ms=2.8,label='Simulated harmonics',zorder=2)
    a.semilogx([.15,.5,5,5,30],[56,46,46,50,50],color=dark,lw=1.45,label='Class B average reference')
    j=np.argmin(r['average_reference_dBuV']-y);a.plot(f[j],y[j],'o',c=orange,ms=4)
    a.annotate('4.17 dB below the limit',(f[j],y[j]),xytext=(.24,2),fontsize=9,color=orange,arrowprops={'arrowstyle':'-','color':orange,'lw':.8})
    a.set(xlim=(.15,30),ylim=(-75,91),ylabel='LISN port level (dBµV)',xlabel='Frequency (MHz)',title='(a) Differential-mode noise at 60 V');a.set_xticks([.15,.5,1,2,5,10,30],['0.15','0.5','1','2','5','10','30'])
    a.legend(loc='upper left',ncol=2,columnspacing=1.1,handlelength=1.5)
    r=read('filter_damping.csv')
    for key,label,color,ls in [('shorted','Resistors shorted',orange,'--'),('fitted','15 mΩ in each branch',blue,'-')]:
        case=r[r['case']==key];b.semilogx(case['frequency_Hz']/1e3,case['bus_dB'],ls,c=color,lw=1.45,label=label)
    b.annotate('1.22 dB reduction near 25 kHz',(25.0,-6.719),xytext=(6.3,-22),fontsize=9,color=dark,arrowprops={'arrowstyle':'-','color':dark,'lw':.75})
    b.set(xlim=(1,80),ylim=(-38,13),ylabel='Source-to-bus gain (dB)',xlabel='Frequency (kHz)',title='(b) Film-bank damping at 60 V');b.set_xticks([1,2,5,10,20,50],['1','2','5','10','20','50']);b.legend(loc='lower left',ncol=2,columnspacing=1.1,handlelength=1.7)
    r=read('filter_impedance.csv');f=r['Hz']/1e3
    for key,label,color,ls in [('Zo_ohm','Filter output',dark,'-'),('ZN_ohm','Output nulled',blue,'-.'),('ZD_duty_ohm','Duty held',orange,'--')]:
        c.loglog(f,r[key],ls,c=color,lw=1.45,label=label)
    j=np.argmin(r['ZD_duty_ohm']/r['Zo_ohm']);c.plot([f[j],f[j]],[r['Zo_ohm'][j],r['ZD_duty_ohm'][j]],'o',ms=3,c=dark)
    c.annotate('4.04 dB separation',(f[j],r['Zo_ohm'][j]),xytext=(.43,5.1),fontsize=9,color=dark,arrowprops={'arrowstyle':'-','color':dark,'lw':.75})
    c.set(xlim=(.1,20.4),ylim=(.02,200),ylabel='Impedance (Ω)',xlabel='Frequency (kHz)',title='(c) Filter and converter impedances at 40 V');c.set_xticks([.1,.2,.5,1,2,5,10,20],['0.1','0.2','0.5','1','2','5','10','20'])
    c.set_yticks([.1,1,10,100],['0.1','1','10','100'])
    c.legend(loc='upper left',ncol=3,fontsize=9,columnspacing=1.1,handlelength=1.6)
    for ax in axes:ax.grid(which='major',axis='both',linewidth=.45,color='#dde1e2');ax.set_axisbelow(True)
    fig.savefig(path,pad_inches=.045)
if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--release',type=Path);parser.add_argument('--out',type=Path,default=Path('fw8_filter_checks.pdf'));args=parser.parse_args()
    if args.release:extract(args.release)
    plot(args.out)
