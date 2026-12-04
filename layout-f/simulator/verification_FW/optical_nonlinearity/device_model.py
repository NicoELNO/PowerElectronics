"""Fixed-sample Vishay 4N35 transfer curves, usable in the native FW switched fixtures."""
from dataclasses import dataclass
from pathlib import Path
import csv
import re
import sys

import numpy as np

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[1]/"simulation_FW"))
from routing import value
sys.path.insert(0,str(HERE.parent/"optocoupler"))
from compare_to_datasheet import points, SHEET

TEMPERATURE={61:100,62:75,63:50,64:25,65:0,66:-40,67:-55}


def load_curves():
    import pymupdf
    with pymupdf.open(SHEET) as doc:
        paths=doc[4].get_drawings()
    graph=paths[42]["rect"]; assert 106<graph.x0<107
    curves={}
    for path,temp in TEMPERATURE.items():
        px,py=points(paths[path]).T
        current=10**((px-graph.x0)/graph.width*3-1)*1e-3
        ctr=(graph.y1-py)/graph.height*1.2
        keep=np.r_[True,np.diff(current)>1e-12]
        curves[temp]=(current[keep],ctr[keep])
    return curves


def normalized(curve,I):
    a,y=curve
    return np.interp(np.log(np.maximum(I,1e-12)),np.log(a),y)


def anchors():
    with (HERE.parent/"optocoupler/operating_points.csv").open() as fp:
        data=list(csv.DictReader(fp))
    with (HERE/"high_ctr_anchor.csv").open() as fp:
        data+=list(csv.DictReader(fp))
    return {float(r["DC_CTR_assumption"]):float(r["LED_mA"])*1e-3 for r in data
            if float(r["input_V"])==50 and float(r["load_A"])==5}


@dataclass
class Sample:
    ctr: float
    anchor_A: float
    temperature_C: int
    I: np.ndarray
    Ic: np.ndarray

    def dc(self,drive):
        return np.interp(np.maximum(drive,0),self.I,self.Ic)

    def slope(self,drive):
        i=np.clip(np.searchsorted(self.I,drive,side="right")-1,0,len(self.I)-2)
        return (self.Ic[i+1]-self.Ic[i])/(self.I[i+1]-self.I[i])

    def spice_lines(self, ref, output, sense):
        # ngspice PWL interpolation is the same as the DC and derivative audit.
        vals=[f"{x:.14g},{y:.14g}" for x,y in zip(self.I,self.Ic)]
        chunks=[",".join(vals[i:i+5]) for i in range(0,len(vals),5)]
        return (f"{ref} {output} 0 V=pwl(max(0,I({sense})),"+",\n+ ".join(chunks)+")")


def sample(curves, ctr, anchor, temperature):
    # Calibrate once at 25 C. The same scale applies to every other temperature,
    # line, load and resistor option for this individual sample.
    scale=ctr/normalized(curves[25],anchor)
    curve=curves[temperature];x,y=curve
    # Around measured LED bias use log-IF points at 1.0% spacing. Endpoints
    # and the actual production anchor are included exactly.
    xfit=np.unique(np.r_[0,np.geomspace(x[0],x[-1],700),anchor,.010,.12])
    collector=xfit*scale*normalized(curve,xfit)
    return Sample(ctr,anchor,temperature,xfit,collector)


def transient_population(parts, *, upper=False):
    if not upper or "secondary_OV_override" not in parts:return parts
    protective_high=dict(parts["secondary_OV_override"],combined_rising_error_V=.080,propagation_s=3e-6,MOS_on_ohm=12)
    parts=dict(parts,secondary_OV_override=protective_high)
    if "secondary_UV_override" in parts:
        parts["secondary_UV_override"]=dict(parts["secondary_UV_override"],combined_rising_error_V=-.080,
                                            propagation_s=3e-6,MOS_on_ohm=17)
        if "insulation_ohm" in parts["secondary_UV_override"]:
            parts["secondary_UV_override"].update(insulation_ohm=22.7e6,input_bias_A=1.2e-9)
    return parts


