"""Compare independently-generated warm power-stage decks, routing matrices and reported observations with the prior board."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import re
import zipfile

PRIOR = 'e0b913b8702aaf28708b46cafd2b1cc957a9cafc72af69432cf089e0306b8400'
H=lambda data:hashlib.sha256(data).hexdigest()

def rows(path):
    if not path.is_file():return []
    with path.open(encoding='utf-8-sig',newline='') as source:return list(csv.DictReader(source))

def deck(folder,name):
    src=folder/name
    raw=src.read_bytes(); lines=raw.splitlines()[1:]
    body=b'\n'.join(line for line in lines if line.strip() and not line.lstrip().startswith(b'*'))+b'\n'
    files={}; models={}
    def read_deps(data):
        for line in data.splitlines():
            m=re.match(rb'^\s*\.(?:include|inc|lib)\s+("[^"]+"|\S+)',line,flags=re.I)
            if not m:continue
            child=m.group(1).strip(b'"').decode('latin1'); obj=folder/child
            if child in files:continue
            if not obj.is_file():raise ValueError(f'Cannot resolve {obj} from {folder}/{name}')
            files[child]=obj; content=obj.read_bytes(); models[child]=H(content); read_deps(content)
    read_deps(body)
    for key in ('spice.rc','.spiceinit'):
        if (folder/key).is_file():files[key]=folder/key;models[key]=H(files[key].read_bytes())
    files[name]=src
    return {'native_deck_SHA256':H(raw),'executable_SHA256':H(body),'model_SHA256':models},files

def observations(out):
    found={}
    matrix=json.loads((out/'output_bus_fine.json').read_text()); caps=matrix['reference_order'];board=matrix['board_sha256']
    for key,unit in [('R20_mohm','mohm'),('L_nH','nH')]:
        for i,ref in enumerate(caps):
            for j,other in enumerate(caps):found[(f'five_port:{ref}:{other}',key,unit)]=matrix[key][i][j]
    tests=[('output_capacitor_currents.csv',['input_V','reference'],{'AC_only_RMS_A':'A','full_RMS_A':'A'}),
           ('secondary_sensitivity.csv',['diode_temperature_C','half_secondary_path_nH','maxstep_ns','transformer_fixture'],{
               'D1_reverse_V':'V','D2_reverse_V':'V',**{f'Q{i}_{terminal}_V':'V' for i in range(1,5) for terminal in ('die','lead')}}),
           ('forced_individual_envelope.csv',['J1_V','reference'],{'peak_die_V':'V','peak_terminal_V':'V'}),
           ('forced_slew/body_diode_slew.csv',['J1_V','reference'],{'terminal_rising_V_ns':'V/ns','die_same_step_rising_V_ns':'V/ns',
               'source_terminal_rising_1ns_V_ns':'V/ns','all_fixtures_max_rising_die_V_ns':'V/ns','body_diode_A_before':'A','body_diode_A_after':'A'}),
           ('worst_capacitor_sharing.csv',['reference'],{'AC_rms_A':'A','headroom_A':'A'})]
    for name,ids,fields in tests:
        for r in rows(out/name):
            if r.get('board_sha256',r.get('input_board_sha256',board))!=board:raise ValueError(f'Foreign result {name}')
            label=name+':'+':'.join(r[k] for k in ids)
            for metric,unit in fields.items():found[(label,metric,unit)]=float(r[metric])
    return board,found

def inventory(power,forced,out):
    located={}
    for v in (40,50,60):
        located[f'power_seed/{v}']=(power/str(v),'case.cir')
        located[f'five_port/{v}']=(out/'output_branch_fine_cases'/str(v),'case.cir')
    for folder in sorted((out/'secondary_cases').glob('*')):
        if folder.is_dir(): located['secondary/'+folder.name]=(folder,'case.cir')
    for r in rows(forced/'bridge_forced_results.csv'):
        label='/'.join([r['Vin'],r['fixture'],r['name']]);sel=r['solver_attempts'].split('/')[-1];name={'original':'case.cir','gear':'retry_gear.cir','klu':'retry_klu.cir'}[sel]
        located['forced/'+label]=(forced/label,name)
    for r in rows(out/'forced_slew/body_diode_slew.csv'):
        label=r['J1_V']+'V';located['slew/'+label]=(out/'forced_slew'/label/r['replay_solver'],'case.cir')
    return {k:v for k,v in located.items() if (v[0]/v[1]).is_file()}

def csvfile(path,records):
    with path.open('w',encoding='utf-8',newline='') as o:
        w=csv.DictWriter(o,fieldnames=records[0]);w.writeheader();w.writerows(records)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for k in ('power','forced','results','reference','out'):p.add_argument('--'+k,type=Path,required=True)
    p.add_argument('--record-reference',action='store_true',help='Capture originals and their reported metrics from the known FW7 output')
    p.add_argument('--partial',action='store_true',help='Report only completed groups during a live simulation')
    a=p.parse_args();a.out.mkdir(parents=True,exist_ok=True)
    board,data=observations(a.results);cases=inventory(a.power,a.forced,a.results)
    if a.record_reference:
        if board!=PRIOR or len(cases)!=35:raise ValueError(f'Expected the 35 original FW7 decks, found {len(cases)}')
        a.reference.parent.mkdir(exist_ok=True,parents=True);case_ids={}
        with zipfile.ZipFile(a.reference.with_suffix('.zip'),'w',zipfile.ZIP_DEFLATED) as z:
            for label,(folder,name) in cases.items():
                case_ids[label],files=deck(folder,name)
                for member,src in files.items():z.write(src,label+'/'+member)
        a.reference.write_text(json.dumps(dict(board_SHA256=board,cases=case_ids,measurements=[[*k,value] for k,value in data.items()],
            method='Original KiCad FW7 coupled output extraction and independently completed switched, secondary and forced commutation runs. The accompanying archive preserves the original 35 executable decks and all their referenced models.'),indent=2));return
    previous=json.loads(a.reference.read_text());old=previous['cases'];old_data={tuple(r[:3]):r[3] for r in previous['measurements']}
    if previous['board_SHA256']!=PRIOR or board==PRIOR:raise ValueError('Revised and original data have incorrect identities')
    if not a.partial and (set(old)!=set(cases) or set(old_data)!=set(data)):
        raise ValueError(f'Missing decks {sorted(set(old)-set(cases))}, measurements {len(set(old_data)-set(data))}')
    comparison=[]
    for label,(folder,name) in sorted(cases.items()):
        check,_=deck(folder,name);orig=old[label];matching=check['executable_SHA256']==orig['executable_SHA256'] and check['model_SHA256']==orig['model_SHA256']
        comparison.append(dict(board_sha256=board,reference_board_sha256=PRIOR,case=label,executable_and_models_match=matching,
             current_deck_sha256=check['native_deck_SHA256'],reference_deck_sha256=orig['native_deck_SHA256'],current_executable_SHA256=check['executable_SHA256'],reference_executable_SHA256=orig['executable_SHA256']))
    measurements=[dict(board_sha256=board,reference_board_sha256=PRIOR,witness=label,metric=metric,unit=unit,reference=old_data[label,metric,unit],
                      revised=value,difference=value-old_data[label,metric,unit]) for (label,metric,unit),value in sorted(data.items())]
    csvfile(a.out/'correlated_cases.csv',comparison);csvfile(a.out/'correlated_observations.csv',measurements)
    scope={'board_sha256':board,'reference_board_sha256':PRIOR,'native_cases':len(comparison),'executable_and_model_matches':sum(r['executable_and_models_match'] for r in comparison),
           'observations':len(measurements),'maximum_absolute_difference_per_unit':{u:max(abs(r['difference']) for r in measurements if r['unit']==u) for u in sorted({r['unit'] for r in measurements})},
           'complete':set(old)==set(cases) and set(old_data)==set(data),'scope':'Warm operating fixtures only. Startup qualification uses the separately changed CC14. Executable equivalence removes the SPICE title, empty and full comment lines only, and hashes every referenced model plus both local initialization files when present. New physical results are parsed from the revised board run.'}
    (a.out/'correlation.json').write_text(json.dumps(scope,indent=2));print(json.dumps(scope,indent=2))

if __name__=='__main__':main()
