"""Reconstruct feedback storage for an optional local switched continuation from stored J2."""
import argparse
import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path

import numpy as np
from scipy.signal import lfilter


def first_order(t, signal, tau, start):
    """Uniform-grid RC response with exact piecewise-linear interpolation."""
    dt=t[1]-t[0]
    h=dt/tau; alpha=np.exp(-h); q=-np.expm1(-h)
    if h < 0.0001:
        b1=h/2-h*h/6+h*h*h/24
    else:
        b1=1-q/h
    b0=q-b1
    return lfilter([b1,b0],[1,-alpha],signal,zi=[start-b1*signal[0]])[0]


def capacitor(deck,name,value):
    return re.sub(rf"(?im)^({name}\s+[^\n]*?\bic\s*=\s*)[^\s]+",lambda m:m[1]+f"{value:.14g}",deck,count=1)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for k in ("source","out","ngspice"):
        p.add_argument("--"+k,type=Path,required=True)
    p.add_argument("--cut-ms",type=float,default=49.0)
    p.add_argument("--stride",type=int,default=4)
    p.add_argument("--external-led-resistance",action="store_true",help="Numerical equivalence check for the original two-ohm optical diode series resistance")
    a=p.parse_args();src=a.source.resolve();dest=a.out.resolve();dest.mkdir(exist_ok=True,parents=True)
    meta=json.loads((src/"conditions.json").read_text())
    receipt=json.loads((src/"source_receipt.json").read_text())
    if meta["board_sha256"]!=receipt["board_sha256"] or meta["line_V"]!=40:
        raise ValueError("The controller history belongs to another PCB or line")
    for name in ("event_uniform.dat","case.log","case.cir","reference.lib","conditions.json","spice.rc",".spiceinit"):
        with (src/name).open("rb") as stream:
            if hashlib.file_digest(stream,"sha256").hexdigest()!=receipt["files"][name]:
                raise ValueError(f"Native source differs from the original capture: {name}")
    measured=np.loadtxt(src/"event_uniform.dat")
    cut=a.cut_ms*.001; t0=.0398; stop=cut+.0001
    if stop>=receipt["end_s"]:
        raise ValueError("The continuation window extends beyond the native solver endpoint")
    measured=measured[measured[:,0]<=stop+.000001]
    t,vo,_,command,_,_,servo=measured.T
    at=lambda arr,x:float(np.interp(x,t,arr))
    cf3=first_order(t,command,715*15e-6,command[0])
    cf4=first_order(t,command,475*51e-9,command[0])
    accp=first_order(t,vo*10000/47999.5,(37999.5*10000/47999.5)*100e-9,vo[0]*10000/47999.5)
    def primary(time):
        vc=at(command,time); v3=at(cf3,time);v4=at(cf4,time);vs=at(servo,time)
        deriv=(at(command,time+55e-9)-at(command,time-55e-9))/(110e-9)
        ds=(at(servo,time+55e-9)-at(servo,time-55e-9))/(110e-9)
        vcopt=((5.1-2*vc)/1000-(vc-v3)/715-(vc-v4)/475-470e-12*deriv)/np.tanh(vc/.15)
        sense=at(accp,time)
        return dict(Cf2=vc,Ccmdadd1=v3,Ccmdadd2=v4,Copto=vcopt,Cacc_sense=sense,
                    Cacc_pole=vs,Cacc_int=sense-(vs/1e6+1.5915e-9*ds)/.1-vs)
    direct=primary(cut)
    (dest/"primary_states.json").write_text(json.dumps(dict(time_absolute_s=cut,J2_V=at(vo,cut),
        source_board_sha256=meta["board_sha256"],capacitor_first_minus_second_V=direct,
        CF3_uncertainty_V_per_initial_1mV=np.exp(-(cut-t[0])/(715*15e-6))*.001),indent=2))
    print("Stored primary KCL/RC estimates",direct,flush=True)
    initial=primary(t0)
    deck=(src/"case.cir").read_text(encoding="latin1")
    block=deck[deck.index(".include reference.lib"):deck.index("* UC3825A fault memory.")]
    expression=next(l for l in deck.splitlines() if l.lower().startswith(".options "))
    for name,value in initial.items():
        block=capacitor(block,name,value)
    ref=(src/"reference.lib").read_bytes();(dest/"reference.lib").write_bytes(ref)
    for n in (".spiceinit","spice.rc"):
        shutil.copyfile(src/n,dest/n)
    drive=t[(t>t0)&(t<stop)][::a.stride]
    drive=np.r_[t0,drive,stop]
    np.savetxt(dest/"j2_drive.dat",np.c_[drive-t0,np.interp(drive,t,vo)],fmt="%.13g")
    states={"Cf1":"v(fbref)-v(fbcomp)","Cf2":"v(vcommand)","Ccmdadd1":"v(fwcmdcap1)",
            "Ccmdadd2":"v(fwcmdcap2)","Copto":"v(opto)","Cacc_sense":"v(accp)","Cacc_pole":"v(internal)",
            "Cacc_int":"v(accn)-v(servo)","Cuvref":"v(fwuvref)","Covref":"v(fwovref)",
            "Covgs":"v(fwovgate)","Covgd":"v(fwovgate)-v(fwovdrain)","Covds":"v(fwovdrain)",
            "Cuvgs":"v(fwuvgate)-v(leda)","Cuvgd":"v(fwuvgate)-v(fwuvdrain)","Cuvds":"v(fwuvdrain)-v(leda)",
            "TL431_C18":"v(xtl431.2)","TL431_C19":"v(xtl431.3)-v(xtl431.4)",
            "fbref":"v(fbref)","fbk":"v(fbk)","leda":"v(leda)","servo":"v(servo)","led_current":"i(vledsense)"}
    probes="\n".join(f"let st_{k.lower()}={v}" for k,v in states.items())
    save=" ".join(sorted(set(re.findall(r"(?:v|i)\([\w.]+\)"," ".join(states.values())))))
    if a.external_led_resistance:
        if block.count("Vledsense leda ledp 0")!=1 or block.count("N=2 Rs=2 Cjo=50p")!=1:
            raise ValueError("Check diode series resistance before extracting it")
        block=block.replace("Vledsense leda ledp 0","Rledmonitor leda ledp 2")
        block=block.replace("N=2 Rs=2 Cjo=50p","N=2 Rs=0 Cjo=50p")
        block=re.sub(r"i\(vledsense\)","((v(leda)-v(ledp))/2)",block,flags=re.I)
        probes=re.sub(r"i\(vledsense\)","((v(leda)-v(ledp))/2)",probes,flags=re.I)
        save=save.replace("i(vledsense)","v(ledp)")
    vectors=" ".join("st_"+k.lower() for k in states)
    card=("Feedback-only native reconstruction from measured output\n"
          f"* PCB {meta['board_sha256']}; absolute origin {t0:.13g} s\n"
          "Vreference s0 0 0\nAdrive [out] waveform\n"
          ".model waveform filesource(file=\"j2_drive.dat\" amploffset=[0] amplscale=[1] amplstep=false)\n"
          +block+"\n"+expression+"\n.save "+save+"\n"
          +f".tran 110n {stop-t0:.14g} 0 110n uic\n.control\nrun\nset wr_singlescale\nset numdgt=13\n"
          +probes+"\nwrdata states.dat "+vectors+"\nquit\n.endc\n.end\n")
    (dest/"case.cir").write_text(card,encoding="latin1")
    run=subprocess.run([str(a.ngspice.resolve()),"-b","-o","case.log","case.cir"],cwd=dest,
                       creationflags=getattr(subprocess,"BELOW_NORMAL_PRIORITY_CLASS",0),stdout=subprocess.DEVNULL)
    log=(dest/"case.log").read_text(errors="replace")
    if run.returncode or re.search(r"aborted|^Error:|timestep too small",log,re.M|re.I):
        raise ValueError(log[-2400:])
    native=np.loadtxt(dest/"states.dat"); axis=t0+native[:,0]
    if axis[-1]<stop-1e-10: raise ValueError("Incomplete controller-only reconstruction")
    values={k:float(np.interp(cut,axis,y)) for k,y in zip(states,native[:,1:].T)}
    checked=[]
    for k,actual in (("Cf2",command),("servo",servo)):
        nn=1+list(states).index(k); m=(axis>=cut-.00075)&(axis<=cut+.00009)
        err=native[m,nn]-np.interp(axis[m],t,actual)
        checked.append(dict(signal=k,mean_error_V=float(err.mean()),rms_error_V=float(np.sqrt((err**2).mean())),
            max_error_V=float(np.max(abs(err))),error_at_cut_V=values[k]-at(actual,cut)))
    result=dict(board_sha256=meta["board_sha256"],native_log_sha256=receipt["files"]["case.log"],
        state_convention="capacitor voltage is its first native node minus its second; Copto is volts at opto, numerically collector A",
        time_absolute_s=cut,driven_from_s=t0,j2_stride_native_samples=a.stride,states=values,
        optical_diode_2ohm_outside_ngspice_junction=a.external_led_resistance,
        original_observation_comparison=checked,primary_reconstruction=direct)
    (dest/"controller_state.json").write_text(json.dumps(result,indent=2))
    print(json.dumps(result,indent=2))


if __name__=="__main__":
    main()
