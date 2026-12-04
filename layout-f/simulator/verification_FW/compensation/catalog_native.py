"""Rebuild the six catalogue extrema in native nonlinear feedback at exact converter bias."""
import argparse
from itertools import product
import json
from pathlib import Path
import re
from endpoint_witness import sampled_power,reclose
from phase_band import HERE,FAMILIES,FIXED_FAMILIES,load_fixture,read,write


def main(args):
    dest=HERE/"phase_band"/args.population/"catalog_full"
    bound=read(dest/"catalog_phase_bounds.csv")
    art=json.loads(args.routed.read_bytes())["board_sha256"]
    if len(bound)!=6 or any(r["board_sha256"]!=art for r in bound):raise ValueError("Invalid catalogue envelope")
    names=FAMILIES+FIXED_FAMILIES; records=[]
    for r in bound:
        _,f,g,kind,bias=sampled_power(args.work.resolve()/"plant",r)
        endpoint=r["endpoint"]
        rc=[(float(a),float(b)) for a,b in re.findall(r"([\d.]+)ohm/([\d.]+)nF",r[endpoint+"_primary_series_RC"])]
        if len(rc)!=2:raise ValueError("The catalogue corner must identify the two physical branches")
        inc=(dest/("CF3_leak_"+format(float(r["CF3_leak_uA"]),"g")+"u.inc")).read_text()
        high=(dest.parent/"upper_reference.inc").read_text()
        if not inc.startswith(high):raise ValueError("The off-state stress overlay differs from its reference")
        room=(dest.parent/"nominal.inc").read_text()+inc[len(high):]
        div=[float(r[name]) for name in ("RF4_ratio","RF5_ratio")]
        lead=[float(r[name]) for name in ("RF7_ratio","CF1_ratio")]
        refs=(("upper",12.02,.25,args.tl431,inc),("room",12.,0.,args.room_tl431,room))
        for cr,(ref,j2,vf,lib,assist) in product((.98697,1.01303),refs):
            # The imported fixture already multiplies CF2 by 1.05 in its stacked specimen.
            raw_cf2=470*cr/(1.05 if kind[2] else 1)
            direct=load_fixture(args.work.resolve(),str(args.ngspice.resolve()),(28.7,11,1000,raw_cf2),True,
                    rc,(),assist,lead,j2,div,tl431=lib,led_shift=vf)
            z=direct(*kind,2,bias)
            low,high=reclose(f,g,z)
            pm,fc,curve=low if endpoint=="min" else high
            records.append(dict(board_sha256=art,endpoint=endpoint,input_V=r["input_V"],load_A=r["load_A"],
                        oscillator_Hz=r["oscillator_Hz"],source=r["source"],case_index=r["case_index"],
                        reference=ref,J2_V=j2,LED_VF_shift_V=vf,
                        CF2_pF=470*cr,CF3_leak_uA=r["CF3_leak_uA"],RF4_ratio=div[0],RF5_ratio=div[1],
                        RF7_ratio=lead[0],CF1_ratio=lead[1],primary_RC=r[endpoint+"_primary_series_RC"],
                        command_bias_V=bias,dc_CTR_anchor=kind[0],pole_Hz=kind[1],optical_curve=names[curve],
                        grid_PM_deg=r["PM_deg"],native_PM_deg=pm,native_crossover_Hz=fc,
                        native_minus_grid_deg=pm-float(r["PM_deg"]),margin_deg=pm-45 if endpoint=="min" else 75-pm))
    write(dest/"native_catalog_bounds.csv",records)
    stats=dict(board_sha256=art,native_reclosed_returns=len(records)*len(names),
        min_deg=min(x["native_PM_deg"] for x in records),max_deg=max(x["native_PM_deg"] for x in records),
        rows_beyond_band=int(sum(x["margin_deg"]<0 for x in records)))
    (dest/"native_catalog_bounds.json").write_text(json.dumps(stats,indent=2));print(stats)


if __name__=="__main__":
    q=argparse.ArgumentParser(description=__doc__)
    q.add_argument("--population",required=True);q.add_argument("--work",required=True,type=Path)
    q.add_argument("--routed",required=True,type=Path);q.add_argument("--ngspice",required=True,type=Path)
    q.add_argument("--tl431",type=Path,default=HERE.parent/"optical_nonlinearity/pilot_28k7_assist_upper60/reference.lib")
    q.add_argument("--room-tl431",type=Path,default=HERE.parent/"optical_nonlinearity/RP1_28k7_11n_delayed_UV/reference.lib")
    main(q.parse_args())
