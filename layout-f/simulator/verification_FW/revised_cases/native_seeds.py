"""Prepare the three instrumented regulation, overload and upper-reference fixtures on a chosen board."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

from build_cases import digest, replace_once, ROOT
from nominal_load import make as make_nominal_event


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for opt in ("board","params","work","ngspice"):
        p.add_argument("--"+opt,type=Path,required=True)
    a=p.parse_args()
    out=a.work.resolve()
    route=json.loads(a.params.read_text(encoding="utf-8-sig"))
    if route["board_sha256"]!=digest(a.board):
        raise ValueError("Board does not match the extracted parameters")
    subprocess.run([sys.executable,str(ROOT/"simulation_FW/run.py"),"regulated","overload","load","timing",
        "commutation","--stage-only","--params",str(a.params.resolve()),"--work",str(out),"--out",str(out/"seed_receipts"),
        "--workers","1","--ngspice",str(a.ngspice.resolve())],check=True)
    cases=out/"cases"
    for v in (40,50,60):
        make_nominal_event(cases/"regulated"/str(v)/"case.cir",cases/"nominal_return"/str(v))
        d=cases/"upper_reference"/str(v)
        d.mkdir(exist_ok=True,parents=True)
        src=cases/"load"/str(v)
        for lib in ("reference.lib","spice.rc",".spiceinit"):
            shutil.copyfile(src/lib,d/lib)
        deck=(src/"case.cir").read_text(encoding="latin1")
        if route["board_sha256"] not in deck or "Ccross15 j1protected" not in deck:
            raise ValueError("Invalid routed upper-reference seed")
        # Preserve the selected board's entire switched network and the
        # original weak/high-reference component values. Only the stimulus
        # and recording schedule are taken from the settled comparison.
        original=ROOT/"verification_FW/disturbances/upper_reference/cases"/str(v)/"case.cir"
        benchmark=original.read_text(encoding="latin1")
        load=re.search(r"^Bload out s0 I=.*$",benchmark,re.M)[0]
        deck=replace_once(deck,r"^Bload out s0 I=.*$",load)
        if "20.00125m" not in load or "24.00125m" not in load:
            raise ValueError("Settled 4 ms load removal changed")
        body=deck[:deck.index("\n.tran ")]
        body=re.sub(r"^\.save .*\n","",body,flags=re.M|re.I)
        deck=body+benchmark[benchmark.index("\n.tran "):]
        (d/"case.cir").write_text(deck,encoding="latin1")
        if not all(token in deck for token in ("Vacc_feed refint s0 2.5035966","Racc_bot accp s0 9997.749675")):
            raise ValueError("Upper-reference seed lost its bias corner")
        for group in ("regulated","overload","nominal_return","upper_reference"):
            folder=cases/group/str(v)
            (folder/"extraction_receipt.json").write_text(json.dumps({
                "board_sha256":route["board_sha256"],"params_sha256":digest(a.params),
                "deck_sha256":digest(folder/"case.cir"),"group":group,"input_V":v},indent=2))
    print(cases)


if __name__=="__main__":
    main()
