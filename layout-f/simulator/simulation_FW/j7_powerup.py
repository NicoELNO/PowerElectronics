"""J7 connected ramp and precharged external reservoir boundary conditions."""
from concurrent.futures import ThreadPoolExecutor
from itertools import product
from run import config,setup,spice,csvout

def main():
    a=config();p,_=setup(a)
    tasks=list(product(("tracking","delayed","limited_delayed"),(20,30,50),(.05,.25,1.),(13.65,)))
    tasks+=list(product(("charged_external_100uF",),(.0001,),(.05,.25,1.),(13.65,)))
    tasks+=list(product(("limited_delayed",),(20,),(.25,),(12.35,13.)))
    def job(t):
        mode,rise_ms,r,rail=t
        tag=f"{mode}_{rise_ms:g}ms_{r:g}ohm_{rail:g}V"
        d=a.work/"cases"/"j7_powerup"/tag;d.mkdir(exist_ok=True,parents=True)
        edge=rise_ms*.001;charged=mode.startswith("charged_")
        # 10pF is source-port numerical capacitance, not an available supply reservoir.
        if charged:
            stimulus=f"Vcmd cmd 0 {rail}\nBamp 0 port I=max(0,min(.200,(v(cmd)-v(port))/.05))\nCext port 0 100u IC={rail}"
        else:
            stimulus=f"Vcmd cmd 0 PWL(0 0 {edge:.14g} {rail})\n"
            stimulus+="Bamp 0 port I=max(-.05,min(.200,(v(cmd)-v(port))/.05))\nCext port 0 10p" if mode=="limited_delayed" else "Vpass port cmd 0"
        enable="max(0,min(1,(v(j7)-3.5)/.05))" if mode!="tracking" else "1"
        end=.005 if charged else edge+.010
        deck=f"""FW J7 connected start | {tag}
* Board SHA256 {p['board_sha256']}
{stimulus}
Rsource port cable {r}
Lsource cable j7 300n
Rca j7 ca .012
Cagnd ca 0 {12.2*1.2:.12g}u
Rcg j7 cg .012
Cpwr cg pgs {9.6*1.2:.12g}u
Rshunt pgs 0 .1
RC11 j7 filt 10
Rcc filt cc .02
Cctrl cc 0 {10.1*1.2:.12g}u
* Full 154 mA electronic budget applied before BUS_READY, once J7 exceeds 0.1 V.
Bdraw j7 0 I=.154*max(0,min(1,v(j7)/.1))
* Two bounded regulator scenarios: tracking from zero versus delayed enable at 3.5 V.
* 100/150 mA are sensitivity caps for charging, not manufacturer current-limit guarantees.
Ben en 0 V={enable}
Breg_main j7 out5 I=v(en)*max(0,min(.100,(min(5,max(0,v(j7)-.45))-v(out5))/.4))
Breg_bp j7 bp5 I=v(en)*max(0,min(.150,(min(5,max(0,v(j7)-.45))-v(bp5))/.4))
Cout5 out5 0 {2.9*1.2:.12g}u
Cbp5 bp5 0 {10*1.2:.12g}u
R5 out5 0 10meg
Rbp bp5 0 10meg
Rleak j7 0 1G
.options method=gear reltol=.0001
.tran 1u {end:.14g} 0 {'.15u' if charged else '1u'} uic
.save i(Lsource) v(j7) v(out5) v(bp5)
.control
run
meas tran max_j7_A max i(Lsource)
meas tran max_j7_V max v(j7)
meas tran final_j7_V find v(j7) at={end:.14g}
meas tran final_bp5_V find v(bp5) at={end:.14g}
let over200=(i(Lsource)>.20001)
meas tran duration_s integ over200
meas tran settled_j7_A avg i(Lsource) from={end-.0005:.14g} to={end:.14g}
quit
.endc
.end
"""
        (d/"case.cir").write_text(deck,encoding="ascii")
        q=spice(a,d,["max_j7_a","final_j7_v","final_bp5_v","duration_s","settled_j7_a"])
        return dict(case=tag,source_scenario=mode,source_V=rail,supply_rise_ms=rise_ms,source_R_ohm=r,
                    cable_nH=300,cap_tolerance_factor=1.2,full_active_mA=154,connector_peak_mA=1000*q["max_j7_a"],
                    final_J7_V=q["final_j7_v"],BP5_final_V=q["final_bp5_v"],settled_J7_mA=1000*q["settled_j7_a"],
                    above_200mA_us=1e6*q["duration_s"])
    with ThreadPoolExecutor(min(2,a.workers)) as pool:
        rows=list(pool.map(job,tasks))
    csvout(a.out/"j7_connected_powerup.csv",rows)
    print("Completed",len(rows),"connected-ramp and external-reservoir tests.")
if __name__=="__main__":main()
