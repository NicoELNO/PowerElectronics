"""Read accepted native ngspice ASCII timesteps, including complete rows from a live file."""
import re
from pathlib import Path
import time
import numpy as np


def header(path):
    with Path(path).open("rb") as f:
        lines = []
        while True:
            line = f.readline(4096)
            if line.strip() == b"Values:":
                break
            if not line:
                raise ValueError("Missing ASCII native raw header")
            lines.append(line)
        offset = f.tell()
    data = b"".join(lines)
    names = [name.decode().lower() for name in re.findall(rb"^\s*\d+\t([^\t\s]+)\t", data, re.M)]
    declared = int(re.search(rb"No\. Points:\s*(\d+)", data)[1])
    assert len(names) == int(re.search(rb"No\. Variables:\s*(\d+)", data)[1])
    return offset, names, declared


def iter_native(path, *, limit_bytes=None, follow_log=None):
    path = Path(path)
    offset, names, _ = header(path)
    width = len(names) + 1
    available = min(limit_bytes or path.stat().st_size, path.stat().st_size)
    with path.open("rb") as f:
        f.seek(offset)
        keep = b""
        count = 0
        last_t = -np.inf
        while f.tell() < available or keep or follow_log:
            if follow_log:
                available = path.stat().st_size
                if f.tell() >= available:
                    log = Path(follow_log).read_text(encoding="latin1")
                    if "Total elapsed time (seconds)" in log:
                        follow_log = None
                        available = path.stat().st_size
                    else:
                        time.sleep(.5)
                        continue
            raw = f.read(min(12 * 1024**2, available - f.tell()))
            body = keep + raw
            if raw:
                marker = body.rfind(b"\t\t")
                split = body.rfind(b"\n", 0, marker) + 1
                keep = body[split:]
                body = body[:split]
            else:
                keep = b""
                if not body.endswith(b"\n"):
                    body = body[:body.rfind(b"\n") + 1]
                if len(body.split()) < width:
                    break
            if not body:
                continue
            vals = np.fromstring(body, sep=" ", dtype=np.float64)
            if len(vals) % width:
                raise ValueError("Damaged native record")
            frame = vals.reshape(-1, width)
            if (frame[0, 0] != count or frame[-1, 0] != count + len(frame) - 1
                    or np.any(np.diff(frame[:, 0]) != 1) or frame[0, 1] < last_t
                    or (np.diff(frame[:, 1]) < 0).any() or not np.isfinite(frame).all()):
                raise ValueError("Invalid native adaptive sequence")
            count += len(frame)
            last_t = frame[-1, 1]
            yield frame[:, 1:]


def tail_time(path):
    path = Path(path)
    offset, names, _ = header(path)
    size = path.stat().st_size
    with path.open("rb") as f:
        f.seek(max(offset, size - 32768))
        lines = f.read(32768)
    starts = list(re.finditer(rb"(?:^|\n)(\d+)\t\t([0-9.eE+\-]+)[\r\n]", lines))
    for row in reversed(starts):
        complete = lines[row.start():].strip().split()
        if len(complete) >= len(names) + 1:
            return int(row[1]), float(row[2])
    raise ValueError("No complete native sample")


def small_window(path, begin, end):
    """Seek to a native interval without parsing the entire growing raw file."""
    path = Path(path)
    header_offset, names, _ = header(path)
    size = path.stat().st_size
    pattern = re.compile(rb"\n(\d+)\t\t([0-9.eE+\-]+)[\r\n]")
    with path.open("rb") as f:
        def bracket(target):
            low, high = header_offset, size
            while high - low > 65536:
                mid = (low + high) // 2
                f.seek(mid)
                found = pattern.search(f.read(4096))
                if found is None:
                    high = mid
                    continue
                if float(found[2]) < target:
                    low = mid
                else:
                    high = mid
            return low, high
        low = bracket(begin)[0]
        high = min(size, bracket(end)[1] + 2048)
        f.seek(low)
        body = f.read(high-low)
    marks = list(pattern.finditer(body, max(0, len(body) - 8192)))
    left = pattern.search(body)
    if not marks or not left:
        return names, np.empty((0, len(names)))
    piece = body[left.start()+1:marks[-1].start()+1]
    vals = np.fromstring(piece, sep=" ", dtype=float).reshape(-1, len(names)+1)
    return names, vals[(vals[:, 1] >= begin) & (vals[:, 1] <= end), 1:]
