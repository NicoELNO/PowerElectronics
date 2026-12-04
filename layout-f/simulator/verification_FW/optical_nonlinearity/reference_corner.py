"""Use the documented TI TL431BI typical values for room and retain the independent high stress library."""
from pathlib import Path
import re


def install_reference(source, destination, *, upper=False):
    source=Path(source);destination=Path(destination)
    if upper:
        body=source.read_text(encoding="latin1")
        if "2.541000000" not in body or "Iref_bias 11 6 DC 6.5u" not in body:
            raise ValueError(f"Unknown upper-stress TL431 model in {source}")
        destination.write_bytes(source.read_bytes())
        return
    body=source.read_text(encoding="latin1")
    # TI TL431BI datasheet, electrical characteristics, 25 C, IKA=10 mA:
    # https://www.ti.com/lit/ds/symlink/tl431.pdf
    body,n=re.subn(r"^Bref_of_ka ref_of_ka 0 V=.*$",
                   "Bref_of_ka ref_of_ka 0 V=2.495-.0014*min(max(V(7,6)-2.495,0),7.505)",
                   body,flags=re.M)
    if n!=1:raise ValueError("Expected the stabilized TI shunt reference equation")
    body,n=re.subn(r"^Iref_bias 11 6 DC \S+","Iref_bias 11 6 DC 2u",body,flags=re.M)
    if n!=1:raise ValueError("Expected the TI shunt reference pin current")
    body="* Room nominal, TL431BI: 2.495 V, Iref 2 uA, slope -1.4 mV/V up to VKA 10V.\n"+body
    destination.write_text(body,encoding="latin1")
