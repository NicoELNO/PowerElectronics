"""Publish verified warm results for the assessed PCB while retaining the measured source identity."""
import argparse
import csv
import json
from pathlib import Path
import shutil
import matplotlib
from PIL import Image,ImageDraw,ImageFont
import pymupdf
from warm_equivalence import digest


def publish_file(src,dst,labels,origin):
    dst.parent.mkdir(parents=True,exist_ok=True)
    if src.suffix==".csv" and src.stat().st_size<5_000_000:
        with src.open(encoding="utf-8-sig",newline="") as inp,dst.open("w",encoding="utf-8",newline="") as out:
            parser=csv.DictReader(inp)
            if set(labels)&set(parser.fieldnames):raise ValueError("Unexpected pre-existing assessment columns")
            writer=csv.DictWriter(out,[*parser.fieldnames,*labels]);writer.writeheader()
            writer.writerows({**row,**labels} for row in parser)
        return "source values with assessment columns"
    if src.suffix==".json":
        obj=json.loads(src.read_bytes())
        if isinstance(obj,dict):
            obj.update(labels);dst.write_text(json.dumps(obj,indent=2));return "source values with assessment identity"
    if src.suffix==".png":
        with Image.open(src) as old:
            w,h=old.size
            font=ImageFont.truetype(str(Path(matplotlib.get_data_path())/"fonts/ttf/DejaVuSans.ttf"),max(14,round(w*.012)))
            margin=max(9,round(w*.008));extra=2*margin+font.size
            frame=Image.new("RGB",(w,h+extra),"white");frame.paste(old,(0,0))
            draw=ImageDraw.Draw(frame);draw.line((0,h,w,h),fill="#d1d6d6",width=1)
            draw.text((margin,h+margin-2),origin,font=font,fill="#363e3e")
            frame.save(dst)
        return "source plot with board/source caption"
    if src.suffix==".pdf":
        with pymupdf.open(src) as old,pymupdf.open() as new:
            for i,page in enumerate(old):
                w,h=page.rect.width,page.rect.height
                p=new.new_page(width=w,height=h+18);p.show_pdf_page(pymupdf.Rect(0,0,w,h),old,i)
                p.insert_text(pymupdf.Point(8,h+12),origin,fontsize=7.5,fontname="helv",color=(.20,.24,.24))
            new.save(dst)
        return "source plot with board/source caption"
    shutil.copyfile(src,dst);return "unmodified source"


def main(args):
    cert=args.evidence/"warm_control_equivalence.json";proof=json.loads(cert.read_bytes())
    oldsha=proof["source_board_sha256"];newsha=proof["applicable_routed_board_sha256"]
    if not args.control_only and (set(proof["warm_signed_witness"])!={"plus","minus"} or "signed_fast_PM_deg" not in proof):
        raise ValueError("Both signed sources must be complete")
    labels=dict(measured_source_board_sha256=oldsha,assessed_board_sha256=newsha)
    origin=f"Assessed Layout F {newsha[:12]}  |  source simulation {oldsha[:12]}  |  verified warm-loop equivalence"
    if args.target.exists() and not (args.target/"equivalence_source.json").exists():
        raise ValueError("Choose a separate target folder; existing measured populations are preserved")
    args.target.mkdir(parents=True,exist_ok=True)
    marker=args.target/"equivalence_source.json"
    previous=json.loads(marker.read_bytes()) if marker.is_file() else labels
    if previous!=labels:raise ValueError("Target belongs to different source or assessed PCB")
    marker.write_text(json.dumps(labels,indent=2))
    rows=[]
    for src in args.population.rglob("*"):
        if src.is_file():
            path=src.relative_to(args.population);dst=args.target/path
            mode=publish_file(src,dst,labels,origin)
            rows.append(dict(file=path.as_posix(),input_SHA256=digest(src),published_SHA256=digest(dst),handling=mode,**labels))
    shutil.copytree(args.evidence,args.target/"warm_equivalence",dirs_exist_ok=True)
    foot=args.target/"warm_equivalence/published_fingerprints.csv"
    with foot.open("w",encoding="utf-8",newline="") as file:
        writer=csv.DictWriter(file,rows[0]);writer.writeheader();writer.writerows(rows)
    if args.control_only:
        print(f"{len(rows)} warm control source artifacts. Signed results remain separate.");return
    raw=args.new_signed/"measured_FW7";raw.mkdir(exist_ok=True,parents=True)
    for name in ("conditions.json","result.json","switched_response.csv"):
        shutil.copyfile(args.old_signed/name,raw/name)
    for pol in ("plus","minus"):
        (raw/pol).mkdir(exist_ok=True)
        for name in ("case.cir","reference.lib","spice.rc",".spiceinit","run.log"):
            shutil.copyfile(args.old_signed/pol/name,raw/pol/name)
    shutil.copyfile(args.old_signed/"native_waveforms.npz",args.new_signed/"native_waveforms.npz")
    shutil.copyfile(cert,args.new_signed/"warm_control_equivalence.json")
    for name in ("switched_response.csv","switched_loop_injection.png"):
        publish_file(args.old_signed/name,args.new_signed/name,labels,origin)
    sr=json.loads((args.old_signed/"result.json").read_bytes());sr.update(labels)
    sr.update(board_sha256=newsha,warm_equivalence_sha256=digest(cert),measurement="FW7 signed traces. Executable decks match the assessed FW8 after board identification and numeric CC14 spelling are normalized.")
    (args.new_signed/"result.json").write_text(json.dumps(sr,indent=2))
    (args.new_signed/"Rescore.md").write_text(
        "# Recheck the switched injection\n\n"
        f"The plus and minus decks were regenerated on FW8 `{newsha}`. The two archived time-domain captures came from FW7 `{oldsha}`. "
        "Each source deck had the fitted 1.5 µF CC14 initialized at 5.05 V. Both executable circuits and their reference models match on the two boards. "
        "The compact array contains the actual ±3 mV-per-tone command, drive, J2, latch and precision-servo traces. The DC trim is held fixed for the fast return.\n\n"
        "From the extracted release directory, use PowerShell to score a scratch copy. The script validates both deck identities, reference libraries, latch and stop time before taking the signed half-difference.\n\n"
        "```powershell\n"
        "$resultCopy = Join-Path (Split-Path (Get-Location) -Parent) 'Group15_injection_rescore'\n"
        "Copy-Item -Recurse -LiteralPath 'results/injection' -Destination $resultCopy\n"
        "python simulator/verification_FW/optical_nonlinearity/fast_injection.py --score-only --calibration simulator/verification_FW/optical_nonlinearity/RP1_28k7_11n_delayed_UV/selection_result.json --params extraction/qualified_params.json --fast-reference results/control/nominal/native_bode.csv --out $resultCopy\n"
        "```\n\nThe full release replay also runs both board-native polarities in ngspice.\n",encoding="utf-8")
    print(f"{len(rows)} warm control source artifacts; signed {sr['crossover_Hz']:.3f} Hz, {sr['phase_margin_deg']:.3f} deg")


if __name__=="__main__":
    q=argparse.ArgumentParser(description=__doc__)
    for n in ("evidence","population","target","old-signed","new-signed"):q.add_argument("--"+n,type=Path,required=True)
    q.add_argument("--control-only",action="store_true",help="Publish completed small-signal results while signed captures are pending")
    main(q.parse_args())
