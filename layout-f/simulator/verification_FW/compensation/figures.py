"""Plot the measured return ratios and compare load recovery at each input voltage."""
import argparse
import csv
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from study import HERE,write
from populations import label, datasets, ac_evidence, evidence

ROOT=HERE.parents[1]
DIST=ROOT/"verification_FW/disturbances"
IDENT="Layout FW · c641c32b6867"
COLORS=("#12646c","#a55124")
NAMES=("Baseline · 82 kΩ / 8.2 nF", "Rejected · 68 kΩ / 4.7 nF")

def read(path):
    with path.open(encoding="utf-8-sig") as file:return list(csv.DictReader(file))

def bode():
    rows=read(HERE/"candidate_bode.csv");cross=read(HERE/"candidate_loops.csv")
    fig,axes=plt.subplots(2,2,sharex=True,figsize=(9,6.1))
    fig.subplots_adjust(left=.085,right=.97,top=.81,bottom=.15,hspace=.14,wspace=.25)
    fig.suptitle("Baseline and rejected Type II trial",x=.085,y=.985,ha="left",weight="bold",fontsize=15)
    fig.text(.085,.927,IDENT+" · RF4/RF5 1 kΩ · CF2 470 pF · sampled current-mode plant, routed filter",fontsize=9)
    for j,(family,v,title) in enumerate((("nominal",50,"50 V · 5 A · 200 kHz · nominal"),("minimum",40,"40 V · 1.5 A · 196 kHz · directed corner"))):
        axes[0,j].set_title(title,fontsize=10)
        for i,R in enumerate((82,68)):
            spec=[r for r in rows if r["family"]==family and float(r["line_V"])==v and float(r["RF7_kohm"])==R and 100<=float(r["Hz"])<=20000]
            co=next(r for r in cross if r["family"]==family and float(r["line_V"])==v and float(r["RF7_kohm"])==R)
            fc=float(co["fast_crossover_Hz"]);pm=float(co["fast_PM_deg"])
            x=[float(r["Hz"]) for r in spec];g=[float(r["fast_dB"]) for r in spec]
            ph=np.unwrap([np.radians(float(r["fast_deg"])) for r in spec])*180/np.pi
            ph-=360*round((ph[0]+90)/360)
            for ax,y in zip(axes[:,j],(g,ph)):
                ax.semilogx(x,y,color=COLORS[i],ls="--" if i else "-",lw=1.6,label=NAMES[i])
            axes[0,j].plot(fc,0,"o",ms=5,color=COLORS[i],mfc="white")
            axes[1,j].plot(fc,pm-180,"o",ms=5,color=COLORS[i],mfc="white")
            axes[1,j].annotate(f"{pm:.1f}°",(fc,pm-180),xytext=((-28,-15) if i else (5,9)),textcoords="offset points",color=COLORS[i],fontsize=8)
        axes[0,j].axhline(0,color=".6",lw=.8);axes[1,j].axhline(-135,color=".6",lw=.8,ls=":")
        axes[1,j].set_xlabel("Frequency (Hz)")
    for a in axes.ravel():a.grid(alpha=.22);a.spines[["right","top"]].set_visible(False)
    axes[0,0].set_ylabel("Return magnitude (dB)");axes[1,0].set_ylabel("Return phase (degrees)")
    fig.legend(*axes[0,0].get_legend_handles_labels(),loc="lower center",ncol=2,frameon=False,fontsize=9)
    fig.savefig(HERE/"rejected_type_II_bode.png",dpi=180)
    fig.savefig(HERE/"type_II_bode.png",dpi=180);plt.close(fig)
    corrective_bode(rows,cross)