def upper_clamp(cfg):
    """Secondary OV comparator and cathode override, with explicit routed divider and real MOS gate loading."""
    limit=cfg["limit_ohm"];shift=cfg.get("combined_rising_error_V",0.0)
    delay=cfg.get("propagation_s",.42e-6);rds=cfg.get("MOS_on_ohm",6.0)
    return f"""* TLV1811DBVR, LT1634AIS8-2.5 and BSS123LT1G. SGND only.
* Offset source represents the aggregate equivalent J2 threshold error used in this specimen.
Rovrefbias out fwovref 47k
Bovrefmin fwovref s0 I=8u*max(0,min(1,V(fwovref,s0)/2.5))
Bovshunt fwovref s0 I=max(0,(V(fwovref,s0)-2.5)/.5)
Covref fwovref s0 60p IC=0
Rovtopa out fwovdiv 38.3k
Rovtopb fwovdiv fwovplus 332
Rovbottom fwovplus s0 10k
Rovhyst fwovout fwovplus 9.09Meg
Bovcmd fwovdrv s0 V=max(0,V(out,s0))*min(1,max(0,(V(out,s0)-2.4)/.3))*(.5+.5*tanh((V(fwovplus,fwovref)-({shift:.12g}/4.86745))/.0005))
Rovsend fwovdrv fwovtx 1k
Tovdelay fwovtx s0 fwovrx s0 Z0=1k TD={delay:.14g}
Rovterm fwovrx s0 1k
Bovbuf fwovbuf s0 V=2*V(fwovrx,s0)
Rovdrv fwovbuf fwovout 60
Rovgate fwovout fwovgate 1k
Rovoff fwovgate s0 100k
Covgs fwovgate s0 16p
Covgd fwovgate fwovdrain 4p IC=0
Covds fwovdrain s0 6p IC=0
* Level-1 channel adjusted to the 10 V Rds(on) envelope, including the 25 C max 6 ohm.
Movsink fwovdrain fwovgate s0 s0 FWOVMOS W=1u L=1u
.model FWOVMOS NMOS(Level=1 Vto=2.8 Kp={1/(rds*(10-2.8)):.14g} Lambda=0 Is=1p)
Rovlimit fbk fwovdrain {limit:.12g}
Bovquiescent out s0 I=8.5u*min(1,max(0,V(out,s0)/2.7))
Bovoutputrail out s0 I=max(0,V(fwovbuf,fwovout)/60)"""


def lower_clamp(cfg):
    """Second comparator channel. Active-low gate shunts the optical LED through a P-channel MOSFET."""
    limit=cfg["limit_ohm"];shift=cfg.get("combined_rising_error_V",0.0)
    delay=cfg.get("propagation_s",.465e-6);rds=cfg.get("MOS_on_ohm",10.)
    reference={"independent":"fwovref","precision":"accref"}[cfg.get("reference","independent")]
    reference_branch=""
    if "reference_C_F" in cfg:
        reference_branch=f"Ruvref {reference} fwuvref {cfg['reference_R_ohm']:.14g}\nCuvref fwuvref s0 {cfg['reference_C_F']:.14g} IC=0"
        if "insulation_ohm" in cfg:
            reference_branch+=f"\nRuvins fwuvref s0 {cfg['insulation_ohm']:.14g}\nIuvbias fwuvref s0 {cfg.get('input_bias_A',0):.14g}"
        reference="fwuvref"
    return f"""* TLV1812 channel B, reference on {reference}, P-channel BSS84.
{reference_branch}
Ruvtopa out fwuvdiv 37.4k
Ruvtopb fwuvdiv fwuvplus 226
Ruvbottom fwuvplus s0 10k
Ruvhyst fwuvout fwuvplus 7.50Meg
Buvcmd fwuvdrv s0 V=max(0,V(out,s0))*min(1,max(0,(V(out,s0)-2.4)/.3))*(.5+.5*tanh((V(fwuvplus,{reference})-({shift:.12g}/4.76762))/.0005))
Ruvsend fwuvdrv fwuvtx 1k
Tuvdelay fwuvtx s0 fwuvrx s0 Z0=1k TD={delay:.14g}
Ruvterm fwuvrx s0 1k
Buvbuf fwuvbuf s0 V=2*V(fwuvrx,s0)
Ruvdrv fwuvbuf fwuvout 60
Ruvgate fwuvout fwuvgate 1k
Ruvoff fwuvgate leda 100k
Cuvgs fwuvgate leda 68p IC=0
Cuvgd fwuvgate fwuvdrain 5p IC=0
Cuvds fwuvdrain leda 5p IC=0
Muvsink fwuvdrain fwuvgate leda leda FWUVMOS W=1u L=1u
.model FWUVMOS PMOS(Level=1 Vto=-2 Kp={1/(rds*(5-2)):.14g} Lambda=0 Is=1p)
Ruvlimit fwuvdrain fbk {limit:.12g}
Buvquiescent out s0 I=8.5u*min(1,max(0,V(out,s0)/2.7))
Buvoutputrail out s0 I=max(0,V(fwuvbuf,fwuvout)/60)"""


