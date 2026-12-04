"""Repeat the 50 V, 5 A signed switching check using the two released time-domain decks."""
import argparse
import csv
from pathlib import Path
import shutil
import subprocess
import tempfile
import numpy as np

ROOT = Path(__file__).resolve().parent


def run_pair(directory):
    for sign in ('plus', 'minus'):
        folder = directory / sign
        shutil.copytree(ROOT / 'switched' / sign, folder)
        subprocess.run(['ngspice','-b','-o','run.log','case.cir'], cwd=folder,
                       stdout=subprocess.DEVNULL, check=True)


def score(directory):
    with (ROOT / 'switched_response.csv').open() as stream:
        frequencies = np.array([float(row['f_Hz']) for row in csv.DictReader(stream)])
    start, stop, dt = .0075, .0125, .25e-6
    time = start + np.arange(round((stop-start)/dt))*dt
    taps = (2/len(time))*np.exp(-2j*np.pi*frequencies[:,None]*time)
    response = []
    for sign in ('plus', 'minus'):
        wave = np.loadtxt(directory / sign / 'uniform.dat')
        if wave[0,0] >= .00251 or wave[-1,0] < stop-3e-7 or np.max(wave[:,4]) >= 1:
            raise ValueError(f'{sign} trace incomplete or latch high')
        response.append([taps @ np.interp(time,wave[:,0],wave[:,c]) for c in (1,2)])
    returned, drive = (np.array(response[0])-np.array(response[1]))/2
    if np.max(np.abs(np.abs(drive-returned)/.003-1)) >= .015:
        raise ValueError('Measured per-tone injection differs from 3 mV')
    ratio = -returned/drive
    db = 20*np.log10(abs(ratio)); deg=np.rad2deg(np.unwrap(np.angle(ratio)))
    crossings=np.flatnonzero((db[:-1]>=0)&(db[1:]<0))
    if len(crossings)!=1:
        raise ValueError('Expected exactly one downward crossing')
    i = crossings[0]; weight=-db[i]/(db[i+1]-db[i])
    fc = frequencies[i]*(frequencies[i+1]/frequencies[i])**weight
    pm = 180+deg[i]+weight*(deg[i+1]-deg[i])
    print(f'50 V switched check: {fc:.2f} Hz, {pm:.3f} deg')
    return zip(frequencies, db, deg)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--from-runs', type=Path, help='Read existing plus/minus uniform.dat from this folder')
    parser.add_argument('--out', type=Path, default=Path('replay_switched.csv'))
    args=parser.parse_args()
    with tempfile.TemporaryDirectory() as work:
        directory = args.from_runs or Path(work)
        if args.from_runs is None:
            run_pair(directory)
        with args.out.open('w', newline='') as stream:
            rows=csv.writer(stream);rows.writerow(['f_Hz','loop_dB','phase_deg']);rows.writerows(score(directory))


if __name__ == '__main__':
    main()
