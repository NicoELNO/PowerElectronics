"""Replay MCU qualification into the routed manual-reset, SS clamp and PWM clock."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import csv
import numpy as np
from run import config,setup,spice,csvout
import math
import json
import re

def transitions(wave):
    states=[(0.,0)]
    for r in wave:
        t,state=float(r["ms"])*.001,int(r["BUS_READY"])
        if state!=states[-1][1]:
            states.append((t,state))
    return states

def pwl(changes):
    samples=["0 0"]
    for (time,state),(next_time,next_state) in zip(changes,changes[1:]):
        samples += [f"{max(0,next_time-1e-8):.12g} {5*state}",f"{next_time:.12g} {5*next_state}"]
    return " ".join(samples)

def first_window(a,board,source,tag,ss_cross,slope):
    """Resolve the actual handoff comparator/latch rows through the first gate."""
    raw=source.read_text(encoding="latin-1").splitlines()
    names=set(("Vclock Bslot Bpol Bthreshold Vkick Bcmd Bramp Btrip Rdelay Cdelay Cstate Rhold "
               "Bstate Bg14 Bg23 Bgedge14 Cg14 Bgedge23 Cg23").split())
    model=[line for line in raw if line.split() and line.split()[0] in names]
    if len(model)!=len(names):raise ValueError("PWM model components changed")
    # Align to a full alternating-bridge cycle of the actual free-running oscillator.
    t0=max(0,math.floor((ss_cross-20e-6)/10e-6)*10e-6)
    initial=1.414185245902131+(t0-ss_cross)*slope
    # Before the first driven gate, primary current, trip memory and ILIM are clear.
    # Stop at the first modeled gate crossing; subsequent power waveforms use the bridge fixtures.
    end=.009/slope + 90e-6
    text=(f"FW first gate window {tag}\n* Board {board}\n"
          f"Bss ss 0 V={initial:.14g}+{slope:.14g}*time\nVopto vcommand 0 2.55\n"
          "Vclear fblock 0 0\nVshunt amp 0 0\nVil ilseen 0 0\n"+"\n".join(model)+
          f"\n.options method=gear reltol=.001\n.tran 3n {end:.14g} 0 4n uic\n"
          ".save v(g14ideal) v(g23ideal) v(g14) v(g23)\n.control\nrun\n"
          "let request=v(g14ideal)+v(g23ideal)\nlet gates=v(g14)+v(g23)\n"
          "meas tran firstcmd when request=2.5 rise=1\nmeas tran firstgate when gates=2.5 rise=1\nquit\n.endc\n.end\n")
    dest=a.work/"cases"/"first_gate_window"/tag;dest.mkdir(exist_ok=True,parents=True)
    (dest/"case.cir").write_text(text,encoding="ascii")
    result=spice(a,dest,["firstcmd","firstgate"])
    return t0+result["firstcmd"],t0+result["firstgate"]

def run():
    a=config();p,master=setup(a)
    assembly=json.loads(a.startup_assembly.read_text()) if a.startup_assembly else None
    if assembly and assembly["pcb_sha256"]!=p["board_sha256"]:
        raise ValueError("The soft-start population and routed board differ")
    sequences=a.work/"study_sources/sequence/layout_e_bypass_selection/precharge/sequenced"
    rows=[]
    for v in a.lines:
        for corner in ("typ","edge"):
            for mode in ("fast","typ","slow"):
                rows.append((v,corner,"normal",mode))
        for fault in ("open","short","open_run"):
            rows.append((v,"typ",fault,"fast"))
    def job(t):
        v,corner,fault,mode=t
        directory=sequences/f"{v}_{corner}_{fault}_PA"
        with (directory/"mcu_trace.csv").open() as f:
            ready=transitions(csv.DictReader(f))
        # CT open on UA2. MR drops assert reset immediately; uninterrupted
        # qualification is required for the selected reset delay on each rise.
        delay,cap,current={"fast":(.012,1.5e-6,20e-6),"typ":(.020,2.2e-6,14e-6),
                           "slow":(.028,2.64e-6,8e-6)}[mode]
        if assembly:
            cap=assembly["CC14_uF"][mode]*1e-6
        released=[(0.,0)]
        for i,(time,state) in enumerate(ready[1:],1):
            if state:
                stop=ready[i+1][0] if i+1<len(ready) else 2.
                if time+delay<stop:released.append((time+delay,1))
            elif released[-1][1]:released.append((time,0))
        tr=next((x for x,s in ready if s),None)
        stop=.68 if released[-1][1] else .225
        pre_end=tr if tr else stop
        tag=f"{v}_{corner}_{fault}_{mode}"
        dest=a.work/"cases"/"bus_ready_ss"/tag;dest.mkdir(exist_ok=True,parents=True)
        deck=f"""FW BUS_READY to first permitted PWM clock | {tag}
