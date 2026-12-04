"""Cold connection with the complete RAW-to-FEED bypass physically shorted."""
from concurrent.futures import ThreadPoolExecutor
from itertools import product
import re
import sys
from run import config,setup,spice,csvout
from routing import apply

def main():
    a=config();p,master=setup(a);sys.path.insert(0,str(master/"layout_e_bypass_selection/precharge"))
    from hotplug import deck
    def job(t):
        v,ind=t
        s=deck(v,.01,"high",False,95,100).replace("Llead lead raw","Llead lead conn")
        # An already conducting/welded bypass at J1 application defeats RPRE.
        # Keep the measured series path as finite resistance and loop inductance.
        parts=f"""Rfront conn front 4m
Lfront front raw 1.486u
Cfront front raw 9.173p
Dfly raw conn dcatch
.model dcatch D(Is=12n N=1.6 Rs=.028 Cjo=190p Vj=.8 M=.5 Tt=35n BV=200 IBV=1m)
Rweld raw feed {p['bypass_mohm']*.001:.14g}
"""
        s=s.replace("RB3 raw 0",parts+"RB3 raw 0").replace("Lfilter pa x 8.16u",f"Lfilter pa x {ind}u")
        s=s.replace(".tran 10n 150u 0 3n",".tran 10n 250u 0 35n")
        s=s.replace("quit\n.endc","meas tran bus_max max v(bus)\nmeas tran raw_max max v(raw)\nmeas tran jack_max max v(conn)\nquit\n.endc")
        s=apply(s,{**p,"manufacturer_guard_model":"hot","guard_exact":True})
        dest=a.work/"cases"/"welded"/f"{v}_{ind:g}uH";dest.mkdir(exist_ok=True,parents=True)
        (dest/"case.cir").write_text(s,encoding="latin-1")
        m=spice(a,dest,["peak","lpeak","bus_max","raw_max","jack_max"])
        return dict(line_V=v,source_rise_ns=10,cable_nH=100,LFIL_small_signal_or_derated_uH=ind,
                    connector_peak_A=m["peak"],filter_peak_A=m["lpeak"],bus_peak_V=m["bus_max"],
                    connector_peak_V=m["jack_max"],RAW_peak_V=m["raw_max"],
                    connector_fault_scope="Constant-inductance sensitivity; actual saturated choke/source/fuse response unverified.")
    with ThreadPoolExecutor(min(2,a.workers)) as pool:
        rows=list(pool.map(job,product(a.lines,(6.8,5.44,3.4))))
    csvout(a.out/"welded_bypass_current.csv",rows)
    print(rows,flush=True)
if __name__=="__main__":main()
