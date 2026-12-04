"""Replay a physical soft-start or REF5025 NR capacitor change and transplant its own worst envelope sample."""
import argparse
import json
import re
from pathlib import Path
import shutil
import subprocess
import sys

from build_cases import digest, measures, replace_once, simulate, switched_window


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for opt in ("startup","out","inputs","calibration","params","ngspice"):
        p.add_argument("--"+opt,type=Path,required=True)
    p.add_argument("--nr-uf",type=float)
    p.add_argument("--ss-uf",type=float)
    p.add_argument("--line",type=int,default=60)
    p.add_argument("--speed",default="slow")
    p.add_argument("--lead-us",type=float,default=0)
    p.add_argument("--end-s",type=float,help="Envelope duration (defaults to that of the source deck)")
    p.add_argument("--native-full",action="store_true",help="Run the full 0.8 ms window plus any requested lead")
    a=p.parse_args()
    root=a.out.resolve();env=root/"envelope";window=root/("window_full" if a.native_full else "window")
    env.mkdir(parents=True,exist_ok=True);window.mkdir(parents=True,exist_ok=True)
    for f in [*a.startup.glob("*.lib"),*a.startup.glob("*.LIB"),a.startup/".spiceinit",a.startup/"spice.rc",a.startup/"channels.json"]:
        shutil.copyfile(f,env/f.name)
    s=(a.startup/"case.cir").read_text(encoding="latin1")
    if a.nr_uf is not None:s=replace_once(s,r"^Cnr nr s0 \S+$",f"Cnr nr s0 {a.nr_uf:.12g}u")
    if a.ss_uf is not None:s=replace_once(s,r"^(Css ss 0 )\S+",lambda m:m[1]+f"{a.ss_uf:.12g}u")
    base_end=float(re.search(r"^\.tran 20u (\S+) ",s,flags=re.M)[1])
    a.end_s=base_end if a.end_s is None else a.end_s
    if a.end_s<.915:raise ValueError("The startup envelope needs at least 0.915 seconds")
    if a.end_s!=base_end:
        s=replace_once(s,r"^(\.tran 20u )\S+ ",lambda m:m[1]+f"{a.end_s:g} ")
        s,n=re.subn(r"^(meas tran (?:final|full_input|busfinal) avg .*?) from=\S+ to=\S+",
            lambda m:f"{m[1]} from={a.end_s-.006:.9g} to={a.end_s:.9g}",s,flags=re.M|re.I)
        if n!=3:raise ValueError("Missing voltage/current means in the end-of-ramp window")
    previous=(env/"case.cir").read_text(encoding="latin1") if (env/"case.cir").exists() else ""
    (env/"case.cir").write_text(s,encoding="latin1")
    exe=a.ngspice.resolve()
    prior_metrics=env/"metrics.json"
    if previous==s and prior_metrics.exists() and (env/"envelope.dat").exists():
        m=json.loads(prior_metrics.read_text())
    else:
        m=measures(simulate(exe,env,"case"))
    if m.get("tlast",0)<a.end_s-1e-5:raise ValueError("Incomplete startup envelope")
    (env/"metrics.json").write_text(json.dumps(m,indent=2))
    print("Envelope",m,flush=True)
    params=json.loads(a.params.read_text(encoding="utf-8-sig"))
    cal=json.loads(a.calibration.read_text(encoding="utf-8-sig"))
    w,meta,_=switched_window(a.inputs.resolve()/"layout_e_bypass_selection",window,params,cal,exe,
                             a.line,a.speed,env,"worst",a.lead_us*1e-6,a.end_s-.001)
    if a.ss_uf is not None:w=replace_once(w,r"^(Css ss 0 )\S+",lambda m:m[1]+f"{a.ss_uf:.12g}u")
    (window/"case.cir").write_text(w,encoding="latin1")
    (window/"conditions.json").write_text(json.dumps(dict(parent_or_routed_board=params["board_sha256"],
        initialization=meta,circuit_sha256=digest(window/"case.cir"),CP3_effective_uF=a.nr_uf,CSS_effective_uF=a.ss_uf),indent=2))
    if a.native_full:
        m=measures(simulate(exe,window,"case"))
        if m.get("last",0)<.0008+a.lead_us*1e-6-2e-8:raise ValueError("Incomplete native window")
        (window/"metrics.json").write_text(json.dumps(m,indent=2))
        print("Full native",m,flush=True)
    else:
        subprocess.run([sys.executable,str(Path(__file__).with_name("startup_trip.py")),"--case",str(window),
                        "--out",str(root/"chronology"),"--ngspice",str(exe)],check=True,
                       creationflags=getattr(subprocess,"BELOW_NORMAL_PRIORITY_CLASS",0))


if __name__=="__main__":main()
