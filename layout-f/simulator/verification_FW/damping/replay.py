"""Compare the fitted film damping resistors with copper shorts in the routed input filter."""
import argparse
import csv
import json
import re
import shutil
import subprocess
from pathlib import Path
import numpy as np
from scipy.signal import find_peaks

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
BASELINE="c641c32b68671b1446e3316c70263a86347bd5ae49520cbb8919dafe9c309da5"

def write(path,rows):
    with path.open("w",encoding="utf-8-sig",newline="") as file:
        rows=iter(rows);first=next(rows);w=csv.DictWriter(file,first);w.writeheader();w.writerow(first);w.writerows(rows)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--ngspice",required=True)
    p.add_argument("--seed",type=Path,help="Fresh 60 V regulated case.cir to regenerate the passive network")
    p.add_argument("--board",type=Path,help="Exact board whose extraction generated the seed")
    p.add_argument("--power-csv",type=Path,default=ROOT/"simulation_FW/results/power.csv",
                   help="Three final switched cases with isource and ifilm1–3_rms")
    p.add_argument("--short-window-bias",type=Path,help="Independent AC-only check at the measured 700–800 µs input current of the detailed 60 V stage")
    p.add_argument("--out",type=Path,default=HERE);a=p.parse_args();out=a.out.resolve();out.mkdir(exist_ok=True,parents=True)
    binary=str(Path(shutil.which(a.ngspice) or a.ngspice).resolve())
    import hashlib
    revision=hashlib.sha256(a.board.read_bytes()).hexdigest() if a.board else BASELINE
    network=out/"routed_input.cir" if a.seed else HERE/"routed_input.cir"
    if a.board and not a.seed:raise ValueError("A new board requires its own extracted seed")
    if a.seed:
        raw=a.seed.read_text(encoding="latin1");assert revision in raw and "Ccross15 j1protected f_feed" in raw
        prefix=raw.split("\nRsense ret ",1)[0].splitlines()
        assert any(line.startswith("Cc6 ") for line in prefix)
        network.write_text("\n".join(line for line in prefix[1:] if line.strip() and not line.startswith("*"))+"\n",encoding="ascii")
    raw=network.read_text();assert raw.count("Rballast")==3
    if a.short_window_bias:
        detail=a.short_window_bias
        meta=json.loads((detail/"conditions.json").read_bytes());measured=json.loads((detail/"metrics.json").read_bytes())
        digest=lambda file:hashlib.sha256(file.read_bytes()).hexdigest()
        if (meta["parent_or_routed_board"]!=revision or meta["input_V"]!=60 or measured["end_time"]<.00079999
                or meta["deck_sha256"]!=digest(detail/"case.cir") or "meas tran isource avg i(vinput) from=700u to=800u" not in (detail/"case.cir").read_text(encoding="latin1")):
            raise ValueError("The detailed-stage bias is not from this board and operating window")
        power=[];load=abs(measured["isource"])
        power_source={"detailed_case_sha256":meta["deck_sha256"],"detailed_metrics_sha256":digest(detail/"metrics.json"),
                      "DC_bias_window":"700–800 microseconds; AC-only cross-check"}
    else:
        with a.power_csv.open(encoding="utf-8-sig") as file:power=list(csv.DictReader(file))
        condition=next(row for row in power if float(row["line_V"])==60)
        load=abs(float(condition["isource"]))
        power_source={"power_csv_sha256":hashlib.sha256(a.power_csv.read_bytes()).hexdigest(),"DC_bias_window":"39–40 milliseconds"}
    traces={};peaks=[];spectrum=[];case_hashes={}
    for mode in ("fitted","shorted"):
        for test in ("transfer","impedance"):
            directory=out/(mode+"_"+test);directory.mkdir(exist_ok=True)
            cir=raw
            if mode=="shorted":
                # Ideal zero-volt links preserve the original branch terminals and all remaining parasitics.
                cir,count=re.subn(r"^Rballast(\d+) (\S+) (\S+) 0\.015$",r"Vshort\1 \2 \3 0",cir,flags=re.M);assert count==3
            cir=re.sub(r"^Vinput (.*)$",lambda m:"Vinput "+m[1]+(" AC 1" if test=="transfer" else " AC 0"),cir,flags=re.M)
            cir=f"Group 15 Layout F {revision[:12]} | 60 V / 5 A | {mode} | {test}\n"+cir
            cir+=f"Istage bus 0 DC {load:.12g}\nIprobe 0 bus DC 0 AC {int(test=='impedance')}\n"
            cir+=".control\nset wr_singlescale\nset numdgt=13\nop\nprint v(connector) v(bus)\nac dec 1400 10 30Meg\nwrdata curve.dat v(bus) v(filt_in) v(connector)\nquit\n.endc\n.end\n"
            (directory/"case.cir").write_text(cir,encoding="ascii")
            case_hashes[directory.name]=hashlib.sha256((directory/"case.cir").read_bytes()).hexdigest()
            subprocess.run([binary,"-b","-o","run.log","case.cir"],cwd=directory,check=True,stdout=subprocess.DEVNULL)
            dat=np.loadtxt(directory/"curve.dat");f=dat[:,0];z=dat[:,1]+1j*dat[:,2];pa=dat[:,3]+1j*dat[:,4]
            db=20*np.log10(abs(z));traces[(mode,test)]=(f,z)
            for i in find_peaks(db,prominence=.05)[0]:
                peaks.append(dict(case=mode,test=test,frequency_Hz=f[i],bus_magnitude=abs(z[i]),bus_dB=db[i],unit="V/V" if test=="transfer" else "ohm"))
            for x,v,vpa in zip(f,z,pa):
                spectrum.append(dict(case=mode,test=test,frequency_Hz=x,bus_abs=abs(v),bus_dB=20*np.log10(abs(v)),bus_phase_deg=np.angle(v,deg=True),filter_PA_abs=abs(vpa)))
    for kind in ("transfer","impedance"):
        regular=(out/("fitted_"+kind)/"case.cir").read_text().splitlines()[1:]
        bypass=(out/("shorted_"+kind)/"case.cir").read_text().splitlines()[1:]
        differences=[(a,b) for a,b in zip(regular,bypass,strict=True) if a!=b]
        if len(differences)!=3:raise ValueError("The A/B decks differ beyond their three damping resistors")
        for i,(before,after) in enumerate(differences):
            part,up,down,value=before.split()
            if (part,value,after)!=(f"Rballast{i}","0.015",f"Vshort{i} {up} {down} 0"):
                raise ValueError(f"Unexpected A/B change in {kind}: {before} / {after}")
    loss=[]
    for row in power:
        currents=[float(row[f"ifilm{i}_rms"]) for i in (1,2,3)];watts=[i*i*.015 for i in currents]
        loss.append(dict(line_V=int(float(row["line_V"])),load_A=5,**{f"RFD{i}_Irms_A":v for i,v in enumerate(currents,1)},**{f"RFD{i}_P_uW":v*1e6 for i,v in enumerate(watts,1)},RFD_total_uW=sum(watts)*1e6))
    for rows in (peaks,spectrum,loss):
        for row in rows: row["board_sha256"]=revision
    write(out/"resonances.csv",peaks);write(out/"response.csv",spectrum)
    if loss:write(out/"resistor_losses.csv",loss)
    evidence=dict(board_sha256=revision,routed_input_sha256=hashlib.sha256(network.read_bytes()).hexdigest(),
                  seed_sha256=hashlib.sha256(a.seed.read_bytes()).hexdigest() if a.seed else None,
                  **power_source,cases=case_hashes,
                  J1_V=60,J2_load_A=5,source_current_A=load,number_of_dampers=3,resistance_each_ohm=.015,
                  frequency_Hz=[10,30e6],same_decks_except_three_dampers=True,
                  dc_bridge_load="Same independent current source in both AC comparisons")
    (out/"conditions.json").write_text(json.dumps(evidence,indent=2),encoding="utf-8")
    import matplotlib;matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig,ax=plt.subplots(2,1,figsize=(8.3,6.6),sharex=True)
    fig.subplots_adjust(left=.12,right=.96,top=.88,bottom=.15,hspace=.22)
    fig.suptitle("Damping of the routed input filter",x=.12,y=.985,ha="left",weight="bold",fontsize=15)
    fig.text(.12,.925,"Layout F · "+revision[:12]+" · 60 V input, 5 A output · hot input-path resistance",fontsize=9)
    colors=("#155c65","#aa5528")
    for panel,test in zip(ax,("transfer","impedance")):
        for (offset,mode),color in zip(enumerate(("fitted","shorted")),colors):
            f,z=traces[(mode,test)];db=20*np.log10(abs(z));s=(f>=200)&(f<=2e6)
            y=db if test=="transfer" else abs(z)
            panel.semilogx(f[s],y[s],label="3 × 15 mΩ fitted" if mode=="fitted" else "3 × 0 Ω",color=color,ls="-" if mode=="fitted" else "--",lw=1.6)
            candidates=[r for r in peaks if r["case"]==mode and r["test"]==test and 200<=r["frequency_Hz"]<=2e6]
            if candidates:
                w=max(candidates,key=lambda r:r["bus_magnitude"]);val=w["bus_dB"] if test=="transfer" else w["bus_magnitude"]
                panel.plot(w["frequency_Hz"],val,"o",ms=5,color=color,mfc="white")
                txt=f"{w['frequency_Hz']/1000:.2f} kHz, "+(f"{val:.3f} dB" if test=="transfer" else f"{val:.5f} Ω")
                panel.annotate(txt,(w["frequency_Hz"],val),xytext=((8 if offset else -85),(-23 if offset else 11)),textcoords="offset points",fontsize=8,color=color)
        if test=="impedance":panel.set_yscale("log")
        else:panel.set_ylim(-65,max(r["bus_dB"] for r in peaks if r["test"]==test)+9)
        panel.grid(True,which="major",alpha=.22);panel.spines[["right","top"]].set_visible(False)
    ax[0].set_ylabel("Bus / source gain (dB)");ax[0].legend(loc="lower left",frameon=False,fontsize=9)
    inset=ax[0].inset_axes([.57,.52,.39,.39])
    for mode,color in zip(("fitted","shorted"),colors):
        x,z=traces[(mode,"transfer")];mask=(x>15000)&(x<35000)
        inset.plot(x[mask]*.001,20*np.log10(abs(z[mask])),color=color,ls="-" if mode=="fitted" else "--",lw=1.2)
        bank=max((r for r in peaks if r["case"]==mode and r["test"]=="transfer" and 15000<r["frequency_Hz"]<35000),key=lambda r:r["bus_dB"])
        fhz=bank["frequency_Hz"]/1000;level=bank["bus_dB"]
        inset.plot(fhz,level,"o",mfc="white",color=color,ms=3)
        inset.annotate(f"{fhz:.2f} kHz, {level:.2f} dB",(fhz,level),xytext=((5,-12) if mode=="fitted" else (-48,5)),
                       textcoords="offset points",fontsize=6,color=color)
    inset.set(title="Film-bank mode",xlabel="kHz",ylabel="dB",xlim=(16,34),ylim=(-11,-4))
    inset.title.set_fontsize(8);inset.xaxis.label.set_size(7);inset.yaxis.label.set_size(7);inset.tick_params(labelsize=7)
    inset.grid(alpha=.2)
    ax[1].set(xlabel="Frequency (Hz)",ylabel="Bus output impedance (Ω)",xlim=(200,2e6))
    fig.text(.12,.044,"Identical capacitor ESR, ESL, mutual coupling and routed returns. Small-signal bridge current held fixed.\nVoltage transfer includes the 20 mΩ / 100 nH source lead. Both cases use the same DC current.",fontsize=8,color="#404b52")
    fig.savefig(out/"damped_vs_shorted.png",dpi=180);plt.close(fig)
    print(peaks);print(loss)

if __name__=="__main__":main()
