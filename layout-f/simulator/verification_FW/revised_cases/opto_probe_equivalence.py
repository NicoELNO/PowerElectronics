"""Reformulate the 4N35 LED current readout with its original 2 ohm series resistance."""
import argparse
import csv
import hashlib
import json
import re
import subprocess
from pathlib import Path

import numpy as np


def explicit_led_current(deck):
    """Keep the original junction and Vledshift and remove the series zero-volt current probe."""
    monitor="led_current_as_volts"
    if monitor.lower() in deck.lower():
        raise ValueError("The explicit LED current monitor already exists.")
    element=r"(?im)^Vledsense\s+leda\s+ledp\s+0(?:\.0*)?\s*$"
    diode=r"(?im)^Dled\s+ledp\s+ledk\s+OPTOLED\s*$"
    model=r"(?im)^(\.model\s+OPTOLED\s+D\([^\r\n)]*?\bRs\s*=\s*)(2(?:\.0*)?)(?=\s|\))"
    if len(re.findall(element,deck))!=1 or len(re.findall(diode,deck))!=1 or len(re.findall(model,deck))!=1:
        raise ValueError("Expected the original 2-ohm OPTOLED and its unique series current probe.")
    # Rs is on the physical anode side of a SPICE diode, before its junction and capacitance.
    # The independent cathode offset Vledshift can be nonzero and is intentionally left in place.
    revised=re.sub(element,"Rled_explicit leda ledp 2\nEled_monitor "+monitor+" 0 leda ledp 0.5",deck)
    revised=re.sub(model,r"\g<1>0",revised)
    revised=re.sub(r"(?i)\bi\(\s*vledsense\s*\)","v("+monitor+")",revised)
    if "vledsense" in revised.lower():
        raise ValueError("There is an unhandled reference to the original LED current probe.")
    return revised


def paired_fixture(deck,temperature,shift):
    """Drive the original and explicit forms together for DC, optical AC and forced current transients."""
    optics=re.search(r"(?im)^Bopto0 .*?(?=^Ropto\b)",deck,re.S|re.M)[0]
    fragment="\n".join(("Vledsense leda ledp 0","Dled ledp ledk OPTOLED",f"Vledshift ledk fbk {shift:g}",
                         ".model OPTOLED D(Is=1p N=2 Rs=2 Cjo=50p)",optics.rstrip(),
                         "Ropto opto0 opto 1k","Copto opto 0 9.9471839432435n","Bimon imon 0 V=i(Vledsense)"))
    def branch(name,body):
        return f".subckt {name} leda fbk imon opto\n{body}\n.ends {name}\n"
    return ("Explicit 4N35 series-resistance equivalence, 12 V secondary\n"
            "Vhead rail 0 DC 12 AC 1 PWL(0 12 20u 12 20.02u 25 40u 25 40.1u 6.4 60u 6.4 60.11u 12 100u 12)\n"
            "Vcathode cathode 0 6.5\n"
            "Rdriveo rail anodeo 270\nRbiaso anodeo cathode 68\nRdriven rail anoden 270\nRbiasn anoden cathode 68\n"
            "Xo anodeo cathode io opto LED_OLD\nXn anoden cathode inew optn LED_EXPLICIT\n"+
            branch("LED_OLD",fragment)+branch("LED_EXPLICIT",explicit_led_current(fragment))+
            f".temp {temperature}\n.option reltol=1e-5 abstol=1e-11 vntol=1e-8 method=gear maxord=2\n"
            ".control\nset wr_singlescale\nset numdgt=16\n"
            "dc Vhead 6 25 .05\nwrdata dc.dat v(io) v(inew) v(anodeo) v(anoden) v(opto) v(optn)\n"
            "ac dec 40 10 100Meg\nwrdata ac.dat v(io) v(inew) v(anodeo) v(anoden) v(opto) v(optn)\n"
            "tran 10n 100u 0 5n\nwrdata tran.dat v(io) v(inew) v(anodeo) v(anoden) v(opto) v(optn)\nquit\n.endc\n.end\n")


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source",type=Path,required=True)
    p.add_argument("--write-transformed",type=Path)
    p.add_argument("--verify",type=Path)
    p.add_argument("--ngspice",type=Path)
    a=p.parse_args()
    text=a.source.read_text(encoding="latin1")
    transformed=explicit_led_current(text)
    if a.write_transformed:
        a.write_transformed.parent.mkdir(parents=True,exist_ok=True)
        a.write_transformed.write_text(transformed,encoding="latin1")
    if not a.verify:return
    if not a.ngspice:p.error("--verify needs --ngspice")
    binary=a.ngspice.resolve();results=[]
    for temp in (27,100):
        for offset in (0,-.045,.045):
            folder=a.verify/f"{temp}C_{offset:+.3f}V";folder.mkdir(parents=True,exist_ok=True)
            (folder/"case.cir").write_text(paired_fixture(text,temp,offset),encoding="latin1")
            subprocess.run([binary,"-b","-o","run.log","case.cir"],cwd=folder,check=True,capture_output=True)
            log=(folder/"run.log").read_text(encoding="latin1")
            if re.search(r"(?im)^error:|simulation\(s\) aborted",log):raise RuntimeError(log)
            for mode in ("dc","ac","tran"):
                wave=np.loadtxt(folder/(mode+".dat"))
                if mode=="ac":
                    val=wave[:,1::2]+1j*wave[:,2::2]
                else:val=wave[:,1:]
                if (mode=="tran" and wave[-1,0]<.0000999999) or (mode=="ac" and wave[-1,0]<.999e8):
                    raise ValueError("Incomplete terminal comparison.")
                diff=np.max(abs(val[:,::2]-val[:,1::2]),axis=0)
                peak=np.max(abs(val[:,::2]),axis=0)
                results.append(dict(temp_C=temp,shift_V=offset,analysis=mode,points=len(wave),peak_LED_A=peak[0],
                                    max_LED_error_A=diff[0],max_anode_error_V=diff[1],max_optical_transfer_error_A=diff[2]))
    with (a.verify/"matched_terminal_curves.csv").open("w",encoding="utf-8",newline="") as file:
        w=csv.DictWriter(file,fieldnames=results[0]);w.writeheader();w.writerows(results)
    print(json.dumps({"reference":hashlib.sha256(a.source.read_bytes()).hexdigest(),"cases":len(results),
                      "worst_A":max(r["max_LED_error_A"] for r in results),
                      "worst_anode_V":max(r["max_anode_error_V"] for r in results),
                      "worst_optical_A":max(r["max_optical_transfer_error_A"] for r in results)}))


if __name__=="__main__":
    main()
