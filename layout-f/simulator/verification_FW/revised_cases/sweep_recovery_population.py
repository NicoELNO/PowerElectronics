"""Screen alternate fitted CF3 and CP2 values in matched, settled load fixtures."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import re
import shutil
import sys

import numpy as np

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"optical_nonlinearity"))
from settled_pilot import simulate, settling, measures


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for argument in ("source","out","ngspice"):p.add_argument("--"+argument,type=Path,required=True)
    p.add_argument("--cf3-uf",nargs="+",type=float,required=True)
    p.add_argument("--cp2-nf",nargs="+",type=float,required=True)
    p.add_argument("--corners",nargs="+",choices=("nominal","upper_reference"),default=["nominal","upper_reference"])
    p.add_argument("--lines",nargs="+",type=int,choices=(40,50,60),default=[40,50,60])
    p.add_argument("--uv-fall-shift",type=float,default=0,help="Change in J2-referred UV assertion voltage")
    p.add_argument("--uv-rise-shift",type=float,default=0,help="Change in J2-referred UV release voltage")
    p.add_argument("--uv-limit",type=float,help="Existing LED-shunt series resistor in ohms")
    p.add_argument("--ov-fall-shift",type=float,default=0,help="Change in J2-referred OV release voltage")
    p.add_argument("--ov-rise-shift",type=float,default=0,help="Change in J2-referred OV assertion voltage")
    p.add_argument("--ov-limit",type=float,help="Existing TL431 cathode sink resistor in ohms")
    a=p.parse_args()
    a.out.mkdir(parents=True,exist_ok=True)
    results=[]
    for corner in a.corners:
        for line in a.lines:
            src=a.source/corner/str(line)
            cond=json.loads((src/"conditions.json").read_text())
            original=(src/"averaged.cir").read_text(encoding="latin1")
            for cf3 in a.cf3_uf:
                for cp2 in a.cp2_nf:
                    case=a.out/f"CF3_{cf3:g}u_CP2_{cp2:g}n"/corner/str(line)
                    case.mkdir(parents=True,exist_ok=True)
                    body=original
                    for ref,value in (("Ccmdadd1",cf3*1e-6),("Cacc_int",cp2*1e-9)):
                        body,n=re.subn(r"^("+ref+r"\s+\S+\s+\S+)\s+\S+",lambda m:m[1]+f" {value:.12g}",body,flags=re.M|re.I)
                        if n!=1:raise ValueError(f"{case}: unknown capacitor {ref}")
                    for hi,lo,low_offset,high_offset in (
                            ("UVHI","UVLO",a.uv_fall_shift,a.uv_rise_shift),
                            ("FWHI","FWLO",a.ov_fall_shift,a.ov_rise_shift)):
                        if not low_offset and not high_offset:continue
                        for name,sign in ((hi,1),(lo,-1)):
                            def move(m):
                                center=float(m[2])+sign*(low_offset+high_offset)/2
                                hysteresis=float(m[3])+(high_offset-low_offset)/2
                                if hysteresis<=0:raise ValueError("Inverted threshold order")
                                return m[1]+f"Vt={center:.14g} Vh={hysteresis:.14g})"
                            body,n=re.subn(r"^(\.model "+name+r" .*?)Vt=(\S+) Vh=([^\s)]+)\)",move,body,flags=re.M|re.I)
                            if n!=1:raise ValueError(f"{case}: missing hysteresis model {name}")
                    if a.uv_limit is not None:
                        body,n=re.subn(r"^(Ruvlimit fwuvdrain fbk )\S+",lambda m:m[1]+f"{a.uv_limit:.12g}",body,flags=re.M|re.I)
                        if n!=1:raise ValueError("Missing physical LED bypass limiter")
                    if a.ov_limit is not None:
                        body,n=re.subn(r"^(Rovlimit fbk fwovdrain )\S+",lambda m:m[1]+f"{a.ov_limit:.12g}",body,flags=re.M|re.I)
                        if n!=1:raise ValueError("Missing physical cathode pull-down limiter")
                        body,n=re.subn(r"^(let ov_current=\(v\(fbk\)-v\(fwovdrain\)\)/)\S+",
                                       lambda m:m[1]+f"{a.ov_limit:.12g}",body,flags=re.M|re.I)
                        if n!=1:raise ValueError("Missing OV measurement")
                    for fn in ("reference.lib","spice.rc",".spiceinit"):shutil.copyfile(src/fn,case/fn)
                    row=dict(board=cond["board_sha256"],line_V=line,corner=corner,CF3_uF=cf3,CP2_nF=cp2,
                             UV_fall_offset_V=a.uv_fall_shift,UV_rise_offset_V=a.uv_rise_shift,UV_limit_ohm=a.uv_limit,
                             OV_fall_offset_V=a.ov_fall_shift,OV_rise_offset_V=a.ov_rise_shift,OV_limit_ohm=a.ov_limit,
                             source_cir_sha256=hashlib.sha256((src/"averaged.cir").read_bytes()).hexdigest())
                    try:
                        alternatives=(None,
                            "reltol=0.0002 abstol=0.1n vntol=0.3u method=gear maxord=2 gmin=1e-10 cshunt=5f",
                            "reltol=0.001 abstol=0.1n vntol=1u method=trap maxord=2 gmin=1e-10 cshunt=10f")
                        for k,options in enumerate(alternatives):
                            deck=body if options is None else re.sub(r"^\.option.*",lambda _:".option "+options,body,flags=re.M)
                            (case/"averaged.cir").write_text(deck,encoding="latin1")
                            try:
                                metrics=measures(simulate(a.ngspice.resolve(),case,"averaged"));break
                            except RuntimeError:
                                if k==len(alternatives)-1:raise
                        if metrics.get("final_t",0)<.04600124:raise ValueError("Incomplete observation")
                        t,v=np.loadtxt(case/"avg_trace.dat",usecols=(0,1)).T
                        row.update(before_V=metrics["before"],peak_V=metrics["peak"],rise_mV=1000*(metrics["peak"]-metrics["before"]),
                                   return_min_V=metrics["rmin"],peak_model_current_A=metrics["rmax"],
                                   return_recovery_ms=settling(t,v,.00600125),error="")
                    except (RuntimeError, ValueError) as err:
                        row.update(before_V="",peak_V="",rise_mV="",return_min_V="",peak_model_current_A="",
                                   return_recovery_ms="",error=str(err)[-350:])
                    row["simulation_sha256"]=hashlib.sha256((case/"averaged.cir").read_bytes()+(case/"reference.lib").read_bytes()).hexdigest()
                    results.append(row)
                    with (a.out/"population_screen.csv").open("w",newline="",encoding="utf-8") as file:
                        w=csv.DictWriter(file,results[0]);w.writeheader();w.writerows(results)
                    print(line,corner,cf3,cp2,row["peak_V"],row["return_min_V"],row["return_recovery_ms"],row["error"],flush=True)


if __name__=="__main__":main()
