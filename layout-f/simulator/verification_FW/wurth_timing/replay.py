"""Recheck the 40 V pulse aperture with the manufacturer's full high-frequency winding."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re
import shutil
import sys

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
sys.path.insert(0,str(ROOT/"simulation_FW"))
from run import csvout,spice
from summarize import calc_timing


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--ngspice",required=True)
    p.add_argument("--primary",type=Path,help="fresh primary work directory for regenerating exact circuits")
    p.add_argument("--params",type=Path,default=ROOT/"extraction_FW/results/routed.json")
    p.add_argument("--out",type=Path,default=HERE)
    p.add_argument("--calibration",type=Path,help="Fit the completed upper-reference optical/precision circuit as the real J2 load")
    p.add_argument("--workers",type=int,default=2)
    a=p.parse_args()
    a.ngspice=str(Path(shutil.which(a.ngspice) or a.ngspice).resolve())
    pars=json.loads(a.params.read_text(encoding="utf-8-sig"))
    dest=a.out.resolve()
    def run(test):
        group,width=test
        path=dest/group/str(width);path.mkdir(parents=True,exist_ok=True)
        if a.primary:
            src=a.primary/"cases"/group/f"40_{width}"
            for f in src.iterdir():
                if f.is_file() and (f.suffix==".lib" or f.name in (".spiceinit","spice.rc")):shutil.copyfile(f,path/f.name)
            cir=(src/"case.cir").read_text(encoding="latin1")
            if pars["board_sha256"] not in cir:
                raise ValueError(f"{src} is from a different routed board")
            for element,value in (("Lj1guard","1.486e-6"),("Cj1guard","9.173e-12")):
                cir,n=re.subn(r"^("+element+r"\s+\S+\s+\S+\s+)\S+",lambda m:m[1]+value,cir,flags=re.M|re.I)
                assert n==1
            assert "Rfw_winding fw_lcon_pad1 fw_lcon_core 0.002034216" in cir
            cir=cir.replace("\nRfw_winding","\nRvendor_loss fw_lcon_pad1 j1protected 1082\nRfw_winding",1)
            assert cir.count("Rvendor_loss")==1
            if a.calibration:
                sys.path.insert(0,str(HERE.parent/"revised_cases"))
                from build_cases import control, digest
                from matched_load import ic
                cal=json.loads(a.calibration.read_text(encoding="utf-8-sig"))
                assert "Vhold out s0 12.0199" in cir and "V14width g14ideal" in cir
                cir=cir.replace("\n.options","\n* UC3825A fault memory (end of feedback in fixed-width fixture)\n.options",1)
                cir,op=control(cir,path,cal,Path(a.ngspice),room=False,desired_command=ic(cir,"Cf2"))
                (path/"installed_control.json").write_text(json.dumps({"board_sha256":pars["board_sha256"],
                    "calibration_sha256":digest(a.calibration),"RP1_ohm":cal["selected_RP1_ohm"],"DC":op},indent=2))
            (path/"case.cir").write_text(cir,encoding="latin1")
        val=spice(a,path,("end_time","excess_a","bus_p199","isource"))
        assert val["end_time"]>=.0009803
        return dict(line_V=40,width_ns=width,**val),group
    with ThreadPoolExecutor(a.workers) as pool:
        results=list(pool.map(run,[(g,w) for g in ("timing","commutation") for w in (4651,4656)]))
    for group in ("timing","commutation"):
        hits=[r for r,g in results if g==group];csvout(dest/(group+".csv"),hits)
    reference=calc_timing([r for r,g in results if g=="commutation"],pars)
    out=calc_timing([r for r,g in results if g=="timing"],pars,reference)
    csvout(dest/"vendor_timing.csv",out)
    print(out)


if __name__=="__main__":
    main()
