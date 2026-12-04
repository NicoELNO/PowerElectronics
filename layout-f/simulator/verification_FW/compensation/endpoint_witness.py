"""Rebuild extremal capacitors/resistors explicitly in the ngspice controller deck."""
import argparse
from itertools import product
from pathlib import Path
import re
import numpy as np
from phase_band import HERE, FREQ, read, write, load_fixture, crossovers, FAMILIES, FIXED_FAMILIES


def sampled_power(cache,row):
    osc=int(row["oscillator_Hz"])
    f=np.load(cache/f"{osc}_Hz.npy")
    meta=read(cache/f"{osc}_cases.csv")
    matches=[i for i,p in enumerate(meta) if p["network"]==row["source"] and p["case_index"]==row["case_index"]]
    if len(matches)!=1:raise ValueError("Endpoint must identify one sampled plant")
    idx=matches[0];p=meta[idx]
    if int(p["vin"])!=int(row["input_V"]) or float(p["load"])!=float(row["load_A"]):
        raise ValueError("The sampled power stage belongs to another test condition")
    family=(float(p["ctr"]),float(p["pole_Hz"]),int(p["ac_stack"]),int(p["lead_tolerance_sign"]))
    gain=float(p["gain_factor"]);center=1.25+100/610
    bias=center+gain*(float(p["bias"])-center)
    plant=np.memmap(cache/f"{osc}_plant.c64",mode="r",dtype=np.complex64,shape=(len(meta),len(f)))[idx]
    return p,f,-np.exp(-2j*np.pi*f*400e-9)*plant/gain,family,bias


def reclose(f,power,ctrl):
    loops=power*np.array([np.exp(np.interp(np.log(f),np.log(FREQ),np.log(abs(x)))+
                1j*np.interp(np.log(f),np.log(FREQ),np.unwrap(np.angle(x)))) for x in ctrl])
    crossings=crossovers(f,loops)
    if len(crossings)!=len(loops):raise ValueError("Multiple unity-gain crossings in a boundary specimen")
    return min(crossings),max(crossings)


def main(args):
    root = args.work.resolve()
    exe = str(args.ngspice.resolve())
    source = HERE/"phase_band"/args.output
    bounds = read(source/"branch_tolerance_bounds.csv")
    names = FAMILIES + FIXED_FAMILIES
    records = []
    for row in bounds:
        osc = int(row["oscillator_Hz"])
        p,f,g,family,bias=sampled_power(root/"plant",row)
        which = row["endpoint"]
        rc = [(float(r), float(c)) for r,c in re.findall(r"([\d.]+)ohm/([\d.]+)nF", row[which+"_primary_series_RC"])]
        if args.shelf_resistor_drift or args.large_cap_bounds:
            drift=args.shelf_resistor_drift
            actual=[]
            for (r,c),nominal in zip(rc,(715,475)):
                high=r>nominal
                if args.large_cap_bounds and nominal==715:
                    ctol,esr=args.large_cap_bounds
                    if c!=15000:c=15000*(1+np.sign(c-15000)*ctol)
                    if high:r+=esr-3.2
                actual.append((r+np.sign(r-nominal)*nominal*drift,c))
            rc=actual
        second = args.feedforward
        if row["secondary_tolerance"]!="nominal" and second:
            rm,cm=map(float,re.fullmatch(r"([\d.]+)R_([\d.]+)C",row["secondary_tolerance"]).groups())
            second=[(r*rm,c*cm) for r,c in second]
        native_corner = args.network
        r0, c0, pair, pole_cap = native_corner
        r_fact = (1.01 if family[2] else 1)
        c_fact = (.95 if family[2] else 1)
        combos = [(r0*r_fact,c0*c_fact,"original stack")]
        for rtol, ctol in product((-args.rf7_tol,args.rf7_tol),(-args.cf1_tol,args.cf1_tol)):
            combos.append((r0*(1+rtol),c0*(1+ctol),f"RF7 {rtol:+.3%}, CF1 {ctol:+.3%}"))
        for actual_r, actual_c, tag in combos:
            fixture = load_fixture(root,exe,(actual_r/r_fact,actual_c/c_fact,pair,pole_cap),
                                   True,rc,second,args.extra.read_text() if args.extra else "",j2=args.j2_dc,
                                   collector_corner=args.collector_corner,tl431=args.tl431,led_shift=args.led_shift)
            ctrl = fixture(*family,2,bias)
            low,high=reclose(f,g,ctrl)
            chosen = low if which == "min" else high
            records.append(dict(input_V=row["input_V"],oscillator_Hz=osc,load_A=row["load_A"],
                        source=row["source"],case_index=p["case_index"],original_endpoint=which,
                        primary_series_RC=" + ".join(f"{r:.8g}ohm/{c:.8g}nF" for r,c in rc),
                        initial_primary_series_RC=row[which+"_primary_series_RC"],RF7_kOhm=actual_r,CF1_nF=actual_c,
                        RF4_ratio=args.collector_corner[0] if args.collector_corner else "",
                        RF5_ratio=args.collector_corner[1] if args.collector_corner else "",
                        RF7_CF1_stack=tag,fast_min_deg=low[0],min_crossover_Hz=low[1],min_curve=names[low[2]],
                        fast_max_deg=high[0],max_crossover_Hz=high[1],max_curve=names[high[2]],
                        reference_PM_deg=row[which+"_fast_PM_deg"],
                        difference_from_reference_deg=chosen[0]-float(row[which+"_fast_PM_deg"])))
        print(row["input_V"],which,flush=True)
    tag=args.tag or "direct_endpoint_witness"
    write(source/(tag+".csv"),records)
    print(min(r["fast_min_deg"] for r in records),max(r["fast_max_deg"] for r in records))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--ngspice",type=Path,required=True)
    p.add_argument("--work",type=Path,required=True)
    p.add_argument("--network",nargs=4,type=float,required=True)
    p.add_argument("--output",required=True)
    p.add_argument("--rf7-tol",type=float,default=.01)
    p.add_argument("--cf1-tol",type=float,default=.05)
    p.add_argument("--feedforward",nargs=2,type=float,action="append",default=[])
    p.add_argument("--extra",type=Path)
    p.add_argument("--j2-dc",type=float)
    p.add_argument("--tag")
    p.add_argument("--collector-corner",type=float,nargs=2)
    p.add_argument("--shelf-resistor-drift",type=float,default=0,help="Extend both branch resistor extremes beyond their initial component tolerance")
    p.add_argument("--large-cap-bounds",type=float,nargs=2,help="Direct sensitivity to CF3 fractional tolerance and maximum effective ESR in ohms")
    p.add_argument("--tl431",type=Path)
    p.add_argument("--led-shift",type=float,default=0)
    main(p.parse_args())