* Board SHA256 {p['board_sha256']}
* Real ATtiny output transitions; TPS3808 open CT worst/typ limits.
* QA1/QA2 generic 3906/3904 DC switching models. Free-running 200 kHz timing marker.
V5 p5 0 5
Vready ready 0 PWL({pwl(ready)})
Vrelease released 0 PWL({pwl(released)})
Bhold hold 0 V=5-V(released)
Sreset resetn 0 hold 0 OD
.model OD SW(Ron=18 Roff=1G Vt=2.5 Vh=0.1)
RA1 p5 resetn 10k
RA2 resetn pnpb 10k
RA3 p5 pnpb 100k
QA1 pre pnpb p5 QP
RA4 pre 0 10k
RA5 pre npnb 10k
RA8 pre pre_delay 10k
CA4 pre_delay 0 220p
QA2 ss npnb 0 QN
.model QP PNP(Is=8e-15 Bf=130 Vaf=65 Re=.4 Rc=.8)
.model QN NPN(Is=6.7e-15 Bf=150 Vaf=75 Re=.3 Rc=.8)
Bss 0 ss I={current:.14g}*max(0,min(1,(5.05-v(ss))/.01))
Css ss 0 {cap:.14g} ic=0
Rss ss 0 10G
Bpermission permit 0 V=(v(ss)>1.414185245902131 ? 5 : 0)
Vclock clk 0 PULSE(0 5 0 2n 2n .45u 5u)
Bpwm pwm 0 V=min(v(clk),v(permit))
.options method=gear reltol=.001
.tran 5u {stop} 0 3u uic
.save v(ready) v(resetn) v(ss) v(pwm) v(permit)
.control
run
meas tran before_ready_pwm max v(pwm) from=0 to={pre_end:.14g}
meas tran all_pwm max v(pwm)
meas tran maxss max v(ss)
meas tran ready_at when v(ready)=2.5 rise=1
meas tran reset_at when v(resetn)=2.5 rise=1 td=1m
meas tran ss_at when v(ss)=1.414185245902131 rise=1
meas tran pwm_at when v(pwm)=2.5 rise=1
quit
.endc
.end
"""
        (dest/"case.cir").write_text(deck,encoding="ascii")
        val=spice(a,dest,["all_pwm","maxss","before_ready_pwm"])
        at=val.get("pwm_at")
        first_gate=None
        if at is not None:
            src=master/f"layout_e_bypass_selection/power/two_loop_40ms/{v}_guard/case.cir"
            at,first_gate=first_window(a,p["board_sha256"],src,tag,val["ss_at"],current/cap)
        return dict(line_V=v,MCU_corner=corner,fault=fault,SS_corner=mode,firmware_ready_ms=None if tr is None else tr*1000,
                    supervisor_release_ms=None if "reset_at" not in val else 1000*val["reset_at"],
                    SS_threshold_ms=None if "ss_at" not in val else 1000*val["ss_at"],
                    first_permitted_PWM_ms=1000*at if at else None,
                    first_modeled_driver_half_amplitude_ms=1000*first_gate if first_gate else None,
                    margin_after_READY_ms=1000*(at-tr) if at and tr is not None else None,
                    before_READY_PWM_peak_V=val["before_ready_pwm"],whole_run_PWM_peak_V=val["all_pwm"],
                    maximum_SS_V=val["maxss"],SS_uF=cap*1e6,SS_charge_uA=current*1e6,UA2_delay_ms=delay*1000)
    with ThreadPoolExecutor(min(2,a.workers)) as pool:
        data=list(pool.map(job,rows))
    csvout(a.out/"ready_before_pwm.csv",data)
    print("Completed",len(data),"MCU/manual reset/SS/clocks.",flush=True)

if __name__=="__main__":run()
