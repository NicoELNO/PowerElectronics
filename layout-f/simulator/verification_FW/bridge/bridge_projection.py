"""Project the two bulk-fed conduction diagonals onto the E, F and FW matrices."""
import argparse
import csv
import json
from pathlib import Path

import numpy as np

from stress import matrix

PATHS = {
    'Q1 and Q4': ['V1', 'X1', 'A1', 'B4', 'X4', 'S4', 'G1'],
    'Q3 and Q2': ['V3', 'X3', 'B3', 'A2', 'X2', 'S2', 'G1'],
}

def project(directory):
    keys, inductance, resistance = matrix(directory)
    paths = {}
    for label, ports in PATHS.items():
        ids = [keys.index(port) for port in ports]
        sub = np.ix_(ids, ids)
        paths[label] = {'hot_mohm': float(resistance[sub].sum()*1.3144),
                        'nH': float(inductance[sub].sum())}
    return paths

def compare(directory, extraction, mesh):
    coarse = mesh == 'dc_mesh'
    sources = {
        'E': directory / ('released_E_dc_mesh' if coarse else 'released_E_edge_mesh'),
        'F': directory / ('baseline_F_dc' if coarse else 'baseline_F_edge'),
        'FW': directory / mesh,
    }
    results = {rev: project(folder) for rev, folder in sources.items()}
    hashes = {rev: json.loads((folder/'manifest.json').read_text())['board_sha256']
              for rev, folder in sources.items()}
    routed = json.loads(extraction.read_text(encoding='utf-8'))
    assert hashes['FW'] == routed['board_sha256']
    if coarse:
        def worst(rev, key):
            return max(case[key] for case in results[rev].values())
        routed['bridge_delta'] = {
            'R_ohm': (worst('FW','hot_mohm')-worst('E','hot_mohm'))*1e-3,
            'L_H': (worst('FW','nH')-worst('E','nH'))*1e-9,
        }
        extraction.write_text(json.dumps(routed,indent=2),encoding='utf-8')
    with (directory/(mesh+'_comparison.csv')).open('w',newline='',encoding='utf-8') as file:
        writer=csv.writer(file)
        writer.writerow(['revision','board_sha256','diagonal','loop_inductance_nH','loop_resistance_mohm_at_100C'])
        for rev, paths in results.items():
            for name, row in paths.items():
                writer.writerow([rev,hashes[rev],name,row['nH'],row['hot_mohm']])
    print(json.dumps(results,indent=2))

if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('routed',type=Path)
    parser.add_argument('--mesh',choices=('dc_mesh','edge_mesh'),default='dc_mesh')
    args=parser.parse_args()
    compare(Path(__file__).resolve().parent,args.routed,args.mesh)
