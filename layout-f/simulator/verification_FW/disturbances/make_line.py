"""Derive the FW line excursion from a routed, calibrated 40 V/5 A regulation case."""
import argparse
import hashlib
from pathlib import Path
import re
import shutil

def physical_raw_endpoints(deck):
    endpoints={15:'f_feed',16:'filt_in',17:'bus'}
    for idx,other in endpoints.items():
        pattern=rf"^(Ccross{idx}\s+)(\S+)(\s+{other}\s+\S+)$"
        hit=re.search(pattern,deck,re.M)
        if not hit or hit[2] not in ('guarded','j1protected'):
            raise ValueError(f'Cannot verify physical RAW terminal of Ccross{idx}')
        deck=re.sub(pattern,lambda m:m[1]+'j1protected'+m[3],deck,flags=re.M)
    return deck

def build(source, output):
    original=Path(source).read_text(encoding="latin-1")
    digest=re.search(r"FW board SHA256 ([a-f0-9]{64})",original).group(1)
    assert re.search(r"^Racc_top\s+\S+\s+\S+\s+37999\.2(?:0*)$",original,re.M)
    assert re.search(r"^Rf1\s+\S+\s+\S+\s+38000$",original,re.M)
    assert re.search(r"^Bload out s0 I=5$",original,re.M)
    circuit=physical_raw_endpoints(original.split(".control")[0])
    # The test imposes the specified waveform at the physical PCB connector.
    # Upstream source/cable impedance is separately modeled by the cold-plug and rated fixtures.
    circuit=re.sub(r"^Vinput terminal 0 .*","Vinput connector 0 PWL(0 40 20m 40 20.1m 60 23m 60 23.1m 40 30m 40)",circuit,flags=re.M)
    circuit=re.sub(r"^(Rfeed terminal source_l|Lsource source_l connector)[^\n]*\n","",circuit,flags=re.M)
    circuit=re.sub(r"^\s*\.tran[^\n]*",r"\n.tran 55n 30m 18.9m 55n uic",circuit,flags=re.M|re.I)
    circuit=re.sub(r"^\.save[^\n]*\n","",circuit,flags=re.M|re.I)
    circuit=circuit.replace(circuit.splitlines()[0],"Layout FW | fully switched 40-60-40 V excursion at 5 A")
    control=[".save v(connector) v(connector) v(bus) v(out) v(mem) v(vcommand)",".control","set numdgt=12","run","let line_end=time[length(time)-1]","print line_end"]
    for tag,a,b in [("initial_drift","19.0m","19.4m"),("before","19.5m","20m"),("ascent","20m","20.1m"),("high","20.1m","23m"),("high_end","22.5m","23m"),("descent","23m","23.1m"),("recovery","23.1m","30m"),("final","29.5m","30m"),("event","20m","30m")]:
        for tag2,vec in [("j1","connector"),("bus","bus"),("j2","out"),("fault","mem")]:
            for op in ("min","max","avg"):
                control.append(f"meas tran {tag}_{tag2}_{op} {op} v({vec}) from={a} to={b}")
    control+=["linearize v(connector) v(bus) v(out) v(mem)","set wr_singlescale","wrdata line_uniform.dat v(connector) v(bus) v(out) v(mem)","quit",".endc",".end"]
    output.mkdir(parents=True,exist_ok=True)
    (output/"line.cir").write_text(circuit+"\n"+"\n".join(control)+"\n",encoding="latin-1")
    for f in ["reference.lib","spice.rc",".spiceinit"]:
        if (source.parent/f).is_file():shutil.copy2(source.parent/f,output/f)
    return digest
if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("regulated_40V_case",type=Path)
    parser.add_argument("--out",type=Path,default=Path(__file__).resolve().parent/"line_case_settled")
    args=parser.parse_args();print(build(args.regulated_40V_case,args.out))
