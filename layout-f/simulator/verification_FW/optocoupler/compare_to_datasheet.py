"""Read the manufacturer's vector plots at each bias; draw the resulting FW comparison."""
import csv
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pymupdf

HOME = Path(__file__).resolve().parent
SHEET = HOME.parents[1] / "sources/Layout_FW/Vishay_4N35X_83717.pdf"


def points(path):
    samples = []
    t = np.linspace(0, 1, 41)[:, None]
    for kind, a, b, c, d in path["items"]:
        assert kind == "c"
        vals = [(1-t)**3, 3*(1-t)**2*t, 3*(1-t)*t*t, t**3]
        samples.append(sum(v * np.array(p) for v,p in zip(vals,(a,b,c,d))))
    return np.vstack(samples)


def data_at(x, path, rect, linear_y):
    px, py = points(path).T
    logx = (px-rect.x0)/rect.width*3 - 1
    if not logx.min() <= np.log10(x) <= logx.max():
        return None
    ry = (rect.y1 - np.interp(np.log10(x),logx,py)) / rect.height
    return 1.2*ry if linear_y else 10**(3*ry)


def write(path, rows):
    with path.open("w",encoding="utf-8",newline="") as handle:
        wr=csv.DictWriter(handle,fieldnames=rows[0]);wr.writeheader();wr.writerows(rows)


def analyze():
    pg = pymupdf.open(SHEET)[4]
    paths = pg.get_drawings()
    fig9,fig12=paths[42]["rect"],paths[189]["rect"]
    assert 106 < fig9.x0 < 107 and 372 < fig12.x0 < 373
    def normalized(led):
        vs=[data_at(led,paths[i],fig9,True) for i in range(61,68)]
        return (min(vs),max(vs)) if all(v is not None for v in vs) else (None,None)
    def ac_dc_ratio(led):
        # IC = IF * CTR(IF); dIC/dIF divided by DC CTR is 1 + d(log CTR)/d(log IF).
        delta=.02
        one=[1+(np.log(data_at(led*np.exp(delta),paths[i],fig9,True))-
                np.log(data_at(led*np.exp(-delta),paths[i],fig9,True)))/(2*delta)
             for i in range(61,68)]
        return min(one),max(one)
    def frequency(collector):
        return data_at(collector,paths[217],fig12,False)
    with (HOME/"operating_points.csv").open(encoding="utf-8") as handle:
        rows=list(csv.DictReader(handle))
    for r in rows:
        assert abs(float(r["J2_bias_balance_mA"])) < 5
        assert abs(float(r["prior_to_final_LED_drift_uA"])) < 6
        led=float(r["LED_mA"]);lo,hi=normalized(led);f=frequency(float(r["collector_mA"]))
        slope_min,slope_max=ac_dc_ratio(led)
        r.update(typical_normalized_CTR_min_fig9=round(lo,3),typical_normalized_CTR_max_fig9=round(hi,3),
                 typical_incremental_over_DC_CTR_min_fig9=round(slope_min,3),
                 typical_incremental_over_DC_CTR_max_fig9=round(slope_max,3),
                 typical_CTR_frequency_kHz_fig12=round(f,2),fig9_VCE_V=5,fig12_VCC_V=5,
                 guaranteed_CTR_at_installed_bias="not specified",
                 guaranteed_pole_at_installed_bias="not specified")
    write(HOME/"supplier_comparison.csv",rows)
    circuit_window = HOME.parent/"power/current_sense.csv"
    if circuit_window.exists():
        with circuit_window.open(encoding="utf-8-sig") as file:
            closed = {int(r["input_V"]):r for r in csv.DictReader(file)}
        validation = []
        for r in rows:
            if float(r["load_A"])!=5 or float(r["DC_CTR_assumption"])!=.9:
                continue
            q=closed[int(r["input_V"])]
            low,high=(float(q[k]) for k in ("normal_control_command_min_V","normal_control_command_max_V"))
            assert 0<low<=high<.5
            v_low, v_high = [1.41393442623 + 2.50819672131*v for v in (low, high)]
            validation.append(dict(line_V=r["input_V"],fixture_VCE_V=r["VCE_V"],
                full_closed_loop_VCE_min_V=v_low,full_closed_loop_VCE_max_V=v_high,
                fixture_minus_midpoint_mV=1000*(float(r["VCE_V"])-(v_low+v_high)/2),
                fixture_LED_mA=r["LED_mA"], closed_loop_DC_equivalent_LED_min_mA=(5.1-2*v_high)/.9,
                closed_loop_DC_equivalent_LED_max_mA=(5.1-2*v_low)/.9,
                board_sha256=r["board_sha256"]))
        write(HOME/"closed_loop_5A_crosscheck.csv",validation)
    fig,ax=plt.subplots(1,2,figsize=(10.8,4.4))
    fig.subplots_adjust(left=.085,right=.98,top=.81,bottom=.245,wspace=.31)
    for ctr,sym,col in ((.4,"s","#16666b"),(.9,"o","#bf6942")):
        selected=[r for r in rows if float(r["DC_CTR_assumption"])==ctr]
        for line,style in ((40,":"),(50,"-"),(60,"--")):
            part=sorted([r for r in selected if int(r["input_V"])==line],key=lambda q:float(q["load_A"]))
            x=[float(r["load_A"]) for r in part]
            ax[0].plot(x,[float(r["LED_mA"]) for r in part],marker=sym,ls=style,color=col,
                       label=f"{line} V, CTR {ctr:g}",ms=4)
            ax[1].plot(x,[r["typical_CTR_frequency_kHz_fig12"] for r in part],marker=sym,ls=style,color=col,ms=4)
    ax[0].set_ylabel("LED current (mA)");ax[0].set_title("Native bias at 12 V output",loc="left",fontsize=11)
    ax[1].set_ylabel("CTR frequency (kHz)")
    ax[1].set_title("Vishay typical curve at modeled collector current",loc="left",fontsize=10)
    for v,col in [(5,"#16666b"),(16,"#bf6942")]:
        ax[1].axhline(v,lw=.9,color=col,alpha=.7)
        ax[1].annotate(f"{v} kHz model",(1.52,v),xytext=(2,2),textcoords="offset points",size=8,color=col)
    for a in ax:
        a.set_xticks([1.5,2.5,5]);a.set_xlabel("Output load (A)");a.spines[["top","right"]].set_visible(False)
        a.grid(axis="y",alpha=.20)
    ax[0].legend(loc="best",fontsize=7,ncol=2,frameon=False)
    fig.suptitle("UF2 · Vishay 4N35-X006 in the routed FW feedback loop",x=.085,ha="left",fontsize=14)
    sha=rows[0]["board_sha256"]
    fig.text(.085,.075,"DC equilibrium at 27 °C. Figure 12 uses 5 V collector supply. Only typical frequency behavior is specified.",fontsize=8)
    fig.text(.085,.028,"PCB SHA-256  "+sha,fontsize=7.6,fontfamily="monospace",color="#43545b")
    fig.savefig(HOME/"UF2_bias_and_optical_frequency.png",dpi=185)
    plt.close(fig)


if __name__ == "__main__":
    analyze()
