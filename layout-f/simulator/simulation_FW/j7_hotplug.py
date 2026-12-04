"""13 V J7 plug-in source sensitivity from the actual routed rail inventory."""
from concurrent.futures import ThreadPoolExecutor
from itertools import product
from run import config,setup,spice,csvout

def main():
    a=config();p,_=setup(a)
    tasks=list(product(("thevenin",),(.1,10,100,1000,10000),(.05,.25,1.),(50,300,1000),(.6,1.2)))
    tasks+=list(product(("200mA_source",),(.1,100,10000),(.25,),(300,),(1.,)))
    def job(t):
        source,edge,r,l,c=t
        end=max(edge*1.4e-6, .007 if source=="200mA_source" else .0007)
        name=f"{source}_{edge:g}us_{r:g}ohm_{l}nH_{c:g}C"
        directory=a.work/"cases"/"j7_hotplug"/name;directory.mkdir(exist_ok=True,parents=True)
        supply="Vpass driver cmd 0" if source=="thevenin" else "Blimited 0 driver I=max(-.05,min(.200,(v(cmd)-v(driver))/.05))\nCoutput driver 0 10p"
        deck=f"""FW 13V auxiliary input connection | {name}
* Board SHA256 {p['board_sha256']}
* Rail capacitor grouping from the KiCad netlist; capacitance, ESR and source are sensitivities.
Vcmd cmd 0 PWL(0 0 {edge}u 13)
{supply}
Rsource driver lead {r}
Lsource lead j7 {l}n
Rca j7 ca .012
Cagnd ca 0 {12.2*c:.12g}u
Rcg j7 cg .012
Cpwr cg pgs {9.6*c:.12g}u
Rshunt pgs 0 .1
RC11 j7 filt 10
Rcc filt cc .02
Cctrl cc 0 {10.1*c:.12g}u
* The active draw ramps from zero at 6V to the full 154mA allocation at 11V.
* Output reservoir and regulator current limiting are outside the connector-side model.
Bdraw j7 0 I=.154*max(0,min(1,(v(j7)-6)/5))
Rleak j7 0 1G
.options method=gear reltol=.0002
.tran .1u {end:.14g} 0 .12u uic
.save i(Lsource) v(j7) v(pgs)
.control
run
meas tran max_j7_A max i(Lsource)
meas tran min_j7_A min i(Lsource)
meas tran max_j7_V max v(j7)
meas tran min_j7_V min v(j7)
meas tran final_j7_V find v(j7) at={end:.14g}
meas tran peak_shunt_V max v(pgs)
let over200=(i(Lsource)>.200)
meas tran over200_duration_s integ over200
quit
.endc
.end
"""
        (directory/"case.cir").write_text(deck,encoding="ascii")
        val=spice(a,directory,["max_j7_a","min_j7_a","max_j7_v","final_j7_v","peak_shunt_v","over200_duration_s"])
        return dict(case=name,source=source,slew_us=edge,source_R_ohm=r,cable_loop_nH=l,cap_scale=c,
                    active_draw_allocation_mA=154,connector_peak_A=val["max_j7_a"],connector_min_A=val["min_j7_a"],
                    J7_peak_V=val["max_j7_v"],J7_final_V=val["final_j7_v"],shunt_peak_V=val["peak_shunt_v"],
                    duration_above_200mA_us=val["over200_duration_s"]*1e6)
    with ThreadPoolExecutor(min(2,a.workers)) as pool:
        rows=list(pool.map(job,tasks))
    csvout(a.out/"j7_auxiliary_hotplug.csv",rows)
    print("Completed",len(rows),"J7 hot-connection fixtures.",flush=True)
if __name__=="__main__":main()
