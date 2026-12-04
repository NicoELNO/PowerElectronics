"""Screen 5 A release and return using line-specific switched-current calibration and the native feedback devices."""
from argparse import ArgumentParser, Namespace
import csv
import json
from pathlib import Path
import re
import sys

import numpy as np

from device_model import HERE
from matched_load import element
from settled_pilot import run as build_pilot, simulate
sys.path.insert(0,str(HERE.parents[1]/"simulation_FW"))
from run import csvout, measures
sys.path.insert(0,str(HERE.parent/"disturbances"))
from analyze import settling


def simplify_upper(outbank, cfg, vout, ov_res):
    # For this fast screen use the gate thresholds measured on the manufacturer's
    # TLV1811 macro at this actual divider, including the independent error envelope.
    # A first-order input lag reproduces the tested propagation delay at a constant slew.
    a=outbank.index("Bovcmd ");b=outbank.index("Rovgate ",a)
    if ov_res is None:ov_res=cfg["limit_ohm"]
    outbank,n=re.subn(r"^Rovlimit fbk fwovdrain \S+",f"Rovlimit fbk fwovdrain {ov_res:g}",outbank,flags=re.M)
    assert n==1
    midpoint=(12.1686+12.1171)/2+cfg["combined_rising_error_V"]
    hyst=(12.1686-12.1171)/2
    cmp=f"""Rtranslation out fwlag 1k
Clag fwlag s0 {cfg['propagation_s']/1000:.14g} IC={vout:.12g}
Eneg fwminus s0 s0 fwlag 1
Sovhigh out fwovout fwlag s0 FWHI
Sovlow fwovout s0 fwminus s0 FWLO
.model FWHI SW(Ron=60 Roff=1e10 Vt={midpoint:.12g} Vh={hyst:.12g})
.model FWLO SW(Ron=60 Roff=1e10 Vt={-midpoint:.12g} Vh={hyst:.12g})
"""
    outbank=outbank[:a]+cmp+outbank[b:]
    return re.sub(r"^Bovoutputrail .*","* Gate drive comes directly from physical switched rail in this screen.",outbank,flags=re.M)


