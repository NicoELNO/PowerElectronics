"""Reduce the two-loop, one-port LISN runs and work through the 60 V Fourier coefficient."""
import argparse
import csv
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

import numpy as np
from scipy.signal.windows import blackmanharris
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from build_cases import ROOT, digest
from run import csvout


def coeff(t, wave, hz, start, duration):
    samples = np.arange(160000)*duration/160000
    win = blackmanharris(len(samples),sym=False)
    phasor = np.exp(-2j*np.pi*hz*samples)
    return np.dot(np.interp(start+samples,t,wave)*win,phasor)/win.sum()


def read_spectrum(path):
    with path.open(encoding="utf-8-sig") as file:
        rows = list(csv.DictReader(file))
    return np.array([float(r["frequency_Hz"]) for r in rows]),np.array([float(r["one_port_dBuV"]) for r in rows])


def display_peaks(frequency,db):
    """Keep the strongest adjacent harmonic, then the strongest in 48 log groups per decade."""
    df=np.median(np.diff(frequency))
    use=(frequency>=150e3)&(frequency<=30e6);freq=frequency[use];level=db[use]
    pair=np.rint(freq/df).astype(int)//2
    def largest(groups,v):
        bounds=np.r_[0,np.flatnonzero(np.diff(groups))+1,len(groups)]
        return np.array([a+np.argmax(v[a:b]) for a,b in zip(bounds[:-1],bounds[1:])])
    idx=largest(pair,level);freq=freq[idx];level=level[idx]
    idx=largest(np.floor(48*np.log10(freq/150e3)).astype(int),level)
    return freq[idx]/1e6,level[idx]


def plot_example(path,board,time,current,current_component,port_uV,port_component_uV):
    detail,axes=plt.subplots(3,1,sharex=True,figsize=(7.8,6.1),layout="constrained",
                             height_ratios=(1.15,1,.8))
    t_us=time*1e6
    axes[0].plot(t_us,current,label="Switched bridge current",color="#006d70",lw=1)
    axes[0].plot(t_us,current_component,label="200 kHz component",color="#a2542e",lw=1.3)
    axes[0].set_ylabel("Bridge input (A)");axes[0].legend(frameon=False,ncol=2,fontsize=8)
    axes[1].plot(t_us,port_uV,color="#006d70",lw=1)
    axes[1].set_ylabel("Raw 50 Ω port (µV)")
    axes[2].plot(t_us,port_component_uV,color="#a2542e",lw=1.35)
    rms=np.sqrt(np.mean(port_component_uV**2))
    axes[2].set_ylabel("Port at 200 kHz (µV)")
    axes[2].text(.02,.08,f"{rms:.2f} µV RMS",transform=axes[2].transAxes,fontsize=9)
    for ax in axes:
        ax.grid(axis="y",alpha=.22);ax.spines[["top","right"]].set_visible(False)
    axes[-1].set_xlabel("Time across two 200 kHz periods (µs)")
    detail.suptitle(f"Bridge current to one LISN port · Layout F {board[:12]}\n60 V input, 5 A load",fontsize=12)
    detail.savefig(path,dpi=180);plt.close(detail)

def passive_transfer(source, dest, current, ngspice):
    dest.mkdir(parents=True,exist_ok=True)
    circuit=source.read_text(encoding="latin1").splitlines()
    start=next(i for i,s in enumerate(circuit) if s.startswith("Lamn "))
    end=next(i for i,s in enumerate(circuit) if s.startswith("Vaux "))
    pattern=r"^(?:Ccross\d+|Kpcb\d+|Rguard|Lfwroute|Rfw_winding|Lguard|Cguard|Rfw_manufacturer_core) "
    extracted=[s for s in circuit[:start] if re.match(pattern,s,re.I)]
    if not any(s.startswith("Rfw_manufacturer_core ") for s in extracted):
        raise ValueError("Missing AC choke loss model")
    network=extracted+circuit[start:end]
    network+=["Vdc dc_supply 0 60",f"Ibridge bus 0 DC {current:.14g} AC 1",
        ".control","set wr_singlescale","set numdgt=14","ac lin 1 200k 200k",
        "let one_port_ohm=v(vrx)/2","wrdata passive_200k.dat one_port_ohm i(Lfoil0) i(Lfoil1) i(Lfoil2)","quit",".endc",".end"]
    (dest/"passive_200k.cir").write_text("60 V / 5 A, bridge current injection, one terminated port\n"+"\n".join(network)+"\n",encoding="latin1")
    subprocess.run([ngspice,"-b","-o","run.log","passive_200k.cir"],cwd=dest,check=True,capture_output=True)
    values=np.loadtxt(dest/"passive_200k.dat");freq=values[0]
    if abs(freq-200000)>.01:raise ValueError("Unexpected AC frequency")
    phasors=values[1::2]+1j*values[2::2]
    if len(phasors)!=4:raise ValueError("The one-port voltage or film-branch probes are missing")
    return phasors[0],phasors[1:]

