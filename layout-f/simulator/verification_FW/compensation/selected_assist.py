"""Use the same physical circuit fragment for the selected switched and linearized cases."""
import argparse
import json
import re
from pathlib import Path
from phase_band import device_model


if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--selection",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--threshold-shift",type=float,help="Aggregate J2 threshold change, V")
    p.add_argument("--adverse-window",action="store_true",help="Include the hot MOS channels, comparator delay, REF input bias and dielectric leakage used in the switched high-reference corner")
    p.add_argument("--precision-reference",type=float,default=2.5,help="Settled secondary precision reference used by the UV comparator")
    args=p.parse_args()
    result=json.loads(args.selection.read_text())
    cfg=device_model.transient_population(result.get("nominal_components",result),upper=args.adverse_window)
    settings=cfg["secondary_OV_override"].copy()
    if args.threshold_shift is not None:settings["combined_rising_error_V"]=args.threshold_shift
    src=device_model.upper_clamp(settings)
    if "secondary_UV_override" in cfg:
        src+="\n"+device_model.lower_clamp(cfg["secondary_UV_override"])
        if cfg["secondary_UV_override"].get("reference")=="precision":
            src+="\n"+f"Vaux_precision accref s0 {args.precision_reference:.13g}"
    src=re.sub(r"\bs0\b","0",src)
    args.out.parent.mkdir(parents=True,exist_ok=True)
    args.out.write_text(src+"\n")
