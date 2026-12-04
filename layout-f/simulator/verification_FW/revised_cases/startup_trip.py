"""Replay the first 95 µs of the high-line witness with direct trip and transformer probes."""
import argparse
import json
import shutil
from pathlib import Path

import numpy as np
from build_cases import digest, replace_once, simulate
from run import csvout


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for opt in ("case","out","ngspice"):p.add_argument("--"+opt,type=Path,required=True)
    p.add_argument("--ct1-pf",type=float,help="Explicit alternate CT1 for a diagnostic population only")
    a=p.parse_args();d=a.out;d.mkdir(exist_ok=True,parents=True)
    for lib in ("reference.lib","spice.rc",".spiceinit"):shutil.copyfile(a.case/lib,d/lib)
    s=(a.case/"case.cir").read_text(encoding="latin1")
    if a.ct1_pf is not None:
        s=replace_once(s,r"^Cgcmp guarded 0 \S+$",f"Cgcmp guarded 0 {a.ct1_pf:.12g}p")
    chan={"shunt_A":"v(shuntamps)","L1_A":"i(vprobe)","mag_A":"i(lmag)","leak_A":"i(lleak)",
          "sec_upper_A":"i(vd1)","sec_lower_A":"i(vd2)","ILIM_V":"v(ilim)","guard_V":"v(guarded)",
          "latch_V":"v(mem)","J2_V":"v(out)","command_V":"v(vcommand)","SS_V":"v(ss)",
          "duty_control_V":"v(cmd)","gate14_V":"v(g14)","gate23_V":"v(g23)",
          "secondary_LED_A":"i(vledsense)","bridge_V":"v(bus)","primary_V":"v(p,b)","choke_switch_V":"v(x)"}
    probes=" ".join(chan.values())
    s=s[:s.index("\n.tran ")]+f"\n.tran 1n 95u 0 25n uic\n.save {probes}\n.control\nrun\nset wr_singlescale\nwrdata trace.dat {probes}\nquit\n.endc\n.end\n"
    (d/"case.cir").write_text(s,encoding="latin1")
    simulate(a.ngspice.resolve(),d,"case")
    tr=np.loadtxt(d/"trace.dat"); ix=np.flatnonzero(tr[:,1+list(chan).index("latch_V")]>=2.5)
    if tr[-1,0]<94.999e-6:raise ValueError("Incomplete diagnostic")
    k=int(ix[0]) if len(ix) else len(tr)-1
    before=tr[:k+1]
    points=np.unique(np.r_[np.arange(0,len(tr),12),k,*np.argmax(before[:,1:],axis=0),*np.argmin(before[:,1:],axis=0)])
    np.savetxt(d/"trace.csv",tr[points],delimiter=",",fmt="%.11g",header="time_s,"+",".join(chan),comments="")
    info=dict(board=json.loads((a.case/"conditions.json").read_text())["parent_or_routed_board"],
        parent_deck=digest(a.case/"case.cir"),diagnostic_deck=digest(d/"case.cir"),
        CT1_alternative_pF=a.ct1_pf,latched=bool(len(ix)),first_latch_us=tr[k,0]*1e6 if len(ix) else None)
    for idx,tag in enumerate(chan,1):
        info[tag+"_max_before_latch"]=float(before[:,idx].max())
        info[tag+"_at_latch"]=float(tr[k,idx])
    (d/"chronology.json").write_text(json.dumps(info,indent=2))
    print(info)


if __name__=="__main__":main()