def install(deck, device, pole_hz=None, resistors=None):
    # Retain low-VCE saturation, collector loading, pole and LED shunt.
    replacement=device.spice_lines("Bopto0","opto0","Vledsense")
    deck,count=re.subn(r"^Bopto0 opto0 0 V=.*$",lambda _:replacement,deck,flags=re.M|re.I)
    if count!=1: raise ValueError(f"Expected one native optical current-law source, found {count}")
    if pole_hz is not None:
        deck,n=re.subn(r"^(Copto opto 0 )\S+",lambda m:m[1]+f"{1/(2*np.pi*1000*pole_hz):.14g}",deck,flags=re.M|re.I)
        if n!=1:raise ValueError("Missing optocoupler pole")
    if resistors:
        electrical=(("Rf4","ref5","vcommand",1000.,resistors["RF4_ohm"]),
                    ("Rcommand","vcommand","0",1000.,resistors["RF5_ohm"]),
                    ("Rcomp","fbcomp","fbk",82000.,resistors["RF7_ohm"]),
                    ("Cf1","fbref","fbcomp",8.2e-9,resistors["CF1_F"]),
                    ("Cf2","vcommand","0",470e-12,resistors["CF2_F"]))
        for ref,a,b,orig,changed in electrical:
            deck,n=re.subn(r"^("+ref+" "+a+" "+b+r" )([\w.+-]+)",
                lambda m:m[1]+f"{value(m[2])*changed/orig:.14g}",deck,flags=re.M|re.I)
            if n!=1:raise ValueError(f"Missing native model of {ref}")
        if "CP2_F" in resistors and re.search(r"^Cacc_int ",deck,re.M):
            deck,n=re.subn(r"^(Cacc_int accn servo )(\S+)",lambda m:m[1]+f"{value(m[2])*resistors['CP2_F']/10e-9:.15g}",
                            deck,flags=re.M|re.I)
            if n!=1:raise ValueError("Missing or duplicated precision integrator")
        source_ic=re.search(r"^Cf2 vcommand 0 \S+\s+ic=(\S+)",deck,re.M|re.I)
        branches=[]
        for i,branch in enumerate(resistors.get("VCOMMAND_series_to_AGND",[]),1):
            res=float(branch["R_ohm"]);cap=float(branch["C_F"])
            if min(res,cap)<=0:raise ValueError("Nonpositive physical VCOMMAND R/C")
            initial=(f" IC={float(source_ic[1]):.12g}" if source_ic else "")
            branches.extend((f"Rcmdadd{i} vcommand fwcmdcap{i} {res:.14g}",
                             f"Ccmdadd{i} fwcmdcap{i} 0 {cap:.14g}{initial}"))
        for i,branch in enumerate(resistors.get("VOUT_series_to_FB_REF",[]),1):
            res=float(branch["R_ohm"]);cap=float(branch["C_F"])
            if min(res,cap)<=0:raise ValueError("Nonpositive physical VOUT to FB_REF R/C")
            output_ic=re.search(r"^Cout \S+ \S+ \S+\s+ic=(\S+)",deck,re.M|re.I)
            # Cold starts start discharged. Warm fixtures overwrite this estimate
            # with the exact capacitor voltage obtained from both feedback loops.
            initial=(max(0.,value(output_ic[1])-2.535) if output_ic else 0.)
            branches.extend((f"Rffadd{i} out fwffcap{i} {res:.14g}",
                             f"Cffadd{i} fwffcap{i} fbref {cap:.14g} IC={initial:.14g}"))
        if "secondary_OV_override" in resistors:branches.append(upper_clamp(resistors["secondary_OV_override"]))
        if "secondary_UV_override" in resistors:branches.append(lower_clamp(resistors["secondary_UV_override"]))
        if branches:
            deck,n=re.subn(r"^(Cf2 vcommand 0 .*?)$",lambda m:m[1]+"\n"+"\n".join(branches),
                           deck,flags=re.M|re.I)
            if n!=1:raise ValueError("Missing physical VCOMMAND shunt")
    return deck
