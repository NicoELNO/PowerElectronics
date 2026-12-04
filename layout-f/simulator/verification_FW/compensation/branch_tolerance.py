"""Screen the two added filter branches, preserving optocoupler DC bias at each point."""
import argparse
from functools import lru_cache
from itertools import product
import math
from pathlib import Path
import numpy as np
from phase_band import HERE, FREQ, FAMILIES, FIXED_FAMILIES, load_fixture, read, write


def primary_factors(f, stack, network, primary, tolerances, large_esr,branch_r_tolerance=.01,collector_corner=None):
    s=2j*np.pi*f
    rpair=network[2]*(1.01 if stack else 1)
    cf2=network[3]*1e-12*(1.05 if stack else 1)
    y0=2/rpair+s*cf2
    if collector_corner:
        y0=sum(1/(network[2]*ratio) for ratio in collector_corner)+s*cf2
    def y(r,c):
        return s*c*1e-9/(1+s*c*1e-9*r)
    ynom=y0+sum(y(r,c) for r,c in primary)
    variations=[]
    for (r,c),tol in zip(primary,tolerances):
        low=r*(1-branch_r_tolerance);high=r*(1+branch_r_tolerance)+(large_esr if c>1000 else 0)
        variations.append([(low,c*(1-tol)),(low,c*(1+tol)),(high,c*(1-tol)),(high,c*(1+tol))])
    groups=[tuple(primary),*product(*variations)]
    factors=np.asarray([ynom/(y0+sum(y(r,c) for r,c in vals)) for vals in groups])
    # The measured return circuit has a Norton optotransistor output. Its only
    # DC-dependent conductance is IC*sech(VCE/.15)^2/.15, below 1 nS at board bias.
    # Use v(command)/v(out), which removes the fixture's separate output bias servo.
    return groups,20*np.log10(abs(factors)),np.angle(factors,deg=True)


def extrema(f,z,db,phase):
    """Keep every frequency interval which could bracket unity for any hardware corner."""
    m=20*np.log10(abs(z))
    low=m+db.min(axis=0)
    high=m+db.max(axis=0)
    eligible=(np.minimum(low[:,:-1],low[:,1:])<=0)&(np.maximum(high[:,:-1],high[:,1:])>=0)
    if not np.all(np.any(eligible,axis=1)):raise ValueError("No crossing in retained interval.")
    j=np.where(eligible)[1]
    sl=slice(int(min(j)),int(max(j))+2)
    ph=np.unwrap(np.angle(z[:,:sl.stop]),axis=1)*180/np.pi
    ph-=360*np.round((ph[:,:1]+90)/360)
    g=m[:,None,sl]+db[None,:,sl]
    p=ph[:,None,sl]+phase[None,:,sl]
    i,h,k=np.where(np.diff(np.signbit(g),axis=2))
    if len(i)!=np.prod(g.shape[:2]):raise ValueError("Additional unity crossing or missing branch crossing.")
    t=-g[i,h,k]/(g[i,h,k+1]-g[i,h,k])
    margins=180+p[i,h,k]+t*(p[i,h,k+1]-p[i,h,k])
    freq=f[sl][k]*np.exp(t*np.log(f[sl][k+1]/f[sl][k]))
    def entry(pos): return (margins[pos],freq[pos],i[pos],h[pos])
    return entry(np.argmin(margins)),entry(np.argmax(margins))


