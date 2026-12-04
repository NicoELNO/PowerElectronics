"""Native switched receiver at the actual routed passive search's limiting corner."""
from copy import deepcopy
from pathlib import Path
import json,re,sys
import numpy as np
from run import config,setup,read,build,spice,csvout
from routing import value
def build_corner(p,base,corner,d):
    v=corner["V"];lt,rb,lb,cc,rc,lc,cp,clk,shared,*other=corner["values"]
    caps,r,esl=other[:3],other[3:6],other[6:9]
    gl,gc,bc,cj,direct=other[9:]
    q=deepcopy(p)
    q["guard_exact"]=True
    # Distribute search ESL to the routed branches. Intrinsic and board branch
    # ESL are in series; retain the exact mutual differences between branches.
    diff=shared-q["common_return_nh"];q["common_return_nh"]=shared
    q["film_pcb_matrix_nh"]=[[a+diff for a in row] for row in q["film_pcb_matrix_nh"]]
    q["film_component_esl_nh"]=[a-b for a,b in zip(esl,q["film_loop_nh"])]
    q["capacitance_pf"]["J1_PLUS--VIN"]+=direct
    src=base/f"layout_e_bypass_selection/system/final_rx_nominal_{v}V_5nH/case.cir"
    lines=read(src).splitlines()
    def assign(key,val):
        for i,line in enumerate(lines):
            a=line.split()
            if a and a[0].lower()==key.lower():
                a[3]=f"{val:.14g}";lines[i]=" ".join(a);return
        raise KeyError(key)
    T=5e-6/clk
    for i,line in enumerate(lines):
        if line.startswith("Vclock "):lines[i]=f"Vclock clock 0 PULSE(0 5 0 .5n .5n 19n {T:.17g})"
        elif line.startswith("Vslot "):lines[i]=f"Vslot slot 0 PULSE(0 {T-.2e-9:.17g} 0 {T-.2e-9:.17g} .2n 0 {T:.17g})"
        elif line.startswith("Vpol "):lines[i]=f"Vpol pol 0 PULSE(0 1 0 .5n .5n {T-.5e-9:.17g} {2*T:.17g})"
        elif "4.85u" in line:lines[i]=line.replace("4.85u",str(T-150e-9))
        elif line.startswith(".tran "):lines[i]=f".tran 1.25n {160*T:.14g} {115*T:.14g} 1.25n uic"
        elif line.startswith(".model dcatch "):lines[i]=re.sub(r"(?i)cjo=\S+","Cjo="+str(cj)+"p",line)
    assign("Lguard",gl*1e-6);assign("Cguard",gc*1e-12);assign("Lchoke",6.8e-6*lt);assign("Cchoke",cp/(6.8e-6*(2*np.pi*14e6)**2))
    assign("Rcin",rb*.084);assign("Cinput",bc*100e-6);assign("Lbulkesl",lb*10e-9)
    for k in (5,6):
        assign("Rc"+str(k),rc*.01);assign("Lc"+str(k),lc*1e-9);assign("Cc"+str(k),{40:.54e-6,50:.43e-6,60:.35e-6}[v]*cc)
    for i in range(3):
        assign("Rballast"+str(i),.015);assign("Rloss"+str(i),r[i]-.015);assign("Cfilm"+str(i),caps[i]*10e-6)
    build(src,"\n".join(lines)+"\n",q,d)
    return clk

def replay(a,p,base,corner,suite="worst_receiver"):
    v=corner["V"]
    d=a.work/"cases"/suite/str(v)
    clk=build_corner(p,base,corner,d)
    original=read(d/"case.cir")
    for option in ("exact clock","separated ideal source edges","finer maximum step","Gear iteration tolerance"):
        circ=original
        if option!="exact clock":
            # 0.18/0.37 ns skew separates independently rounded PULSE edges.
            # Both settle during the existing 20 ns reset / 100 ns blanking.
            circ=circ.replace("Vpol pol 0 PULSE(0 1 0 ","Vpol pol 0 PULSE(0 1 0.37n ")
            circ=circ.replace("Vslot slot 0 PULSE(0 ","Vslot slot 0 PULSE(0 ")
            circ=re.sub(r"(Vslot slot 0 PULSE\(0 \S+) 0 ",r"\1 0.18n ",circ)
        if option in ("finer maximum step","Gear iteration tolerance"):circ=circ.replace("1.25n uic","0.8n uic")
        if option=="Gear iteration tolerance":circ=circ.replace(".options ",".options cshunt=30f itl4=900 ",1).replace("reltol=.001","reltol=.002")
        (d/"case.cir").write_text(circ,encoding="latin-1")
        try:spice(a,d,[]);break
        except RuntimeError as err:
            if option=="Gear iteration tolerance":raise err
    sys.path.insert(0,str(base/"layout_e_input_filter_study/emi"));from measure import measure
    from screen import F,limit,level
    f=F*clk;rr=measure(d,clk);lev=level(rr["vr"][4]);margin=limit(f)-lev;good=np.flatnonzero((f>=150000)&(f<=30e6));idx=good[np.argmin(margin[good])]
    prefix="limiting_corner" if suite=="worst_receiver" else suite
    csvout(a.out/f"spectra/{prefix}_{v}.csv",[dict(frequency_Hz=x,one_port_dBuV=y,margin_dB=z) for x,y,z in zip(f,lev,margin)]);(d/"receiver.raw").unlink()
    return dict(line_V=v,passive_limiter_Hz=corner["frequency_Hz"],passive_margin_dB=corner["margin_dB"],coupled_limiter_Hz=f[idx],coupled_margin_dB=margin[idx],coupled_tone_dBuV=lev[1],same_bin_margin_dB=margin[np.argmin(abs(f-corner["frequency_Hz"]))],integration_option=option or "archived")
if __name__=="__main__":
    a=config();p,base=setup(a);cases=json.loads((a.out/"final_passive_emi_catch.json").read_text())
    out=[]
    for c in reversed(cases):
        out.append(replay(a,p,base,c));csvout(a.out/"worst_receiver.csv",out);print(out[-1],flush=True)