def corrective_bode(base_bode,base_cross):
    selected=evidence() or {};paths=selected.get('report_AC',{})
    if not paths.get('bode') or not paths.get('nominal_loops'):return
    curve_file=ROOT/paths['bode'];cross_file=ROOT/paths['nominal_loops']
    if not curve_file.is_file() or not cross_file.is_file():return
    selected_bode,selected_cross=read(curve_file),read(cross_file)
    fig,axes=plt.subplots(2,3,figsize=(11.2,6.6),sharex=True)
    fig.subplots_adjust(left=.077,right=.965,top=.80,bottom=.18,wspace=.31,hspace=.22)
    fig.suptitle('Fast-loop return ratio with each populated feedback network',x=.077,y=.98,ha='left',fontsize=14)
    fig.text(.077,.922,IDENT+' · native sampled AC · nominal 5 A and 200 kHz',fontsize=9)
    for col,v in enumerate((40,50,60)):
        axes[0,col].set_title(f'{v} V',fontsize=10)
        for role,curves,metrics,color in [('baseline',base_bode,base_cross,COLORS[0]),('corrective',selected_bode,selected_cross,COLORS[1])]:
            def keep(r):
                return (r.get('family','nominal')=='nominal' and int(float(r.get('input_V',r.get('line_V'))))==v and (role!='baseline' or float(r['RF7_kohm'])==82))
            pts=sorted((r for r in curves if keep(r) and 100<=float(r['Hz'])<=20000),key=lambda q:float(q['Hz']))
            metric=next((r for r in metrics if keep(r)),None)
            if not pts or not metric:raise ValueError(f'No {role} native nominal AC sweep at {v} V')
            hz=np.array([float(r['Hz']) for r in pts]);gain=np.array([float(r['fast_dB']) for r in pts]);phase=np.unwrap(np.radians([float(r['fast_deg']) for r in pts]))*180/np.pi
            phase-=360*round((phase[0]+90)/360);fc=float(metric['fast_crossover_Hz']);pm=float(metric['fast_PM_deg'])
            for ax,y in zip(axes[:,col],(gain,phase)):ax.semilogx(hz,y,color=color,lw=1.5,ls='-' if role=='baseline' else '--')
            axes[0,col].plot(fc,0,'o',color=color,mfc='white',ms=4);axes[1,col].plot(fc,pm-180,'o',color=color,mfc='white',ms=4)
        axes[0,col].axhline(0,color='.55',lw=.8);axes[1,col].axhspan(-135,-105,color='#23635e',alpha=.07);axes[1,col].set_xlabel('Frequency (Hz)')
    axes[0,0].set_ylabel('Return magnitude (dB)');axes[1,0].set_ylabel('Return phase (°)')
    for ax in axes.ravel():ax.grid(alpha=.21);ax.spines[['right','top']].set_visible(False)
    for i,role in enumerate(('baseline','corrective')):fig.text(.077,.103-.038*i,label(role),fontsize=8,color=COLORS[i])
    fig.savefig(HERE/'type_II_bode.png',dpi=180);plt.close(fig)

def settling():
    rows=[]
    for role,corner,source in datasets():
        if not source.is_file():continue
        nominal,bounds=ac_evidence(role)
        for r in read(source):
            v=int(r['input_V']);kind=corner or r['corner'];ac=nominal.get(v,{}) if kind=='nominal' else {}
            rows.append(dict(input_V=v,role=role,corner=kind,hardware=label(role),fast_fc_Hz=ac.get('fast_crossover_Hz',''),fast_PM_deg=ac.get('fast_PM_deg',''),
                worst_fast_PM_deg=bounds.get((v,'minimum'),''),max_fast_PM_deg=bounds.get((v,'maximum'),''),slow_closed_fc_Hz=ac.get('slow_crossover_Hz',''),
                slow_closed_PM_deg=ac.get('slow_PM_deg',''),before_V=r['before_V'],rise_mV=r['rise_mV'],absolute_peak_V=r['absolute_peak_V'],return_min_V=r['return_min_V'],
                settled_within_1pct_ms=r['recovery_to_11p88_12p12_ms'],observation_ms=r.get('recovery_window_ms',8),false_trip=r.get('false_trip',''),source=source.relative_to(ROOT).as_posix()))
    if not rows:return
    write(HERE/'response_comparison.csv',rows)
    fig,axes=plt.subplots(2,2,figsize=(9,6.6));fig.subplots_adjust(left=.085,right=.97,top=.83,bottom=.18,wspace=.31,hspace=.38)
    fig.suptitle('Full-load recovery after four milliseconds open',x=.085,y=.985,ha='left',weight='bold',fontsize=14)
    fig.text(.085,.927,IDENT+' · 5 A initial and restored · 20.00125 ms preconditioning · 8 ms recovery record',fontsize=9)
    palette={'baseline':'#12646c','corrective':'#a55124','rejected':'#7a777e'};marks={'baseline':'o','corrective':'s','rejected':'x'}
    roles=['baseline','corrective'] if any(r['role']=='corrective' for r in rows) else ['baseline','rejected']
    for j,corner in enumerate(('nominal','adverse')):
        for i,k in enumerate(('return_min_V','settled_within_1pct_ms')):
            ax=axes[j,i]
            for role in roles:
                sub=[r for r in rows if r['role']==role and r['corner']==corner]
                if not sub:continue
                for r in sub:
                    if not r[k]:ax.annotate(f">{float(r['observation_ms']):g} ms",(r['input_V'],.9),xycoords=('data','axes fraction'),fontsize=7)
                valid=[r for r in sub if r[k]];ax.plot([r['input_V'] for r in valid],[float(r[k]) for r in valid],marker=marks[role],color=palette[role],lw=0 if len(valid)==1 else .9,ms=6,mfc='white',label=role.capitalize())
            ax.set(xticks=[40,50,60],xlim=(37,63),xlabel='J1 input (V)',ylabel=('Return minimum (V)' if i==0 else 'Settling to ±1% (ms)'))
            ax.set_title('Nominal specimen' if corner=='nominal' else 'Upper-reference specimen',loc='left',fontsize=9);ax.grid(alpha=.21);ax.spines[['right','top']].set_visible(False)
    for i,role in enumerate(roles):fig.text(.085,.107-.035*i,label(role),fontsize=8,color=palette[role])
    fig.savefig(HERE/'load_step_comparison.png',dpi=180);plt.close(fig)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--bode-only",action="store_true");a=p.parse_args()
    bode()
    if not a.bode_only:settling()
