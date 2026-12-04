"""Physical feedback population labels and native evidence inputs shared by reporting."""
import csv, json
from pathlib import Path
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
DIST=ROOT/'verification_FW'/'disturbances'
BASE={'RF7':82000.,'CF1':8.2e-9,'RF4':1000.,'RF5':1000.,'CF2':470e-12}

def read(path):
    with path.open(encoding='utf-8-sig') as file:return list(csv.DictReader(file))

def evidence():
    f=DIST/'corrective_population'/'parameters.json'
    return json.loads(f.read_text(encoding='utf-8-sig')) if f.is_file() else None

def label(role):
    values=BASE.copy()
    if role=='rejected':values.update(RF7=68000,CF1=4.7e-9)
    if role=='corrective':
        config=evidence()
        if config is None:raise ValueError('Corrective parts are not selected')
        for item in config['parts'].values():values[item['board_ref']]=float(item['candidate_SI'])
    name={'baseline':'Baseline','rejected':'Rejected trial','corrective':'Corrective'}[role]
    return (f"{name} · RF7 {values['RF7']/1e3:g} kΩ, CF1 {values['CF1']*1e9:g} nF, "
            f"RF4/RF5 {values['RF4']:g}/{values['RF5']:g} Ω, CF2 {values['CF2']*1e12:g} pF")

def datasets():
    sources=[('baseline','nominal',DIST/'nominal_load_removal_and_return.csv'),
             ('baseline','adverse',DIST/'upper_reference/results/settled_upper_reference_load_removal_and_return.csv'),
             ('rejected',None,DIST/'compensation_candidate/results/rejected_60V_sensitivity.csv')]
    if evidence():sources.append(('corrective',None,DIST/'corrective_population/results/candidate_load_summary.csv'))
    return sources

def ac_evidence(role):
    if role in ('baseline','rejected'):
        rf7=82 if role=='baseline' else 68
        rows=[r for r in read(HERE/'candidate_loops.csv') if r['family']=='nominal' and float(r['RF7_kohm'])==rf7]
        if role=='baseline':
            folder='R82_C8.2_R1000_C470'
            boundsfile=HERE/'phase_band'/(folder+'_all')/'bounds.csv'
            if not boundsfile.is_file():boundsfile=HERE/'phase_band'/(folder+'_directed')/'bounds.csv'
        else:
            folder='R68_C4.7_R1000_C470';boundsfile=HERE/'phase_band'/(folder+'_all')/'bounds.csv'
            if not boundsfile.is_file():boundsfile=HERE/'phase_band'/(folder+'_directed')/'bounds.csv'
    else:
        config=evidence() or {};paths=config.get('report_AC',{})
        if not paths.get('nominal_loops') or not paths.get('bounds'):return {},{}
        source=ROOT/paths['nominal_loops'];boundsfile=ROOT/paths['bounds']
        if not source.is_file():return {},{}
        rows=[r for r in read(source) if r.get('family','nominal')=='nominal']
    nominal={int(r.get('line_V',r.get('input_V'))):r for r in rows}
    env={}
    if boundsfile.is_file():
        for r in read(boundsfile):env[(int(r['input_V']),r['endpoint'])]=float(r['phase_margin_deg'])
    return nominal,env