def build_reduced(full, cond, cal, uv=None, uv_error=0, floor=None,ov_res=None,after=8,command_floor=None,cp2_scale=1):
    a,b,c=cal  # 1.5, 2.5 and 5 A actual switched current and command pairs.
    gain=(c[1]-b[1])/(c[0]-b[0])
    command=cond["initial_DC"]["command_V"]
    vout=cond["initial_DC"]["J2_DC_V"]
    # Match the switched 60 V calibration of the CCM/DCM transition. Offset DCM
    # onset by its measured line-dependent 1.5 A command. The plant contains
    # neither individual pulses nor a fault latch.
    knee=1.527+a[0]-1.82923
    front=f"""Calibrated averaged inner current; native nonlinear optical feedback
Vs0 s0 0 0
Bdel pump 0 V=max(0,max(4.5*(V(vcommand)-{knee:.12g})-.065*(V(out)-{vout:.12g}),{c[1]:.12g}+{gain:.12g}*(V(vcommand)-{command:.12g})-.196*(V(out)-{vout:.12g})))
Rresponse pump cur 1
Cresponse cur 0 3u IC={c[1]:.12g}
Bsource s0 out I=V(cur)
"""
    outbank=full[full.index("Resr out ce "):full.index("* UC3825A fault memory")]
    outbank=re.sub(r" v\(state\)=0 v\(filt\)=0","",outbank)
    cfg=cond["parts"].get("secondary_OV_override")
    if cfg:
        ov_res=ov_res or cfg["limit_ohm"]
        outbank=simplify_upper(outbank,cfg,vout,ov_res)
    elif uv is not None or ov_res is not None:
        raise ValueError("This comparator experiment requires a populated upper transient assist.")
    if "secondary_UV_override" in cond["parts"]:
        actual_uv=cond["parts"]["secondary_UV_override"]
        err=actual_uv.get("combined_rising_error_V",0)
        if actual_uv.get("reference")=="precision":
            voltage=element(full,"Vacc_feed")
            if "reference_C_F" in actual_uv:
                voltage=(voltage-actual_uv["reference_R_ohm"]*actual_uv.get("input_bias_A",0))/(1+actual_uv["reference_R_ohm"]/actual_uv.get("insulation_ohm",float("inf")))
            err+=(voltage-2.5)*4.76762
        hi=11.9190+err;lo=11.8595+err
        upper=(hi+lo)/2;h=(hi-lo)/2
        uv_stage=f"""Suvhigh out fwuvout fwlag s0 UVHI
Suvlow fwuvout s0 fwminus s0 UVLO
.model UVHI SW(Ron=60 Roff=1e10 Vt={upper:.12g} Vh={h:.12g})
.model UVLO SW(Ron=60 Roff=1e10 Vt={-upper:.12g} Vh={h:.12g})
"""
        left=outbank.index("Buvcmd ");right=outbank.index("Ruvgate ",left)
        outbank=outbank[:left]+uv_stage+outbank[right:]
        outbank=re.sub(r"^Buvoutputrail .*","* UV gate drive is already funded by the switched supply.",outbank,flags=re.M)
        if uv is not None:
            outbank=re.sub(r"^Ruvlimit fwuvdrain fbk \S+",f"Ruvlimit fwuvdrain fbk {uv:.14g}",outbank,flags=re.M)
    elif uv is not None:
        # Candidate lower comparator channel: independent 2.5 V shared shunt,
        # 37.5k/10k divided output on invert, 10k from ref to non-invert plus
        # 9.09M positive feedback. The FET shorts UF2's LED with a series limiter.
        upper=11.924+uv_error;lower=11.862+uv_error
        mid=(upper+lower)/2;h=(upper-lower)/2
        outbank+=f"""Ruvsense out fwu_div 37500
Ruvsense2 fwu_div s0 10k
Ruvplus fwovref fwu_plus 10k
Ruvhyst fwu_cmd fwu_plus 9.09Meg
Suvhigh out fwu_cmd fwminus s0 UVHI
Suvlow fwu_cmd s0 fwlag s0 UVLO
.model UVHI SW(Ron=60 Roff=1e10 Vt={-mid:.12g} Vh={h:.12g})
.model UVLO SW(Ron=60 Roff=1e10 Vt={mid:.12g} Vh={h:.12g})
Ruvg fwu_cmd fwu_gate 1k
Ruvoff fwu_gate s0 100k
Cuvgs fwu_gate fbk 16p
Cuvgd fwu_gate fwu_d 4p
Cuvds fwu_d fbk 6p
Muvsink fwu_d fwu_gate fbk fbk FWOVMOS W=1u L=1u
Ruvlim leda fwu_d {uv:.12g}
"""
    if floor is not None:outbank+=f"Bauxfloor 0 fwcmdcap1 I=max(0,({floor}-V(fwcmdcap1))/2)\n"
    if command_floor is not None:
        outbank+=f"Bcmdfloor 0 vcommand I=max(0,({command_floor}-V(vcommand))/2)\n"
    if cp2_scale!=1:
        outbank,n=re.subn(r"^(Cacc_int accn servo )\S+",lambda m:m[1]+f"{cp2_scale*10e-9:.15g}",outbank,flags=re.M)
        assert n==1
    control=""".temp 27
.option reltol=0.0007 abstol=1n vntol=1u method=gear maxord=2
.tran 1u 14.00125m 1.3m 3u uic
.save v(out) v(vcommand) v(cur) v(servo) i(vledsense) v(fwovgate) v(fwcmdcap1) v(fbk) v(fwovdrain)
.control
run
let final_t=time[length(time)-1]
print final_t
let ov_current=(v(fbk)-v(fwovdrain))/47
meas tran before avg v(out) from=1.97125m to=2.00125m
meas tran peak max v(out) from=2.00125m to=6.00125m
meas tran rmin min v(out) from=6.00125m to=14.00125m
meas tran rmax max v(cur) from=6.00125m to=14.00125m
meas tran off_current_a avg ov_current from=1.85m to=1.95m
meas tran ov_peak_a max ov_current from=2.00125m to=14.00125m
meas tran led_peak_a max i(vledsense) from=2.00125m to=14.00125m
meas tran command_min min v(vcommand) from=2.00125m to=14.00125m
meas tran command_max max v(vcommand) from=2.00125m to=14.00125m
linearize v(out) v(vcommand) v(cur) v(servo) i(vledsense) v(fwovgate) v(fwcmdcap1)
set wr_singlescale
wrdata avg_trace.dat v(out) v(vcommand) v(cur) v(servo) i(vledsense) v(fwovgate) v(fwcmdcap1)
quit
.endc
.end
"""
    if not cfg:
        control=re.sub(r"^(let ov_current=|meas tran (off_current_a|ov_peak_a) )[^\n]*\n","",control,flags=re.M)
        control=control.replace(" v(fwovgate)","").replace(" v(fwovdrain)","")
    else:
        control=control.replace("/47\n",f"/{ov_res:g}\n")
    if not cond["parts"].get("VCOMMAND_series_to_AGND"):
        control=control.replace(" v(fwcmdcap1)","")
    control=control.replace("14.00125m",f"{6.00125+after:.10g}m")
    return front+outbank+control


