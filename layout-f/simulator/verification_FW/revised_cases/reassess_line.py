"""Use a completed 30 ms line run only when both generated boards yield identical native simulator input."""
import argparse
import hashlib
import json
import re
import shutil
from pathlib import Path

from warm_equivalence import circuits


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream,"sha256").hexdigest()


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for arg in ("source","target","ngspice"):
        p.add_argument("--"+arg,type=Path,required=True)
    p.add_argument("--adopt",action="store_true")
    a=p.parse_args()
    src=a.source;dst=a.target
    c1,c2=[json.loads((d/"conditions.json").read_text()) for d in (src,dst)]
    s1,v1,l1=circuits(src,"line.cir")
    s2,v2,l2=circuits(dst,"line.cir")
    if s1!=c1["deck_sha256"] or s2!=c2["deck_sha256"] or v1!=v2 or l1!=l2:
        raise ValueError("The complete executable line test or its included files differ; run the new board directly")
    if c1["parent_or_routed_board"]==c2["parent_or_routed_board"]:
        raise ValueError("This witness is for two separate physical board revisions")
    for d,c in ((src,c1),(dst,c2)):
        text=(d/"line.cir").read_text(encoding="latin1")
        if c["parent_or_routed_board"] not in text or not re.search(r"^Css ss 0 1.50u ic=5.05$",text,re.I|re.M):
            raise ValueError("Board identity or fitted 1.50 uF CC14 in the charged steady state is missing")
    r=dict(measured_board_sha256=c1["parent_or_routed_board"],assessed_board_sha256=c2["parent_or_routed_board"],
           executed_deck_sha256=s1,assessed_deck_sha256=s2,matching_active_lines_sha256=v1,
           matching_dependencies=l1,simulator_sha256=digest(a.ngspice),measurements_transferred=False)
    record=dst/"line_equivalence.json"
    if a.adopt:
        log=(src/"line.log").read_text(encoding="latin1")
        m=json.loads((src/"metrics.json").read_text())
        if (m.get("line_end",0)<.03-1e-8 or re.search(r"timestep too small|aborted|fatal error",log,re.I)
                or not (src/"line_uniform.dat").is_file()):
            raise ValueError("Source run incomplete")
        keep={"line.cir":"source_measured_line.cir","conditions.json":"source_measured_conditions.json",
              "metrics.json":"source_measured_metrics.json","line.log":"line.log","line_uniform.dat":"line_uniform.dat"}
        for before,after in keep.items():
            shutil.copyfile(src/before,dst/after)
        r.update(measurements_transferred=True,output_hashes={name:digest(dst/name) for name in keep.values()})
    elif record.is_file() and json.loads(record.read_text()).get("measurements_transferred"):
        raise ValueError("A completed line equivalence record exists")
    record.write_text(json.dumps(r,indent=2))
    print("Line test",v1,"verified; transferred",r["measurements_transferred"])


if __name__=="__main__":
    main()
