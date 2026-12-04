"""Reallocate the observed native capacitor-bank ripple across tolerance/ESR corners."""
import csv
import json
from pathlib import Path

import numpy as np
import matplotlib.pyplot as plt

HERE=Path(__file__).resolve().parent
PARTS=("C3","C7","C8","C9","C10")


def main():
    m=json.loads((HERE/"output_bus_fine.json").read_bytes())
    board_r=np.array(m["R20_mohm"])*.001*(1+.00393*80)
    board_l=np.array(m["L_nH"])*1e-9
    capacitance=np.array([150,560,560,560,560])*1e-6
    rating=np.array([4.2,5.4,5.4,5.4,5.4])
    max_esr=np.array([13,12,12,12,12])*1e-3
    rows=[]
    for line in (40,50,60):
        waves=np.load(HERE/f"output_branch_fine_cases/{line}/capacitor_periods.npz")
        t,y=waves["t"],waves["currents"]
        spectrum=np.fft.rfft(y.sum(axis=1)-y.sum(axis=1).mean())[1:]
        omega=2j*np.pi*np.fft.rfftfreq(len(t),np.mean(np.diff(t)))[1:]
        dc_blocks=np.broadcast_to(board_r,(len(omega),5,5))
        base=dc_blocks+omega[:,None,None]*board_l
        eye=np.eye(5)
        for selected in (None,*range(5)):
            caps=capacitance.copy();esr=max_esr.copy()
            label="all nominal C / listed max ESR"
            if selected is not None:
                # The series specifies a maximum ESR only. This is a declared four-to-one mismatch screen.
                caps*=.8;caps[selected]=1.2*capacitance[selected];esr[selected]*=.25
                label=f"{PARTS[selected]} +20% C, 25% of listed ESR; others -20% C, listed ESR"
            imped=base+eye[None]*(esr[None,None,:]+1/(omega[:,None,None]*caps[None,None,:]))
            one=np.ones((len(omega),5,1))
            adm=np.linalg.solve(imped,one).squeeze(axis=2)
            currents=spectrum[:,None]*adm/adm.sum(axis=1)[:,None]
            energy=2*np.abs(currents/len(t))**2
            if len(t)%2==0:energy[-1]/=2
            rms=np.sqrt(energy.sum(0))
            for i,r in enumerate(PARTS):
                native=float(np.std(y[:,i]))
                rows.append(dict(input_V=line,corner=label,reference=r,AC_rms_A=float(rms[i]),
                    rated_hot_100kHz_A=rating[i],percent_of_hot_reference_rating=100*rms[i]/rating[i],
                    native_ripple_rms_A=native,relative_native_difference_when_nominal=(rms[i]/native-1 if selected is None else ""),
                    board_sha256=m["board_sha256"]))
    with (HERE/"output_bank_tolerance.csv").open("w",encoding="utf-8",newline="") as file:
        cw=csv.DictWriter(file,fieldnames=rows[0]);cw.writeheader();cw.writerows(rows)
    colors=("#535f6b","#89a1a0","#007774","#bf7a4c","#9a8b7b")
    fig,ax=plt.subplots(1,2,figsize=(10.5,4.2))
    fig.subplots_adjust(left=.085,right=.97,top=.81,bottom=.225,wspace=.31)
    for r,col in zip(PARTS,colors):
        baseline=[q for q in rows if q["reference"]==r and q["corner"].startswith("all nominal")]
        x=[q["input_V"] for q in baseline]
        ax[0].plot(x,[1000*q["native_ripple_rms_A"] for q in baseline],"o-",label=r,color=col,lw=2.2 if r=="C8" else 1.2,ms=4)
        upper=[max(q["percent_of_hot_reference_rating"] for q in rows if q["reference"]==r and q["input_V"]==v) for v in x]
        ax[1].plot(x,upper,"o-",label=r,color=col,lw=2.2 if r=="C8" else 1.2,ms=4)
    ax[0].set_ylabel("AC-only RMS current (mA)");ax[0].set_title("Native routed bank",loc="left",fontsize=10)
    ax[1].set_ylabel("Percentage of 105 °C / 100 kHz rating")
    ax[1].set_ylim(bottom=0);ax[1].set_title("Largest fraction in the C / ESR mismatch screen",loc="left",fontsize=10)
    for a in ax:
        a.set_xticks([40,50,60]);a.set_xlabel("Input voltage (V)")
        a.spines[["top","right"]].set_visible(False);a.grid(axis="y",alpha=.22)
    ax[0].legend(frameon=False,fontsize=8,ncol=2)
    fig.suptitle("Output capacitor current · 5 A load",x=.085,ha="left",fontsize=14)
    fig.text(.085,.075,"Each branch includes its own capacitor ESR and the coupled 100 C feed/return copper. The ESR mismatch uses 0.25x and 1x the listed maximum.",fontsize=8)
    fig.text(.085,.027,"PCB SHA-256  "+m["board_sha256"],fontsize=7.6,fontfamily="monospace",color="#43545b")
    fig.savefig(HERE/"output_capacitor_currents.png",dpi=185)
    plt.close(fig)


if __name__=="__main__":
    main()