def main():
    p=ArgumentParser(description=__doc__)
    p.add_argument("--calibration",type=Path,required=True)
    p.add_argument("--seed-dir",type=Path)
    p.add_argument("--params",type=Path)
    p.add_argument("--ngspice",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--lines",type=int,choices=[40,50,60],nargs="+",default=[60,40,50])
    p.add_argument("--corners",nargs="+",choices=["upper_reference","nominal"],default=["upper_reference","nominal"])
    p.add_argument("--uv-res",type=float,help="Candidate resistor in series with the low-voltage LED shunt MOSFET.")
    p.add_argument("--floor",type=float,help="Experimental memory-node unilateral floor.")
    p.add_argument("--ov-res",type=float)
    p.add_argument("--after-ms",type=float,default=8)
    p.add_argument("--command-floor",type=float)
    p.add_argument("--cp2-scale",type=float,default=1)
    args=p.parse_args()
    with (HERE.parent/"optocoupler/operating_points.csv").open() as f:data=list(csv.DictReader(f))
    rows=[]
    for corner in args.corners:
        for line in args.lines:
            dest=(args.out/corner/str(line)).resolve();dest.mkdir(parents=True,exist_ok=True)
            build_pilot(Namespace(calibration=args.calibration,ngspice=args.ngspice,out=dest,line=line,temperature=25,
                                  corner=corner,warm_ms=2,after_ms=8,build_only=True,
                                  seed_dir=args.seed_dir,params=args.params))
            cond=json.loads((dest/"conditions.json").read_text())
            cc=.4 if corner=="upper_reference" else .9
            subset=sorted((r for r in data if int(r["input_V"])==line and float(r["DC_CTR_assumption"])==cc),
                          key=lambda r:float(r["load_A"]))
            cal=[(float(r["VCE_V"]),float(r["choke_average_A"])) for r in subset];assert len(cal)==3
            body=build_reduced((dest/"case.cir").read_text(encoding="latin1"),cond,cal,args.uv_res,
                               -.080 if corner=="upper_reference" else 0,args.floor,args.ov_res,args.after_ms,
                               args.command_floor,args.cp2_scale)
            (dest/"averaged.cir").write_text(body,encoding="latin1")
            try:
                options=("reltol=0.0007 abstol=1n vntol=1u method=gear maxord=2",
                         "reltol=0.0002 abstol=0.1n vntol=0.3u method=gear maxord=2 gmin=1e-10 cshunt=5f",
                         "reltol=0.001 abstol=0.1n vntol=1u method=trap maxord=2 gmin=1e-10 cshunt=10f")
                for idx,option in enumerate(options):
                    (dest/"averaged.cir").write_text(body.replace(options[0],option),encoding="latin1")
                    try:
                        ms=measures(simulate(args.ngspice.resolve(),dest,"averaged"))
                        break
                    except RuntimeError:
                        if idx==len(options)-1:raise
                if ms["final_t"]<(6.00124+args.after_ms)*.001:raise RuntimeError("Interrupted")
                trace=np.loadtxt(dest/"avg_trace.dat");rec=settling(trace[:,0],trace[:,1],.00600125)
                rise=(ms["peak"]-ms["before"])*1000
                row=dict(line_V=line,corner=corner,kind="averaged plant screen",UV_limiter_ohm=args.uv_res,
                         OV_limiter_ohm=args.ov_res or cond["parts"].get("secondary_OV_override",{}).get("limit_ohm"),
                         return_observed_ms=args.after_ms,
                         numerical_options=option,**ms,rise_mV=rise,
                         recovery_ms=rec,within_360mV=rise<=360,within_12p360V=ms["peak"]<=12.36,
                         latch="not represented",calibrated_plant_points=json.dumps(cal))
                csvout(dest/"averaged_result.csv",[row])
                print(line,corner,ms["peak"],ms["rmin"],rec,flush=True)
            except RuntimeError as err:
                row=dict(line_V=line,corner=corner,kind="averaged plant screen",result="Native numerical failure")
                print(line,corner,row["result"],flush=True)
            rows.append(row);csvout(args.out/"averaged_screen.csv",rows)


if __name__=="__main__":main()
