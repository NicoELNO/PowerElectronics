"""Repeat the native 50 V/5 A fast return at the two independent DC trim-voltage estimates."""
import argparse
import csv
import json
from pathlib import Path
import re
import shutil
import subprocess

import numpy as np


def main(args):
    source=args.source.resolve()
    rows=[];template=(source/"case.cir").read_text()
    for kind,cal in (("current-balance bias",args.calibration),("routed seed Cf2 IC",args.routed_calibration)):
        data=json.loads(cal.read_text())
        assert data["selected_RP1_ohm"]==37999.5 and data["J2_target_V"]==12
        h=data.get("selection_board_sha256")
        if kind.startswith("routed") and h!=args.board:raise ValueError("Final seed calibration belongs to a different PCB")
        dest=args.out/kind.split()[0];dest.mkdir(parents=True,exist_ok=True)
        servo=data["solved_servo_V"]
        circuit,n=re.subn(r"(?m)^(Vfixedtrim acservo 0 )\S+",lambda m:m[1]+f"{servo:.15g}",template)
        if n!=1:raise ValueError("Use the locked fast-only 50 V circuit")
        for fn in ("spice.rc",".spiceinit","TL431_vendor.lib"):shutil.copyfile(source/fn,dest/fn)
        (dest/"case.cir").write_text(circuit)
        subprocess.run([str(args.ngspice.resolve()),"-b","-o","run.log","case.cir"],cwd=dest,check=True,stdout=subprocess.DEVNULL)
        p=np.loadtxt(dest/"op.dat").reshape(-1);ac=np.loadtxt(dest/"response.dat")
        f=ac[:,0];h=ac[:,1]+1j*ac[:,2];g=20*np.log10(abs(h));a=np.rad2deg(np.unwrap(np.angle(h)))
        ii=np.flatnonzero(np.diff(np.signbit(g)));assert len(ii)==1;i=ii[0];t=-g[i]/(g[i+1]-g[i])
        rows.append(dict(board_sha256=args.board,bias_source=kind,RP1_ohm=data["selected_RP1_ohm"],
                         estimated_bridge_command_V=data["bridge_target_command_V"],held_servo_V=servo,
                         local_AC_operating_command_V=p[2],LED_mA=p[1]*1000,J2_V=p[5],fast_crossover_Hz=f[i]*(f[i+1]/f[i])**t,
                         fast_PM_deg=180+a[i]+t*(a[i+1]-a[i])))
    with (args.out/"trim_sensitivity.csv").open("w",newline="") as file:
        w=csv.DictWriter(file,rows[0]);w.writeheader();w.writerows(rows)
    print(rows)


if __name__=="__main__":
    q=argparse.ArgumentParser(description=__doc__)
    for name in ("source","calibration","routed-calibration","out","ngspice"):q.add_argument("--"+name,type=Path,required=True)
    q.add_argument("--board",required=True);main(q.parse_args())
