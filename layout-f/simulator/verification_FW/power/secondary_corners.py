"""Replay the two physical secondary rectifiers with the ST device card from the detailed deck."""
import argparse
import csv
import hashlib
import re
import shutil
import subprocess
from pathlib import Path


def build_and_run(parent, root, ngspice, refine_only=False, guard_only=False,settings=None,board_sha256=None):
    baseline = (parent / 'case.cir').read_text(encoding='latin1')
    assert re.search(r'^\.MODEL STPS10M120SF D', baseline, re.I | re.M)
    rows = []
    if refine_only or guard_only:
        with (root/'secondary_sensitivity.csv').open() as f:
            rows=[dict(r,maxstep_ns=r.get('maxstep_ns') or 3,transformer_fixture=r.get('transformer_fixture') or 'nominal')
                  for r in csv.DictReader(f) if (not refine_only or not r.get('maxstep_ns') or float(r['maxstep_ns'])==3)
                  and r.get('transformer_fixture')!='guarded']
    if refine_only:tests=[(100,5,1.5,False)]
    elif guard_only: tests=[(100,5,1.5,True)]
    else:tests=[(27,5,3,False),(100,5,3,False),(100,10,3,False),(100,5,1.5,False),(100,5,1.5,True)]
    if settings is not None:
        tests=settings
    for temp, lead_nh, maxstep, guard in tests:
        label=f'60V_{temp}C_{lead_nh}nH'+('_fine' if maxstep!=3 else '')+('_guarded_T1' if guard else '')
        case = root / 'secondary_cases' / label
        case.mkdir(parents=True, exist_ok=True)
        for inc in re.findall(r'(?im)^\.include\s+"?([^"\s]+)', baseline):
            shutil.copyfile(parent / inc, case / inc)
        for config in ('.spiceinit', 'spice.rc'):
            if (parent/config).is_file():
                shutil.copyfile(parent/config,case/config)
        text=baseline.split('.control')[0]
        assert re.search(r'(?im)^Dguardcatch\s+\S+\s+fw_lcon_pad1\s+',text)
        assert re.search(r'(?im)^Rfw_manufacturer_core fw_lcon_pad1 j1protected 1082',text)
        if maxstep!=3:
            text,n=re.subn(r'(?im)^\.tran 5n 800u 500u 3n uic',f'.tran {maxstep:g}n 800u 500u {maxstep:g}n uic',text)
            assert n==1
        if guard:
            # Mirror the supplied guarded transformer corner: 1.5 vs 1.0 µH of T1 leakage plus the same routed bridge.
            text,n=re.subn(r'(?im)^(Lleak pl p )([.\de+\-]+)',lambda m:m[1]+f'{float(m[2])+.5e-6:.14g}',text);assert n==1
            text,n=re.subn(r'(?im)^Cpri p b 1e-10',r'Cpri p b 300p',text);assert n==1
        for diode in (1, 2):
            text, n = re.subn(rf'(?im)^Brect{diode} [^\n]+', f'Dsecondary{diode} da{diode} x STPS10M120SF TEMP={temp}', text)
            assert n == 1
            text, n = re.subn(rf'(?im)^Cd{diode} da{diode} x 350p\s*\n', '', text)
            assert n == 1
            text, n = re.subn(rf'(?im)^LsPath{diode} (\w+) (\w+) 5n', rf'LsPath{diode} \1 \2 {lead_nh}n', text)
            assert n == 1
        measures = ['let we_winding=v(fw_lcon_pad1)-v(j1protected)',
                    'meas tran winding_vrms RMS we_winding from=700u to=800u']
        for diode in (1, 2):
            measures.extend([f'let rev{diode}=v(x)-v(da{diode})',
                             f'let pd{diode}=-rev{diode}*i(vd{diode})',
                             f'meas tran d{diode}_pk MAX rev{diode} from=700u to=800u',
                             f'meas tran d{diode}_loss AVG pd{diode} from=700u to=800u'])
        for i in range(1,5):
            measures.extend([f'let q{i}die=v(ftd{i})-v(fts{i})',f'meas tran q{i}die_max max q{i}die from=700u to=800u',
                             f'let q{i}lead=v(q{i}d)-v(sc{i})',f'meas tran q{i}lead_max max q{i}lead from=700u to=800u'])
        measures.extend(['meas tran ilavg AVG i(lout) from=700u to=800u',
                         'meas tran voutavg AVG v(out) from=700u to=800u',
                         'let tstop=time[length(time)-1]', 'print tstop'])
        text += ".save "+" ".join(f"v({n}{i})" for i in range(1,5) for n in ("ftd","fts","sc"))+" "+" ".join(f"v(q{i}d)" for i in range(1,5))+"\n"
        text += '.save i(vd1) i(vd2) v(fw_lcon_pad1) v(j1protected)\n.control\nset numdgt=12\nrun\n' + '\n'.join(measures) + '\nquit\n.endc\n.end\n'
        (case / 'case.cir').write_text(text, encoding='latin1')
        subprocess.run([ngspice,'-b','-o','run.log','case.cir'],cwd=case,check=True,stdout=subprocess.DEVNULL)
        log=(case/'run.log').read_text(errors='replace')
        def metric(name):
            return float(re.search(rf'(?m)^{name}\s*=\s*([+\-.\deE]+)',log)[1])
        assert metric('tstop') >= 799.99e-6
        rows.append(dict(input_V=60, diode_temperature_C=temp, half_secondary_path_nH=lead_nh, maxstep_ns=maxstep,transformer_fixture='guarded' if guard else 'nominal',
                         D1_reverse_V=metric('d1_pk'),D2_reverse_V=metric('d2_pk'),
                         D1_W=metric('d1_loss'),D2_W=metric('d2_loss'),Iout_mean_A=metric('ilavg'),
                         J2_mean_V=metric('voutavg'),WE_winding_Vrms=metric('winding_vrms'),
                         operating_Rp_1082_loss_screen_W=metric('winding_vrms')**2/1082,
                         source_deck_sha256=hashlib.sha256((parent/'case.cir').read_bytes()).hexdigest(),
                         **{f'Q{i}_{name}_V':metric(f'q{i}{name}_max') for i in range(1,5) for name in ('die','lead')}))
        if board_sha256:
            if board_sha256 not in text:raise ValueError("Secondary deck belongs to a different PCB")
            rows[-1]['board_sha256']=board_sha256
        with (root/'secondary_sensitivity.csv').open('w',newline='') as f:
            w=csv.DictWriter(f,fieldnames=rows[0]);w.writeheader();w.writerows(rows)
        print(case.name,rows[-1],flush=True)


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--power60',required=True,type=Path)
    parser.add_argument('--out',type=Path,default=Path(__file__).resolve().parent)
    parser.add_argument('--ngspice',default='ngspice')
    parser.add_argument('--refine-only',action='store_true',help='append the 1.5 ns witness after the three regular cases')
    parser.add_argument('--guard-only',action='store_true',help='append the supplied guarded primary leakage/capacitance witness')
    args=parser.parse_args()
    build_and_run(args.power60.resolve(),args.out.resolve(),str(Path(shutil.which(args.ngspice) or args.ngspice).resolve()),args.refine_only,args.guard_only)
