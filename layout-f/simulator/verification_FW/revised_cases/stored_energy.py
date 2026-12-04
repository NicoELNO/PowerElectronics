"""Independently join the switched input/output powers to the change in stored energy."""
import argparse
import json
import re
import shutil
from pathlib import Path

from build_cases import digest, replace_once, simulate
from matched_load import element
from run import csvout, measures


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for arg in ("cases","out","ngspice"):
        parser.add_argument("--"+arg,type=Path,required=True)
    a=parser.parse_args()
    rows=[]
    caps=("Cout","Cextra0","Cextra1","Cextra2","Cextra3","Cinput","Cc5","Cc6","Cfilm0","Cfilm1",
          "Cfilm2","Cdec1","Cdec2","Cboot1","Cboot2","Ccmdadd1","Ccmdadd2","Cuvref","Cpri","Csn")
    inductors=("Lout","Lmag","Lleak","Lj1guard","Lchoke","Lfoil0","Lfoil1","Lfoil2","Lbulkesl","Lfwroute")
    for v in (40,50,60):
        src=a.cases/str(v); dest=a.out/str(v)
        dest.mkdir(exist_ok=True,parents=True)
        cfg=json.loads((src/"conditions.json").read_text())
        if digest(src/"case.cir")!=cfg["deck_sha256"]:
            raise ValueError(f"{v} V source changed")
        for item in src.iterdir():
            if item.suffix.lower()==".lib" or item.name in ("spice.rc",".spiceinit"):
                shutil.copyfile(item,dest/item.name)
        deck=(src/"case.cir").read_text(encoding="latin1")
        saves={"v(or1)","v(or2)","v(ret)","v(j1protected)","v(filt_in)"}; groups={"output_bank":[],"other_storage":[]}
        for part in caps:
            row=re.search(r"^"+part+r"\s+(\S+)\s+(\S+)\s+",deck,re.I|re.M)
            n1,n2=row.group(1,2)
            for n in (n1,n2):
                if n!="0":saves.add(f"v({n})")
            drop=f"v({n1})" if n2=="0" else f"(v({n1})-v({n2}))"
            group="output_bank" if part=="Cout" or part.startswith("Cextra") else "other_storage"
            groups[group].append(f"({.5*element(deck,part):.14g}*{drop}^2)")
        for part in inductors:
            current=f"i({part.lower()})"
            saves.add(current)
            groups["other_storage"].append(f"({.5*element(deck,part):.14g}*{current}^2)")
        for line in re.findall(r"^Kpcb\w+\s+(Lfoil\d)\s+(Lfoil\d)\s+(\S+)",deck,re.I|re.M):
            pn,pm,k=line
            mutual=float(k)*(element(deck,pn)*element(deck,pm))**.5
            groups["other_storage"].append(f"({mutual:.14g}*i({pn.lower()})*i({pm.lower()}))")
        deck=deck.replace("\n.control","\n.save "+" ".join(sorted(saves))+"\n.control",1)
        probes=[
            f"let logic_pd_current=(v(or1)-v(ret))/{element(deck,'Ror1'):.14g}+(v(or2)-v(ret))/{element(deck,'Ror2'):.14g}",
            "meas tran logic_pulldowns_A avg logic_pd_current from=700u to=800u",
            "meas tran raw_rms_V rms v(j1protected) from=700u to=800u",
            "meas tran pa_rms_V rms v(filt_in) from=700u to=800u",
        ]
        for group,terms in groups.items():
            probes.extend([f"let {group}="+"+".join(terms),
                f"meas tran {group}_start find {group} at=700u",
                f"meas tran {group}_end find {group} at=800u",
                f"let {group}_watts=({group}_end-{group}_start)/0.0001",
                f"print {group}_watts"])
        deck=replace_once(deck,r"^quit\n.endc", "set numdgt=14\n"+"\n".join(probes)+"\nquit\n.endc")
        (dest/"case.cir").write_text(deck,encoding="latin1")
        logdata=simulate(a.ngspice.resolve(),dest,"case")
        m=measures(logdata)
        if abs(m.get("end_time",0)-.0008)>1e-10:raise ValueError("Incomplete power window")
        powers={}
        for group in groups:
            # ngspice MEAS prints a shorter mantissa than PRINT. Output and input
            # energies are tens of millijoules, so read the two endpoint values
            # at their original precision to limit cancellation error.
            powers[group]=m[group+"_watts"]
        storage=sum(powers.values())
        j1=m["eng_connector_w"];j7=m["eng_bridge_gate_driver_j7_w"];j2=m["eng_output_w"]
        rows.append(dict(input_V=v,PCB=cfg["parent_or_routed_board"],case_sha256=digest(dest/"case.cir"),
            parent_sha256=cfg["deck_sha256"],window_us="700–800",J1_W=j1,J7_driver_W=j7,J2_W=j2,
            logic_output_pulldowns_A=m["logic_pulldowns_a"],
            raw_rms_V=m["raw_rms_v"],pa_rms_V=m["pa_rms_v"],
            output_bank_energy_change_W=powers["output_bank"],other_storage_energy_change_W=powers["other_storage"],
            total_storage_energy_change_W=storage,input_minus_output_W=j1+j7-j2,corrected_stage_loss_W=j1+j7-j2-storage))
        csvout(a.out/"storage_power.csv",rows)
        print(v,round(storage,6),round(rows[-1]["corrected_stage_loss_W"],6),flush=True)


if __name__=="__main__":
    main()
