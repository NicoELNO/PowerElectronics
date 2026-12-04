"""Vary the holdoff time constant, sensor threshold and retained charge in the secondary UV branch."""
import argparse
import json
import re
import shutil
from pathlib import Path

from build_cases import digest, replace_once, simulate
from run import csvout, measures


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for opt in ("startup","out","ngspice"):
        p.add_argument("--"+opt,type=Path,required=True)
    a=p.parse_args()
    a.out.mkdir(parents=True,exist_ok=True)
    rows=[]
    for v in (40,50,60):
        for speed in ("fast","slow"):
            src=a.startup/f"{v}_{speed}"
            cfg=json.loads((src/"conditions.json").read_text())
            original=(src/"case.cir").read_text(encoding="latin1")
            if digest(src/"case.cir")!=cfg["deck_sha256"]:
                raise ValueError(f"{src} is not the measured population")
            for name,tau,v_init in (("fastest_early_UV",.08,0),("slowest_early_UV",.32,0),
                                     ("retained_early_UV",.32,1.70)):
                dest=a.out/f"{v}_{speed}_{name}"
                dest.mkdir(parents=True,exist_ok=True)
                for f in src.iterdir():
                    if f.suffix.lower()==".lib" or f.name in ("spice.rc",".spiceinit"):
                        shutil.copyfile(f,dest/f.name)
                deck=replace_once(original,r"^Cuvref fwuvref s0 .*",
                                  f"Cuvref fwuvref s0 {tau/1e5:.12g} IC={v_init}")
                deck=replace_once(deck,r"^Ruvins fwuvref s0 .*","Ruvins fwuvref s0 227Meg")
                deck=replace_once(deck,r"^Iuvbias fwuvref s0 .*","Iuvbias fwuvref s0 -1.2n")
                deck=deck.replace("V(fwuvplus,fwuvref)-(-0.08/", "V(fwuvplus,fwuvref)-(0.08/")
                if "V(fwuvplus,fwuvref)-(0.08/" not in deck:
                    raise ValueError("Upper-going UV threshold perturbation was not applied")
                # The retained 1.70 V includes a charged UV capacitor and a
                # discharged J2 at restart, independently stressed beyond the
                # 2.5*exp(-195/320) fast-start discharge estimate of 1.36 V.
                deck=re.sub(r"^linearize .*\nwrdata envelope.dat .*\n","",deck,flags=re.M)
                (dest/"case.cir").write_text(deck,encoding="latin1")
                m=measures(simulate(a.ngspice.resolve(),dest,"case"))
                physical=cfg["initialization"]
                if m.get("tlast",0)<physical.get("ramp_end_s",.915)-1e-8:raise ValueError(f"{dest}: truncated")
                rows.append(dict(input_V=v,startup=speed,case=name,R_times_C_ms=1000*tau,
                    initial_cap_V=v_init,UV_threshold_error_V=.080,precision_reference_bias_A=-1.2e-9,
                    insulation_ohm=227e6,PCB=cfg["parent_or_routed_board"],case_sha256=digest(dest/"case.cir"),
                    SS_cap_uF=physical.get("SS_cap_uF"),ramp_end_s=m["tlast"],
                    J2_max_V=m["peak"],J2_end_V=m["final"],mean_choke_peak_A=m["choke_peak"],
                    J1_peak_after_READY_A=m["max_input"],first_90pct_ms=1000*m["at90"]))
                csvout(a.out/"delay_and_charge.csv",rows)
                print(v,speed,name,rows[-1]["J2_max_V"],flush=True)


if __name__=="__main__":
    main()
