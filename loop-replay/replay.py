"""Run the nominal fast and combined AC injections at 40, 50 and 60 V."""
import argparse
import bisect
import cmath
import csv
import math
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent


def run_ac(line_dir, deck, run_dir):
    run_dir.mkdir(parents=True, exist_ok=True)
    for name in (deck, '.spiceinit', 'spice.rc', 'TL431_vendor.lib'):
        shutil.copyfile(line_dir / name, run_dir / name)
    subprocess.run(['ngspice', '-b', '-o', 'run.log', deck], cwd=run_dir,
                   stdout=subprocess.DEVNULL, check=True)
    with (run_dir / 'response.dat').open() as stream:
        response = [list(map(float, s.split())) for s in stream if s.strip()]
    if len(response) != 1995 or response[0][0] > .201 or response[-1][0] < 99998:
        raise ValueError(f'Incomplete AC response in {run_dir}')
    return [(hz, complex(re, im)) for hz, re, im in response]


def polar(z):
    return 20 * math.log10(abs(z)), math.degrees(cmath.phase(z))


def crossing(samples):
    result = []
    for (f1, v1), (f2, v2) in zip(samples, samples[1:]):
        g1, p1 = polar(v1)
        g2, p2 = polar(v2)
        if g1 >= 0 > g2:
            part = g1 / (g1 - g2)
            result.append((f1 * (f2/f1)**part, 180+p1+part*math.remainder(p2-p1,360)))
    if len(result) != 1:
        raise ValueError(f'Found {len(result)} downward unity crossings; inspect the response')
    return result[0]


def compare_points(reference, fast, slow):
    hz = [f for f, _ in fast]
    errors = []
    for row in reference:
        f = float(row['Hz'])
        j = min(len(hz)-1, bisect.bisect_left(hz, f))
        j = min((j, max(0,j-1)), key=lambda k: abs(hz[k]-f))
        if abs(hz[j] - f) > 1e-8 * f:
            raise ValueError('Saved point does not lie on the AC sweep grid')
        for name, response in [('fast', fast), ('slow', slow)]:
            gain, phase = polar(response[j][1]); angle = math.remainder(phase-float(row[name+'_deg']), 360)
            errors.append((abs(gain-float(row[name+'_dB'])), abs(angle)))
    return max(g for g, _ in errors), max(p for _, p in errors)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=Path('replay_curves.csv'))
    args = parser.parse_args()
    with (ROOT / 'native_bode.csv').open() as stream:
        reference = [r for r in csv.DictReader(stream) if r['family']=='nominal' and r['optical_specimen']=='Fixed device, 25 C']
    result = []
    with tempfile.TemporaryDirectory() as work:
        for v in (40, 50, 60):
            folder = ROOT / f'{v}V'
            fast = run_ac(folder, 'case.cir', Path(work)/str(v)/'fast')
            both = run_ac(folder, 'combined.cir', Path(work)/str(v)/'both')
            if [f for f,_ in fast] != [f for f,_ in both]:
                raise ValueError('Fast and combined injections used different frequencies')
            slow = [(f,(zb-zf)/(1+zf)) for (f,zf), (_,zb) in zip(fast,both)]
            ref = [r for r in reference if int(r['input_V'])==v]
            err_g, err_p = compare_points(ref, fast, slow)
            ffast,pfast=crossing(fast); fslow,pslow=crossing(slow)
            print(f'{v} V   fast {ffast:.3f} Hz, {pfast:.3f} deg   precision {fslow:.4f} Hz, {pslow:.3f} deg')
            print(f'  {len(ref)} plotted frequencies checked: maximum difference {err_g:.5g} dB, {err_p:.5g} deg')
            for (f,zf),(_,zs) in zip(fast,slow):
                result.append((v, f, *polar(zf), *polar(zs)))
    with args.out.open('w', newline='') as stream:
        out=csv.writer(stream);out.writerow(['input_V','Hz','fast_dB','fast_deg','slow_dB','slow_deg']);out.writerows(result)


if __name__ == '__main__':
    main()
