"""Verify the sign of the VDMOS intrinsic diode-current observable on a DC-biased copy of the exact MOSFET model."""
import argparse
import csv
import hashlib
import re
import subprocess
from pathlib import Path


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for arg in ("source","out","ngspice"):
        p.add_argument("--"+arg,type=Path,required=True)
    a=p.parse_args()
    text=a.source.read_text(encoding="latin1")
    core=re.search(r"(?im)^\.model NF200 VDMOS\([^\n]*(?:\n\+[^\n]*)*\)",text)
    if not core:raise ValueError("The reference deck has no NF200 VDMOS card")
    board=re.search(r"Layout FW board SHA256 ([0-9a-f]{64})",text)[1]
    device=core[0].strip()
    a.out.mkdir(parents=True,exist_ok=True)
    body="\n".join(("Intrinsic diode DC sign verification | "+board,device,"Vds d 0 0","M1 d 0 0 NF200 temp=25",
        ".dc Vds -1 1 1",".save v(d) i(Vds) @m1[idio]",".control","set wr_singlescale","run",
        "wrdata dc_samples.dat v(d) i(Vds) @m1[idio]","quit",".endc",".end",""))
    deck=a.out/"case.cir";deck.write_text(body,encoding="ascii")
    subprocess.run([str(a.ngspice.resolve()),"-b","-o","run.log",deck.name],cwd=a.out,check=True,stdout=subprocess.DEVNULL)
    log=(a.out/"run.log").read_text(errors="replace")
    if re.search(r"(?im)^error:|aborted|fatal error",log):raise RuntimeError("The DC sign-control run failed")
    raw=[[float(x) for x in line.split()] for line in (a.out/"dc_samples.dat").read_text().splitlines() if line.strip()]
    if len(raw)!=3 or raw[0][1]!=-1 or raw[2][1]!=1 or raw[0][3]<=.1 or abs(raw[2][3])>=10e-6:
        raise ValueError(f"Unexpected diode current polarity or reverse leakage: {raw}")
    sha=lambda file:hashlib.sha256(file.read_bytes()).hexdigest()
    with (a.out/"dc_polarity.csv").open("w",encoding="utf-8",newline="") as sink:
        w=csv.writer(sink);w.writerow(("board_sha256","bridge_fixture_sha256","probe_deck_sha256","VDS_V","I_voltage_source_A","intrinsic_idio_A"))
        for _,voltage,current,diode in raw:w.writerow((board,sha(a.source),sha(deck),voltage,current,diode))
    print("Forward conduction at VDS = -1 V:",raw[0][3],"A; reverse-biased diode at +1 V:",raw[2][3],"A")


if __name__=="__main__":
    main()
