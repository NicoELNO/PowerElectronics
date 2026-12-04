"""Compare the routed operating points with the voltage and current stated in Vishay sheet 83717."""
import argparse
import json
import re

import numpy as np
import pymupdf
from phase_band import HERE, device_model, read, write
from compare_to_datasheet import SHEET, data_at


def main(args):
    root=HERE/"phase_band"/args.population
    with pymupdf.open(SHEET) as doc:
        paths=doc[4].get_drawings()
    fig12=paths[189]["rect"]
    assert 372<fig12.x0<373
    curves=device_model.load_curves();anchors=device_model.anchors()
    rows=[];at_room=[]
    for corner in ("nominal","upper_reference"):
        for r in read(root/corner/"native_loops_and_bias.csv"):
            m=re.fullmatch(r"Fixed device, (-?\d+) C",r["optical_specimen"])
            if not m:continue
            temp=int(m[1]);ctr=float(r["dc_CTR_anchor"])
            device=device_model.sample(curves,ctr,anchors[ctr],temp)
            led=float(r["LED_mA"]);collector=float(r["collector_mA"]);vce=float(r["VCE_V"])
            assert abs(float(device.dc(led/1000))*1000*np.tanh(vce/.15)-collector)<.00001
            family=r["family"]
            pole=16000 if family in ("nominal","light_typical") else 5000
            if family=="minimum":
                seed=(root/"power_state_decks"/r["seed"]).read_text()
                cap=float(re.search(r"(?m)^Copto opto 0 (\S+)",seed)[1])
                pole=round(1/(2*np.pi*1000*cap))
            datum=dict(board_sha256=args.board,reference_corner=corner,family=family,input_V=int(r["input_V"]),
                        J2_load_A=float(r["load_A"]),room_CTR_anchor=ctr,optical_curve_degC=temp,
                        installed_IF_mA=led,installed_IC_mA=collector,installed_VCE_V=vce,
                        installed_DC_CTR=collector/led,incremental_CTR=float(device.slope(led/1000))*np.tanh(vce/.15),
                        modeled_optical_pole_Hz=pole,Vishay_fig12_typical_kHz_at_VCC_5V=data_at(collector,paths[217],fig12,False),
                        fast_crossover_Hz=float(r["fast_crossover_Hz"]),fast_PM_deg=float(r["fast_PM_deg"]))
            rows.append(datum)
            if temp==25 and corner=="nominal":at_room.append(datum)
    if len(rows)!=210 or len(at_room)!=15:raise ValueError("Missing nonlinear optical samples")
    write(root/"4N35_model_and_supplier.csv",rows)
    write(root/"4N35_room_per_line.csv",at_room)
    checks=dict(board_sha256=args.board,manufacturer="Vishay",order_code="4N35-X006",datasheet="83717",
                guaranteed_min_CTR_at_10mA_IF_and_10V_VCE={"25_degC":1.0,"minus55_to_100_degC":.4},
                collector_network="1 kΩ to the 5.1 V reference and 1 kΩ to AGND, loaded by CF2 and both compensation branches.",
                fig9="Typical normalized DC CTR at 5 V VCE. Absolute scaling is fixed at the room sample bias.",
                fig12="Typical CTR frequency vs collector current with a 5 V supply.",
                specified_pole_at_installed_bias=None,specified_minimum_incremental_CTR_at_installed_bias=None,
                room_sensitivity="16 kHz matched nominal. Tolerance sweep includes 5–30 kHz.",
                tested_optical_LED_mA=[min(r["installed_IF_mA"] for r in rows),max(r["installed_IF_mA"] for r in rows)],
                section="Vishay 83717, electrical characteristics p. 3 and figures 9 and 12 on p. 5")
    (root/"4N35_assumptions.json").write_text(json.dumps(checks,indent=2),encoding="utf-8")
    import matplotlib;matplotlib.use("Agg");import matplotlib.pyplot as plt
    fig,ax=plt.subplots(1,2,figsize=(9,4),layout="constrained")
    group_names={"nominal":"5 A, room gain","weak_rated":"5 A, weak","light_typical":"1.5 A, room gain","weak_light":"1.5 A, weak"}
    for tag,label in group_names.items():
        series=sorted((r for r in at_room if r["family"]==tag),key=lambda r:r["input_V"])
        lines=[r["input_V"] for r in series]
        ax[0].plot(lines,[r["installed_IF_mA"] for r in series],"o-",label=label)
    ax[0].set_ylabel("LED forward current (mA)");ax[0].set_xlabel("Input (V)")
    for tag,label in (("nominal","5 A"),("light_typical","1.5 A")):
        series=sorted((r for r in at_room if r["family"]==tag),key=lambda r:r["input_V"])
        ax[1].plot([r["input_V"] for r in series],[r["Vishay_fig12_typical_kHz_at_VCC_5V"] for r in series],"o-",label="Vishay typical, "+label)
    ax[1].axhline(16,color=".25",ls="--",lw=1,label="Matched model, 16 kHz")
    ax[1].axhspan(5,30,color="gray",alpha=.12,label="Model range, 5–30 kHz")
    ax[1].set_ylabel("Optical frequency (kHz)");ax[1].set_xlabel("Input (V)")
    for axis in ax:
        axis.set_xticks([40,50,60]);axis.grid(alpha=.22);axis.legend(frameon=False,fontsize=8)
    ax[0].legend(frameon=False,fontsize=8,ncol=2,loc="center",bbox_to_anchor=(.50,.66))
    fig.suptitle(f"Vishay 4N35-X006 · routed Layout F {args.board[:12]}\n27 °C circuit, 25 °C optical curve · manufacturer frequency curve at 5 V",fontsize=11)
    fig.savefig(root/"4N35_operating_bias.png",dpi=180);plt.close(fig)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--population",required=True);p.add_argument("--board",required=True)
    main(p.parse_args())
