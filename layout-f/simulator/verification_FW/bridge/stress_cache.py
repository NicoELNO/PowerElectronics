"""Bind a completed native bridge replay to its executable inputs, ngspice and output evidence."""
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
import time


def digest(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda:stream.read(2**20),b''):h.update(block)
    return h.hexdigest()


def publish(path,data):
    if path.is_file() and path.read_bytes()==data:return
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as handle:
        handle.write(data);tmp=Path(handle.name)
    try:os.replace(tmp,path)
    finally:tmp.unlink(missing_ok=True)


@contextmanager
def case_lock(folder):
    with (folder/'stress_replay.lock').open('a+b') as handle:
        if os.name=='nt':
            import msvcrt
            if handle.tell()==0:handle.write(b'0');handle.flush()
            handle.seek(0)
            while True:
                try:msvcrt.locking(handle.fileno(),msvcrt.LK_NBLCK,1);break
                except OSError as exc:
                    if exc.winerror not in (33,36) and exc.errno not in (13,36):raise
                    time.sleep(.5)
        else:
            import fcntl
            fcntl.flock(handle,fcntl.LOCK_EX)
        try:yield
        finally:
            if os.name=='nt':handle.seek(0);msvcrt.locking(handle.fileno(),msvcrt.LK_UNLCK,1)
            else:fcntl.flock(handle,fcntl.LOCK_UN)


def execution_programs(ngspice):
    exe=Path(ngspice).resolve();here=Path(__file__).parent
    files=[exe,*sorted(exe.parent.glob('*.dll')),here/'stress.py',here/'stress_cache.py',here/'recovery_edges.py']
    return {f.name:digest(f) for f in files}


def case_inputs(seed):
    folder=seed.parent
    dependencies={seed.name:digest(seed)}
    def scan(data):
        for line in data.splitlines():
            m=re.match(rb'^\s*\.(?:inc|include|lib)\s+("[^"]+"|\S+)',line,flags=re.I)
            if not m:continue
            name=m[1].strip(b'"').decode('latin1');src=folder/name
            if name in dependencies:continue
            dependencies[name]=digest(src);scan(src.read_bytes())
    scan(seed.read_bytes())
    for key in ('spice.rc','.spiceinit'):
        if (folder/key).is_file():dependencies[key]=digest(folder/key)
    return dependencies


def observations(folder,row):
    mode=row[5].split('/')[-1];applied={'original':'case.cir','gear':'retry_gear.cir','klu':'retry_klu.cir'}[mode]
    names=[applied,mode+'.log','stress_result.json','waveform.csv','recovery_edges.csv']
    return {name:digest(folder/name) for name in names}


def reuse(folder,inputs,tools):
    try:
        receipt=json.loads((folder/'replay_receipt.json').read_bytes())
        if receipt['input_sha256']!=inputs or receipt['tool_sha256']!=tools:return None
        row=json.loads((folder/'stress_result.json').read_bytes())
        if (len(row)!=19 or row[4]!='complete' or row[6]<5.6499e-6 or
                row[3]!=receipt['board_sha256'] or row[6]!=receipt['end_s']):return None
        if observations(folder,row)!=receipt['output_sha256']:return None
        return row
    except (OSError,ValueError,TypeError,KeyError,IndexError):return None


def certify(folder,row,inputs,tools):
    if row[4]!='complete' or row[6]<5.6499e-6:return
    receipt={'board_sha256':row[3],'end_s':row[6],'source_solver_attempts':row[5],'input_sha256':inputs,
             'tool_sha256':tools,'output_sha256':observations(folder,row)}
    publish(folder/'replay_receipt.json',json.dumps(receipt,indent=2).encode('utf-8'))
