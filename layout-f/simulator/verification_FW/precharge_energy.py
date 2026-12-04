"""Screen the AC05 precharge resistor against the exact manufacturer's single-pulse curve."""
import csv
import argparse
from pathlib import Path
import numpy as np
import pymupdf

VERIFY=Path(__file__).resolve().parent
ROOT=VERIFY.parent

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sequence",type=Path,default=ROOT/"simulation_FW/results/sequence_ngspice.csv")
    parser.add_argument("--out",type=Path,default=VERIFY/"precharge_resistor_energy.csv")
    args=parser.parse_args()
    with pymupdf.open(ROOT/"sources/Layout_FW/Vishay_AC05_pulse_curves.pdf") as document:
        page=document[5]
        assert any(word[4]=="AC05" and word[0]>300 and 505<word[1]<530 for word in page.get_text("words"))
        vectors=[g for g in page.get_drawings() if g["rect"].x0>340 and 345<g["rect"].y0<370 and g["rect"].width>175]
        frame=next(g["rect"] for g in vectors if len(g["items"])==1 and g["rect"].height>120)
        line=next(g for g in vectors if len(g["items"])>80 and g["rect"].height>100)
        points=[]
        for item in line["items"]:
            if item[0]=="l":points.extend([item[1],item[2]])
        x,y=np.array(sorted(set((q.x,q.y) for q in points))).T
    log_r=(x-frame.x0)/frame.width*5-1
    log_w=3-(y-frame.y0)/frame.height*7
    resistance=np.linspace(9.5,10.5,501)
    energy=resistance*10**np.interp(np.log10(resistance),log_r,log_w)
    k=int(np.argmin(energy));en=float(energy[k])
    seq=args.sequence
    with seq.open(encoding="utf-8-sig") as file:cases=list(csv.DictReader(file))
    out=[]
    for v in (40,50,60):
        hits=[r for r in cases if int(float(r["line_V"]))==v and r["fault"]=="normal" and r["sense"]=="PA"]
        r=max(hits,key=lambda q:float(q["all_prestart_Rpre_J"]))
        total=float(r["all_prestart_Rpre_J"])
        out.append(dict(input_V=v,RPRE1="AC05000001009JAC00",tol_percent=5,source_corner=r["corner"],normal_cases=len(hits),
                        native_cold_charge_J=float(r["cold_charge_J"]),native_total_prestart_J=total,
                        minimum_curve_J=en,limiting_resistance_ohm=resistance[k],screen_remaining_J=en-total,
                        energy_utilization_percent=100*total/en,capacity_applicability="Single short pulse, typically <=10 ms, manufacturer p. 6. Repetitive case uses separate pulse and cooling curves."))
    args.out.parent.mkdir(parents=True,exist_ok=True)
    with args.out.open("w",encoding="utf-8-sig",newline="") as file:
        w=csv.DictWriter(file,out[0]);w.writeheader();w.writerows(out)
    print(out)

if __name__=="__main__":main()
