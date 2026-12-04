"""Rerun the native ERC, DRC, schematic parity and independent pad mapping on a scratch copy."""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET

ROOT=Path(__file__).resolve().parent
STEM='Group15_FullBridge'
BOARD_SHA='ed334be3f722ee61726b90dc3da6ddff548f092a9327b5b0e92fa017158b31ab'

def check_pads(pcb,xml,out):
    import pcbnew
    board=pcbnew.LoadBoard(str(pcb));tree=ET.parse(xml)
    expected={(n.get('ref'),n.get('pin')):net.get('name') for net in tree.findall('./nets/net') for n in net.findall('node')}
    mapped=[]
    for fp in board.GetFootprints():
        for pad in fp.Pads():
            if not pad.GetNumber():continue
            if not any(pad.IsOnLayer(layer) for layer in (pcbnew.F_Cu,pcbnew.B_Cu)):continue
            ref=fp.GetReference();pin=pad.GetNumber();mapped.append((ref,pin,pad.m_Uuid.AsString(),pad.GetNetname(),expected.get((ref,pin),'')))
    if len(mapped)!=726 or len(expected)!=706 or any(p[3]!=p[4] for p in mapped):raise ValueError('Native numbered-pad comparison differs from FW8.')
    with out.open('w',newline='',encoding='utf-8-sig') as file:
        writer=csv.writer(file);writer.writerow(('Reference','Pad','Native pad UUID','Physical net','Schematic net'));writer.writerows(sorted(mapped))
    print(f'{len(mapped)} numbered lands agree with {len(expected)} schematic pin nodes.',flush=True)

if __name__=='__main__':
    if len(sys.argv)>1 and sys.argv[1]=='_pins':
        check_pads(*map(Path,sys.argv[2:]));os._exit(0)
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--cli',default=shutil.which('kicad-cli'),help='KiCad 10 command-line executable')
    ap.add_argument('--kicad-python',help='Python executable with the KiCad pcbnew bindings; automatically detected alongside the Windows CLI')
    ap.add_argument('--all-advisories',action='store_true',help='Also enable six optional KiCad rules in the scratch copy and report every advisory')
    ap.add_argument('--out',type=Path,default=ROOT.parent/(ROOT.name+'_cad_check'))
    a=ap.parse_args()
    if not a.cli:ap.error('Pass --cli with the path to KiCad 10 kicad-cli.')
    cli=Path(a.cli).resolve(); py=Path(a.kicad_python).resolve() if a.kicad_python else cli.with_name('python.exe') if os.name=='nt' else Path(sys.executable)
    out=a.out.resolve()
    if out==ROOT or ROOT in out.parents or out in ROOT.parents:ap.error('Choose an output directory outside the release')
    project=out/'KiCad';out.mkdir(parents=True,exist_ok=True)
    if project.exists():ap.error('Choose a new output directory; its KiCad copy already exists')
    shutil.copytree(ROOT/'KiCad',project,ignore=shutil.ignore_patterns('*.kicad_prl','*.lck'))
    b=project/(STEM+'.kicad_pcb');s=project/(STEM+'.kicad_sch')
    if hashlib.sha256(b.read_bytes()).hexdigest()!=BOARD_SHA:raise ValueError('This checker is for the FW8 board.')
    commands=[[cli,'sch','erc','--severity-all','--exit-code-violations','--format','json','-o',out/'ERC.json',s],
              [cli,'pcb','drc','--severity-all','--all-track-errors','--schematic-parity','--exit-code-violations','--format','json','-o',out/'DRC.json',b],
              [cli,'sch','export','netlist','--format','kicadxml','-o',out/'netlist.xml',s],
              [py,Path(__file__).resolve(),'_pins',b,out/'netlist.xml',out/'Physical_pad_net_comparison.csv']]
    if a.all_advisories:
        settings=project/(STEM+'.kicad_pro');config=json.loads(settings.read_text(encoding='utf-8-sig'))
        erc=config.setdefault('erc',{}).setdefault('rule_severities',{})
        for name in ('single_global_label','four_way_junction','simulation_model_issue','footprint_filter'):erc[name]='warning'
        drc=config['board']['design_settings']['rule_severities']
        for name in ('footprint_filters_mismatch','tuning_profile_track_geometries'):drc[name]='warning'
        settings.write_text(json.dumps(config,indent=2),encoding='utf-8')
        for command in commands[:2]:command.remove('--exit-code-violations')
    for command in commands:subprocess.run(list(map(str,command)),check=True)
    erc=json.loads((out/'ERC.json').read_bytes());drc=json.loads((out/'DRC.json').read_bytes())
    if a.all_advisories:
        from collections import Counter
        hints=Counter(r['type'] for sheet in erc['sheets'] for r in sheet['violations'])
        parity=Counter(r['type'] for r in drc['schematic_parity'])
        if drc['violations'] or drc['unconnected_items'] or hints!={'footprint_filter':127,'single_global_label':22,'four_way_junction':1} or parity!={'footprint_filters_mismatch':127}:
            raise ValueError(f'Optional native check differs from the saved review. ERC {hints}, DRC parity {parity}.')
    receipt=dict(board_sha256=BOARD_SHA,all_optional_advisories=a.all_advisories,KiCad=drc['kicad_version'],ERC=sum(len(s['violations']) for s in erc['sheets']),DRC=len(drc['violations']),
          unconnected=len(drc['unconnected_items']),schematic_parity=len(drc['schematic_parity']),numbered_lands=726,logical_pin_nodes=706,
          ignored_ERC_rules=[r['key'] for r in erc['ignored_checks']],ignored_DRC_rules=[r['key'] for r in drc['ignored_checks']])
    (out/'native_check.json').write_text(json.dumps(receipt,indent=2));print(json.dumps(receipt,indent=2))
