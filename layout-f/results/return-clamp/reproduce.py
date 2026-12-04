"""Replay the released diagnostic and compare the seven upper-clamp firings."""
import argparse,json,shutil,subprocess,sys,tempfile
from pathlib import Path

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--ngspice",default=shutil.which("ngspice") or shutil.which("ngspice_con"))
    p.add_argument("--out",type=Path,default=Path("rerun-return-clamp"))
    a=p.parse_args()
    if not a.ngspice:p.error("Pass --ngspice with the path to the ngspice executable")
    home=Path(__file__).resolve().parent
    out=a.out.resolve();out.mkdir(exist_ok=True,parents=True)
    subprocess.run([sys.executable,str(home/"compare_cycles.py"),"--out",str(out)],check=True)
    with tempfile.TemporaryDirectory() as work:
        subprocess.run([sys.executable,str(home/"replay_detector.py"),"--ngspice",str(Path(a.ngspice).resolve()),"--out",work],check=True)
        for n in ("result.json","controller_state_54ms.json"):shutil.copyfile(Path(work)/n,out/n)
    r=json.loads((out/"result.json").read_text())
    if len(r["OV_gate_events"])!=7 or r["command_rms_difference_V"]>0.01:
        raise ValueError("Observed gate/command cross-check has changed")
    from plot_cycles import render
    render(home/"source",out)
    print("Verified seven 40 V OV-assist pulses in",out)

if __name__=="__main__":main()
