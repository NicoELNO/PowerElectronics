"""Read and verify the optical/capacitance scenario copied into these decks."""
from pathlib import Path
import json
from math import isclose

root = Path(__file__).resolve().parent
corner = json.loads((root / 'catalogue_endpoint.json').read_text())
assert corner['optical_curve'] == 'Fixed device, 0 C'
assert int(corner['case_index']) == 20 and int(corner['oscillator_Hz']) == 196000
assert float(corner['load_A']) == 1.5 and float(corner['input_V']) == 40

for sign in ('plus','minus'):
    source = (root / f'matched_{sign}' / 'case.cir').read_text()
    stamps = {terms[0].lower():terms for line in source.splitlines() if (terms:=line.split())}
    for key, value in {'Rf1':37620., 'Rf2':10100., 'Rf4':1000*float(corner['RF4_ratio']),
            'Rcommand':1000*float(corner['RF5_ratio']), 'Rcomp':28700*float(corner['RF7_ratio']),
            'Cf1':11e-9*float(corner['CF1_ratio']), 'Cf2':1e-12*float(corner['CF2_pF']),
            'Lmag':675.22e-6,'Rload_corner':8.,'Rcmdadd1':732.5096,'Ccmdadd1':11.25e-6,
            'Rcmdadd2':473.3327,'Ccmdadd2':53.55e-9,'Rfilter':100.,'Cfilter':820e-12}.items():
        string = stamps[key.lower()][3].lower()
        for suffix,scale in [('meg',1e6),('n',1e-9),('p',1e-12),('u',1e-6)]:
            if string.endswith(suffix):
                observed = float(string[:-len(suffix)])*scale
                break
        else:
            observed=float(string)
        if not isclose(value, observed, rel_tol=1e-10):
            raise ValueError(f'{key}: expected {value}, got {observed}')
    if float(stamps['eamp'][-1])!=1 or '2.47559016393297' not in source:
        raise ValueError('Command scale or sensed-current weight changed')
print('Matched deck component stamps agree with archived corner 20.')
