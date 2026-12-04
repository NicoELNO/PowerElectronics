"""Shared source authentication and first-order state reconstruction."""
import hashlib,io,json
from pathlib import Path
import numpy as np
from scipy.signal import lfilter


def read_observation(src,name):
    meta=json.loads((src/"manifest.json").read_text())
    for filename,digest in meta["files"].items():
        if hashlib.sha256((src/filename).read_bytes()).hexdigest()!=digest:
            raise ValueError(f"Changed input {filename}")
    with np.load(src/"waveforms.npz",allow_pickle=False) as archive:
        content=archive[name].tobytes()
    if hashlib.sha256(content).hexdigest()!=meta["raw_"+name+"_dat_sha256"]:
        raise ValueError("Archived waveform differs from original export")
    return np.loadtxt(io.BytesIO(content))


def first_order(t, signal, tau, initial):
    """Uniform-grid exact response of an RC to a piecewise-linear voltage."""
    h=(t[1]-t[0])/tau
    alpha=np.exp(-h)
    q=-np.expm1(-h)
    b1=h/2-h*h/6+h*h*h/24 if h<.0001 else 1-q/h
    return lfilter([b1,q-b1],[1,-alpha],signal,zi=[initial-b1*signal[0]])[0]
