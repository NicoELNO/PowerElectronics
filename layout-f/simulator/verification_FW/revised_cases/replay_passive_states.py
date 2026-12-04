"""Reconstruct filter and output-bank stored energy from the measured J2 and bridge-bus histories."""
import argparse
import json
from pathlib import Path
import re
import shutil
import sys

import numpy as np

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"optical_nonlinearity"))
from settled_pilot import simulate
from regulated_and_return import sha
sys.path.insert(0,str(HERE.parents[1]/"simulation_FW"))
from run import measures


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for k in ("case","out","ngspice"):p.add_argument("--"+k,type=Path,required=True)
    p.add_argument("--time-ms",type=float,default=49)
    p.add_argument("--recorded-tail",type=Path,help="A native continuation with independently validated overlap and a measured end")
    a=p.parse_args();src=a.case.resolve();d=a.out.resolve();d.mkdir(parents=True,exist_ok=True)
    cfg=json.loads((src/"conditions.json").read_text());source=(src/"case.cir").read_text(encoding="latin1")
    stop=a.time_ms*.001;start=stop-.003
    parent_end=measures((src/"case.log").read_text(encoding="latin1"))["end_time"]
    registered=np.loadtxt(src/"event_uniform.dat",usecols=(0,1,5))
    registered=registered[registered[:,0]<=parent_end]
    secondary=None
    if a.recorded_tail:
        tail=a.recorded_tail.resolve()
        outcome=json.loads((tail/"overlap_result.json").read_text())
        meta=json.loads((tail/"conditions.json").read_text())
        secondary=measures((tail/"case.log").read_text(encoding="latin1"))["end_time"]
        if not (outcome["overlap_accepted"] and outcome["board_sha256"]==cfg["board_sha256"]
                and outcome["replay_case_sha256"]==sha(tail/"case.cir") and meta["parent_log_sha256"]==sha(src/"case.log")):
            raise ValueError("Appended measured history has no verified overlap")
        tailwave=np.loadtxt(tail/"replay_uniform.dat",usecols=(0,1,5))
        tailwave=tailwave[tailwave[:,0]<=secondary];tailwave[:,0]+=meta["shifted_seconds"]
        registered=np.vstack((registered,tailwave[tailwave[:,0]>parent_end]))
    if not start<stop<=registered[-1,0]:raise ValueError("Selected interval exceeds the true observed time")
    t=np.r_[start,registered[(registered[:,0]>start)&(registered[:,0]<stop),0],stop]
    physical=source[:source.index("\nRsense ")]+source[source.index("\nResr "):source.index("\nBload ")]
    physical+=source[source.index("\nRextra0 "):source.index("\n.include reference.lib")]
    physical+="\nVreference s0 0 0\n"
    def drive(name,node,index):
        y=np.interp(t,registered[:,0],registered[:,index])
        pairs=[f"{(tt-start):.12g} {yy:.13g}" for tt,yy in zip(t,y)]
        return f"V{name} {node} 0 PWL(\n"+"\n".join("+ "+" ".join(pairs[i:i+10]) for i in range(0,len(pairs),10))+"\n+ )\n"
    probe={}
    for line in physical.splitlines():
        term=line.split()
        if not term:continue
        if term[0].lower().startswith("c"):probe[term[0]]=f"v({term[1]},{term[2]})" if term[2]!="0" else f"v({term[1]})"
        elif term[0].lower().startswith("l"):probe[term[0]]=f"i({term[0]})"
    physical+=drive("recordedbus","bus",2)+drive("recordedJ2","out",1)
    signals=" ".join(probe.values())
    physical+=f"\n.options method=gear maxord=2 reltol=1e-4\n.tran 10n .003 .0029998 45n uic\n.control\nset numdgt=14\nrun\nset wr_singlescale\nwrdata states.dat {signals}\nquit\n.endc\n.end\n"
    (d/"case.cir").write_text(physical,encoding="latin1")
    for n in ("spice.rc",".spiceinit"):shutil.copyfile(src/n,d/n)
    simulate(a.ngspice.resolve(),d,"case")
    last=np.atleast_2d(np.loadtxt(d/"states.dat"))[-1]
    if not np.isclose(last[0],.003,atol=1e-10,rtol=0) or len(last)!=len(probe)+1:raise ValueError("Incomplete driven input/filter reconstruction")
    report=dict(board_sha256=cfg["board_sha256"],true_observation_end_s=parent_end,target_s=stop,
                preceding_driven_interval_ms=3,parent_native_sha256=sha(src/"case.cir"),
                measured_wave_sha256=sha(src/"event_uniform.dat"),fixture_sha256=sha(d/"case.cir"),
                initial_condition_netlist_direction=dict(zip(probe,map(float,last[1:]))))
    if a.recorded_tail:
        report.update(tail_actual_local_end_s=secondary,tail_native_sha256=sha(tail/"case.cir"),
                      tail_measured_wave_sha256=sha(tail/"replay_uniform.dat"),tail_origin_s=meta["shifted_seconds"])
    (d/"passive_states.json").write_text(json.dumps(report,indent=2));print(json.dumps(report,indent=2))


if __name__=="__main__":main()