def main():
    p = argparse.ArgumentParser(description=__doc__)
    for opt in ("work","inputs","out"):
        p.add_argument("--"+opt,type=Path,required=True)
    p.add_argument("--regulated",type=Path,help="Three final 40 ms switched cases indexed by input")
    p.add_argument("--nominal-only",action="store_true",help="Report nominal receipts while the separate tolerance runs are pending")
    p.add_argument("--ngspice",default=os.getenv("NGSPICE") or shutil.which("ngspice_con") or shutil.which("ngspice"),required=False)
    a = p.parse_args()
    if not a.ngspice:p.error("Supply --ngspice or set NGSPICE.")
    executable=str(Path(shutil.which(a.ngspice) or a.ngspice).resolve())
    a.out.mkdir(parents=True,exist_ok=True)
    sys.path.insert(0,str(a.inputs.resolve()/"layout_e_input_filter_study/emi"))
    from measure import measure
    from corners import rawload
    from screen import F, limit, level
    refdir = ROOT/"simulation_FW"
    fig,axes = plt.subplots(3,1,figsize=(8.5,8.5),sharex=True,layout="constrained")
    conditions = set()
    summary = [];corner_rows=[]
    for line,ax in zip((40,50,60),axes):
        eo,edb = read_spectrum(refdir/f"results/spectra/reference_{line}.csv")
        fo,fdb = read_spectrum(refdir/f"source/Layout_F_receiver_{line}.csv")
        for f,db,color,label in ((eo,edb,"#747b82","Layout E"),(fo,fdb,"#ae6229","First routed F")):
            xx,yy=display_peaks(f,db);first=label=="First routed F"
            ax.plot(xx,yy,color=color,lw=1.1,ls="--" if first else "-",marker="o" if first else None,
                    markersize=4,markerfacecolor="none",markevery=4,label=label)
        for suite,style,legend in (("receiver","-","Revised F, nominal"),("limiting_receiver","--","Revised F, limiting corner")):
            if a.nominal_only and suite=="limiting_receiver":
                continue
            case = a.work/suite/str(line)
            conf = json.loads((case/"conditions.json").read_text())
            m = json.loads((case/"metrics.json").read_text())
            if digest(case/"case.cir")!=conf["deck_sha256"]:
                raise ValueError(f"{case} deck was edited after staging")
            conditions.add((conf["parent_or_routed_board"],conf["calibration_sha256"]))
            clk = conf["initialization"]["clock_scale"]
            if suite=="limiting_receiver":
                corner=conf["initialization"]["passive_corner"]
                settings=corner["values"];elements={}
                for source_line in (case/"case.cir").read_text(encoding="latin1").splitlines():
                    fields=source_line.split()
                    if len(fields)>=4:elements[fields[0].lower()]=fields[3]
                get=lambda key:float(elements[key.lower()])
                corner_rows.append(dict(board_sha256=conf["parent_or_routed_board"],case_sha256=conf["deck_sha256"],
                    J1_V=line,J2_load_A=5,clock_Hz=clk*200e3,passive_search_frequency_Hz=corner["frequency_Hz"],
                    passive_search_margin_dB=corner["margin_dB"],LFIL_inductance_scale=settings[0],
                    common_film_return_nH=settings[8],LCON_uH=get("Lguard")*1e6,
                    LCON_winding_hot_mOhm=get("Rfw_winding")*1000,LCON_stray_pF=get("Cguard")*1e12,
                    **{f"film{i+1}_uF":get(f"Cfilm{i}")*1e6 for i in range(3)},
                    **{f"film{i+1}_total_ESR_damper_copper_mOhm":1000*(get(f"Rloss{i}")+get(f"Rballast{i}")) for i in range(3)},
                    **{f"film{i+1}_coupled_diagonal_nH":get(f"Lfoil{i}")*1e9 for i in range(3)}))
            if m["last"] < .0008/clk-1e-8:
                raise ValueError(f"Truncated {case}")
            data = measure(case,clk)
            fs = F*clk
            db = level(data["vr"][4])
            std = limit(fs)
            margin = std-db
            good = np.flatnonzero((fs>=150000)&(fs<=30e6))
            worst = good[np.argmin(margin[good])]
            target = int(np.argmin(abs(fs-1.836e6)))
            trace = rawload(case/"receiver.raw")
            t = trace[:,0]
            duration=200e-6/clk
            samp=t[-1]-duration+np.arange(160000)*duration/160000
            port=np.interp(samp,t,trace[:,5])
            with (case/"receiver.raw").open("rb") as native_file:
                native_wave_sha=hashlib.file_digest(native_file,"sha256").hexdigest()
            capture=dict(one_port_V=port,window_start_s=t[-1]-duration,sample_interval_s=duration/len(port),
                         board_sha256=conf["parent_or_routed_board"],case_sha256=conf["deck_sha256"],raw_wave_sha256=native_wave_sha)
            if line!=60 or suite!="receiver":
                np.savez_compressed(a.out/f"{suite}_{line}V_port.npz",**capture)
            win=blackmanharris(len(port),sym=False)
            widef=np.fft.rfftfreq(len(port),duration/len(port))
            widedb=level(np.sqrt(2)*abs(np.fft.rfft((port-port.mean())*win))/sum(win))
            valid=(widef>=.15e6)&(widef<=30e6)
            fullmargin=limit(widef[valid])-widedb[valid]
            ix=np.argmin(fullmargin)
            np.savetxt(a.out/f"{suite}_{line}V_all_bins.csv",
                np.column_stack((widef[valid],widedb[valid],fullmargin)),fmt="%.9g",delimiter=",",
                header="frequency_Hz,one_port_dBuV,margin_dB",comments="")
            csvout(a.out/f"{suite}_{line}V_spectrum.csv",[
                dict(frequency_Hz=fs[i],one_port_dBuV=db[i],average_reference_dBuV=std[i],
                     margin_dB=margin[i],source_current_rms_A=data["vr"][0,i]) for i in good])
            summary.append(dict(input_V=line,load_A=5,case=suite,clock_Hz=clk*200e3,J2_mean_V=m["rx_j2"],
                tone_Hz=fs[1],tone_dBuV=db[1],band_min_margin_dB=margin[worst],worst_Hz=fs[worst],
                nearest_line_to_1p836MHz_Hz=fs[target],margin_at_nearest_line_dB=margin[target],
                all_bin_resolution_Hz=1/duration,all_bin_minimum_margin_dB=fullmargin[ix],
                all_bin_limiting_frequency_Hz=widef[valid][ix],
                first_last_half_tone_dB_difference=20*np.log10(data["first"][4,1]/data["last"][4,1]),
                case_sha256=conf["deck_sha256"],board_sha256=conf["parent_or_routed_board"],
                calibration_sha256=conf["calibration_sha256"],raw_wave_sha256=native_wave_sha,evaluated_fft_bins=int(valid.sum())))
            xx,yy=display_peaks(fs,db)
            ax.plot(xx,yy,ls=style,lw=1.45,color="#006d70" if suite=="receiver" else "#673c79",label=legend)
            if suite=="limiting_receiver":
                fx=widef[valid][ix]/1e6; ylimit=limit(np.array([fx*1e6]))[0]
                ax.vlines(fx,ylimit-fullmargin[ix],ylimit,colors="#673c79",linewidth=1.1)
                ax.scatter([fx],[ylimit-fullmargin[ix]],s=21,facecolor="white",edgecolor="#673c79",zorder=4)
                ax.annotate(f'{fullmargin[ix]:+.2f} dB at {fx:.3f} MHz',(fx,ylimit),
                            xytext=(5,8),textcoords="offset points",va="bottom",fontsize=8,color="#4f2c5e",
                            bbox=dict(facecolor="white",edgecolor="none",alpha=.85,pad=1))
            if line!=60 or suite!="receiver":
                continue
            start = t[-1]-200e-6
            np.savez_compressed(a.out/"worked_window_60V.npz",bridge_input_A=np.interp(samp,t,trace[:,1]),frequency_Hz=200000,**capture)
            ci = coeff(t,trace[:,1],200e3,start,200e-6)
            cv = coeff(t,trace[:,5],200e3,start,200e-6)
            current,voltage = np.sqrt(2)*ci,np.sqrt(2)*cv
            h = voltage/current
            tone = 20*np.log10(abs(voltage)/1e-6)
            np.testing.assert_allclose(tone,db[1],atol=.00005)
            e200 = edb[np.flatnonzero(np.isclose(eo,200000))[0]]
            entry = dict(board_SHA256=conf["parent_or_routed_board"],J1_V=line,J2_load_A=5,
                native_capture_UTC=datetime.fromtimestamp((case/"receiver.raw").stat().st_mtime,timezone.utc).isoformat(timespec="seconds"),
                receiver_case_sha256=conf["deck_sha256"],receiver_raw_sha256=native_wave_sha,
                interval_s=200e-6,cycles=40,frequency_Hz=200000,window="periodic four-term Blackman-Harris",
                C_I_real=ci.real,C_I_imag=ci.imag,I_peak_A=2*abs(ci),I_rms_A=abs(current),
                Z_port_real_ohm=h.real,Z_port_imag_ohm=h.imag,Z_port_abs_ohm=abs(h),
                C_V_real=cv.real,C_V_imag=cv.imag,V_port_rms_uV=abs(voltage)*1e6,
                E_tone_dBuV=e200,F_tone_dBuV=tone,limit_dBuV=std[1],
                required_attenuation_dB=e200-std[1],observed_attenuation_dB=e200-tone,remaining_dB=std[1]-tone)
            bridge_dc=float(np.real(coeff(t,trace[:,1],0,start,200e-6)))
            h_ac,branch_transfer=passive_transfer(case/"case.cir",a.out/"passive_AC_60V",bridge_dc,executable)
            predict=h_ac*current
            branch_rms=np.abs(branch_transfer*current)
            entry.update(bridge_mean_A=bridge_dc,AC_transfer_real_ohm=h_ac.real,AC_transfer_imag_ohm=h_ac.imag,
                AC_predicted_port_RMS_uV=abs(predict)*1e6,AC_predicted_dBuV=20*np.log10(abs(predict)/1e-6),
                AC_minus_transient_dB=20*np.log10(abs(predict/voltage)),AC_phase_error_deg=np.angle(predict/voltage,deg=True),
                **{f"RFD{i}_200kHz_LISN_rms_A":v for i,v in enumerate(branch_rms,1)},
                RFD_sum_200kHz_LISN_uW=.015*np.sum(branch_rms**2)*1e6)
            if a.regulated is not None:
                tr = np.loadtxt(a.regulated/"60/bridge_current_adaptive.csv",delimiter=",",skiprows=1)
                ir = coeff(tr[:,0],tr[:,1],200e3,.0398,200e-6)*np.sqrt(2)
                entry.update(separate_40ms_model_Irms_A=abs(ir),separate_I_through_rx_Z_dBuV=20*np.log10(abs(ir*h)/1e-6))
            csvout(a.out/"worked_200kHz_60V.csv",[entry])
            u=np.arange(1000)*10e-9
            yI=np.interp(start+u,t,trace[:,1])
            yV=np.interp(start+u,t,trace[:,5])*1e6
            I200=2*np.real(ci*np.exp(2j*np.pi*200e3*u))
            V200=2e6*np.real(cv*np.exp(2j*np.pi*200e3*u))
            np.savetxt(a.out/"worked_one_cycle.csv",np.column_stack((u,yI,I200,yV,V200)),delimiter=",",
                header="time_s,bridge_current_A,component_200k_A,one_port_uV,component_200k_uV",comments="")
            plot_example(a.out/"worked_200kHz_60V.png",conf["parent_or_routed_board"],u,yI,I200,yV,V200)
        curve=np.geomspace(.15e6,30e6,501)
        ax.plot(curve/1e6,limit(curve),color="#1f252a",lw=1.2,label="Class B average reference")
        ax.set(xscale="log",xlim=(.15,30),ylim=(-32,100),ylabel="One port (dBµV)",title=f"J1 = {line} V, J2 load = 5 A")
        ax.set_xticks([.15,.3,.5,1,2,5,10,30],["0.15","0.3","0.5","1","2","5","10","30"])
        ax.grid(alpha=.18)
    if len(conditions)!=1:
        raise ValueError("Spectra from different populations or board revisions")
    board,_ = conditions.pop()
    fig.suptitle(f"Terminated differential-mode LISN · Layout F {board[:12]}\nPeak harmonic envelope, 150 kHz–30 MHz",fontsize=13)
    axes[-1].set_xlabel("Frequency (MHz)")
    fig.legend(*axes[0].get_legend_handles_labels(),fontsize=8,frameon=False,ncol=3,loc="outside lower center")
    fig.savefig(a.out/"three_boards_LISN.png",dpi=180);plt.close(fig)
    csvout(a.out/"receiver_summary.csv",summary)
    if corner_rows:csvout(a.out/"limiting_configurations.csv",corner_rows)


if __name__=="__main__":
    main()
