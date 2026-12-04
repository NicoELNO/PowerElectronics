"""Score paired signed multitone fast-loop returns. Run from any working directory."""
import argparse
import csv
import json
import re
from pathlib import Path
import numpy as np

FREQUENCIES = np.array([1000, 1400, 1600, 1800, 2000, 2200, 2400, 2600, 2800, 3200, 4000])
WINDOWS = [(2.5, 7.5), (7.5, 12.5), (12.5, 17.5), (7.5, 17.5)]
DEFAULT = Path(__file__).resolve().parent


def zero_db_crossings(frequencies, gain_db, phase_deg):
    edges = np.flatnonzero((gain_db[:-1] >= 0) & (gain_db[1:] < 0))
    answer = []
    for i in edges:
        w = -gain_db[i] / (gain_db[i+1] - gain_db[i])
        fc = frequencies[i] * (frequencies[i+1] / frequencies[i]) ** w
        phase = (1-w)*phase_deg[i] + w*phase_deg[i+1]
        answer.append({'Hz': float(fc), 'phase_margin_deg': float(180+phase)})
    return answer


def score_pair(root, first, second, amplitude, rows, frequencies, windows, stop_ms):
    waves = {}
    for sign in (first, second):
        log = (root / sign / 'run.log').read_text()
        end = re.search(r'^end_time\s*=\s*([0-9.eE+\-]+)', log, re.M)
        if 'aborted' in log.lower() or end is None or abs(float(end[1])*1000-stop_ms)>1e-6:
            raise ValueError(f'{sign} simulation did not reach {stop_ms} ms')
        waves[sign] = np.loadtxt(root / sign / 'uniform.dat')
    stats = []
    for start_ms, end_ms in windows:
        start, end = start_ms/1000, end_ms/1000
        dt = .25e-6
        grid = start + np.arange(round((end-start)/dt))*dt
        taps = np.exp(-2j*np.pi*frequencies[:,None]*grid) * (2/len(grid))
        responses = []
        dc = {}
        for name, wave in waves.items():
            if wave[0,0] > start+1e-8 or wave[-1,0] < end-.26e-6:
                raise ValueError(f'{name} does not cover window: {wave[0,0]} to {wave[-1,0]}')
            responses.append(np.array([taps @ np.interp(grid, wave[:,0], wave[:,i]) for i in (1,2)]))
            w = wave[(wave[:,0] >= start) & (wave[:,0] < end)]
            if np.max(w[:,4]) >= 1.0 or np.min(w[:,7]) <= 0:
                raise ValueError(f'{name} hit protection or left continuous conduction in the measurement window')
            dc[name] = {'vcommand_mean_V': w[:,1].mean(), 'J2_mean_V': w[:,3].mean(),
                        'J2_load_A': w[:,3].mean()/8, 'latch_max_V': w[:,4].max(),
                        'LED_mean_mA': 1e3*w[:,6].mean(), 'choke_mean_A': w[:,7].mean(),
                        'choke_range_A': [w[:,7].min(), w[:,7].max()],
                        'gate_combined_fraction': np.mean(np.maximum(w[:,8],w[:,9]) > 2.5),
                        'J1_mean_V': w[:,10].mean()}
        returned, drive = (responses[0]-responses[1])/2
        injection_error = float(np.max(np.abs(np.abs(drive-returned)/amplitude-1)))
        if injection_error > .015:
            raise ValueError(f'{first} {start_ms}-{end_ms} ms injection error {injection_error}')
        ratio = -returned/drive
        gain_db = 20*np.log10(abs(ratio))
        phase_deg = np.rad2deg(np.unwrap(np.angle(ratio)))
        if phase_deg[0]>0:
            phase_deg-=360
        cs = zero_db_crossings(frequencies, gain_db, phase_deg)
        stats.append({'window_ms':[start_ms,end_ms], 'crossings': cs, 'max_injection_error_fraction': injection_error, 'dc':dc})
        print(first, start_ms, end_ms, cs, 'injection discrepancy', f'{100*injection_error:.4f} %', flush=True)
        rows.extend(zip([first]*len(frequencies), [start_ms]*len(frequencies), [end_ms]*len(frequencies), frequencies, gain_db, phase_deg))
    return stats


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=DEFAULT)
    parser.add_argument('--pairs', choices=['both','original','sensitivity','short','matched'], default='both')
    args=parser.parse_args()
    summary={}; rows=[]
    for name,first,second,amplitude in [('original','plus','minus',.002),('sensitivity','plus_half','minus_half',.001)]:
        if args.pairs in ['both',name]:
            summary[name]=score_pair(args.root,first,second,amplitude,rows,FREQUENCIES,WINDOWS,17.5)
    six_tones=np.array([1000,1500,2000,2500,3000,3500])
    if args.pairs=='short':
        summary['short']=score_pair(args.root,'short_plus','short_norton_minus',.002,rows,six_tones,[(1.0,3.0),(1.5,3.5),(2.0,4.0),(2.1,4.1)],4.1)
    if args.pairs=='matched':
        summary['matched']=score_pair(args.root,'matched_plus','matched_minus',.002,rows,six_tones,[(1.5,3.5),(2.1,4.1),(4.1,6.1),(2.1,6.1)],6.1)
    suffix='' if args.pairs=='both' else '_'+args.pairs
    (args.root / ('summary'+suffix+'.json')).write_text(json.dumps(summary,indent=2,default=float)+'\n')
    with (args.root / ('switched_corner_response'+suffix+'.csv')).open('w',newline='') as stream:
        writer=csv.writer(stream); writer.writerow(['pair','start_ms','end_ms','frequency_Hz','loop_dB','phase_deg']); writer.writerows(rows)


if __name__=='__main__':
    main()