def main(args):
    work=args.work.resolve();cache=work/"plant"
    network=tuple(args.network);primary=[tuple(p) for p in args.shelf]
    tol=[args.large_cap_tolerance if c>1000 else args.small_cap_tolerance for _,c in primary]
    secondary=[tuple(p) for p in args.feedforward]
    names=FAMILIES+FIXED_FAMILIES
    bounds=[]; records=[]
    # Rebuild the physically independent RF1 branch in native ngspice. In the
    # primary-only circuit its equivalent port impedance is unchanged.
    sec_groups=[(secondary,"nominal")]
    if secondary:
        assert len(secondary)==1
        r,c=secondary[0]
        sec_groups += [([(r*rm,c*cm)],f"{rm:.2f}R_{cm:.2f}C") for rm,cm in product((.99,1.01),
                       (1-args.small_cap_tolerance,1+args.small_cap_tolerance))]
    for sec,sec_label in sec_groups:
        extra=args.extra.read_text() if args.extra else ""
        native=load_fixture(work,str(args.ngspice.resolve()),network,True,primary,sec,extra,args.lead_corner,args.j2_dc,
                            collector_corner=args.collector_corner,tl431=args.tl431,led_shift=args.led_shift)
        for osc in (196000,200000,204000):
            f=np.load(cache/f"{osc}_Hz.npy");meta=read(cache/f"{osc}_cases.csv")
            power=np.memmap(cache/f"{osc}_plant.c64",mode="r",dtype=np.complex64,shape=(len(meta),len(f)))
            delay=np.exp(-2j*np.pi*f*400e-9)
            cf={k:primary_factors(f,k,network,primary,tol,args.large_esr,args.branch_r_tolerance,args.collector_corner) for k in (0,1)}
            @lru_cache(maxsize=60)
            def optical(ctr,pole,stack,sign,bias):
                old=native(ctr,pole,stack,sign,2,bias)
                return np.array([np.exp(np.interp(np.log(f),np.log(FREQ),np.log(abs(y)))+1j*np.interp(
                    np.log(f),np.log(FREQ),np.unwrap(np.angle(y)))) for y in old])
            for i,r in enumerate(meta):
                idx=int(r["case_index"]);v=int(r["vin"])
                if not args.all and r["network"]!="final_6.8uH_30uF" and not(idx in {7,13,20,49,73,165,199,203,223,227,231} and "src6.8uH" in r["network"]):continue
                gain=float(r["gain_factor"]);center=1.25+100/610
                bias=center+gain*(float(r["bias"])-center);low=math.floor(bias/.05)*.05
                u=(bias-low)/.05;stack=int(r["ac_stack"])
                spec=(float(r["ctr"]),float(r["pole_Hz"]),stack,int(r["lead_tolerance_sign"]))
                z=-delay*power[i]/gain*((1-u)*optical(*spec,round(low,3))+u*optical(*spec,round(low+.05,3)))
                groups,db,ph=cf[stack]
                arr=extrema(f,z,db,ph)
                row=dict(input_V=v,load_A=r["load"],oscillator_Hz=osc,case_index=idx,source=r["network"],
                         dc_CTR_anchor=spec[0],pole_Hz=spec[1],secondary_tolerance=sec_label)
                for label,(pm,fc,k,h) in zip(("min","max"),arr):
                    row.update({label+"_fast_PM_deg":pm,label+"_crossover_Hz":fc,label+"_optical":names[k],
                             label+"_primary_series_RC":" + ".join(f"{r:.7g}ohm/{c:.7g}nF" for r,c in groups[h])})
                records.append(row)
            optical.cache_clear()
            print(sec_label,osc,len(records),flush=True)
    out=HERE/"phase_band"/args.output
    for v in (40,50,60):
        subset=[r for r in records if r["input_V"]==v]
        for t in ("min","max"):
            r=(min if t=="min" else max)(subset,key=lambda row:row[t+"_fast_PM_deg"])
            bounds.append(dict(endpoint=t,minimum_limit_deg=45,maximum_limit_deg=75,corner_records=len(subset),**r))
    write(out/"branch_tolerance_cases.csv",records)
    write(out/"branch_tolerance_bounds.csv",bounds)
    print([(b['input_V'],b['endpoint'],b[b['endpoint']+'_fast_PM_deg']) for b in bounds],flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--ngspice",type=Path,required=True);p.add_argument("--work",type=Path,required=True)
    p.add_argument("--network",type=float,nargs=4,required=True)
    p.add_argument("--shelf",nargs=2,type=float,action="append",default=[])
    p.add_argument("--feedforward",nargs=2,type=float,action="append",default=[])
    p.add_argument("--large-cap-tolerance",type=float,default=.20);p.add_argument("--small-cap-tolerance",type=float,default=.05)
    p.add_argument("--large-esr",type=float,default=3.2);p.add_argument("--all",action="store_true")
    p.add_argument("--collector-corner",nargs=2,type=float)
    p.add_argument("--branch-r-tolerance",type=float,default=.01)
    p.add_argument("--output",required=True)
    p.add_argument("--lead-corner",nargs=2,type=float)
    p.add_argument("--extra",type=Path)
    p.add_argument("--j2-dc",type=float)
    p.add_argument("--tl431",type=Path)
    p.add_argument("--led-shift",type=float,default=0)
    main(p.parse_args())
