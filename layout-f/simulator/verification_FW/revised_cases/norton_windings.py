"""Algebraically eliminate the six linear winding elements in the native FW8 model.

The candidate retains Rsu and Rsl exactly and has no transformer state of its own.
Lleak, Lmag, windings' shunt capacitance, both rectifiers and the snubber stay in
the calling deck.  This reformulation is intended for a numerical fallback.
"""
import argparse
import hashlib
import json
import math
import re
import subprocess
from pathlib import Path

import numpy as np


PORTS = {
    "Eupper": ("su", "s0", "p", "b"),
    "Elower": ("s0", "sl", "p", "b"),
    "Fref1": ("p", "b", "Eupper"),
    "Fref2": ("p", "b", "Elower"),
    "Rsu": ("su", "s1"),
    "Rsl": ("sl", "s2"),
}


def norton_windings(deck):
    """Return a new ngspice deck and a machine-readable winding certificate."""
    lines = deck.splitlines()
    values, locations = {}, {}
    for label, ports in PORTS.items():
        hits = [(i, s.split()) for i, s in enumerate(lines) if s.split()[:1] == [label]]
        if len(hits) != 1 or tuple(hits[0][1][1:-1]) != ports:
            raise ValueError(f"Unexpected {label} topology: {hits}")
        locations[label], tokens = hits[0]
        values[label] = float(tokens[-1])
    n, ru, rl = (values[k] for k in ("Eupper", "Rsu", "Rsl"))
    if not (n > 0 and ru > 0 and rl > 0 and values["Elower"] == n
            and values["Fref1"] == values["Fref2"] == -n):
        raise ValueError(f"Inconsistent linear winding parameters: {values}")
    winding_lines = set(locations.values())
    for i, line in enumerate(lines):
        if i not in winding_lines and not line.lstrip().startswith("*"):
            if re.search(r"\b(?:su|sl|eupper|elower|rsu|rsl)\b", line, re.I):
                raise ValueError(f"Observable or unexpected internal winding attachment on line {i+1}: {line}")

    # iu points su -> s1 and il points s2 -> sl. Their reflected sum is n*(iu+il).
    replacements = [
        "* Exact port-equivalent winding stamps; n=Ns/Np for each half winding.",
        f"RfwWindingU s1 s0 {ru:.17g}",
        f"GfwWindingU s0 s1 p b {n/ru:.17g}",
        f"RfwWindingL s2 s0 {rl:.17g}",
        f"GfwWindingL s2 s0 p b {n/rl:.17g}",
        f"GfwFromUpper p b s0 s1 {n/ru:.17g}",
        f"GfwFromLower p b s2 s0 {n/rl:.17g}",
    ]
    referred_g = n*n*(1/ru + 1/rl)
    if match := re.search(r"^\.options?\s+.*?\brshunt\s*=\s*([^\s]+)", deck, re.I | re.M):
        shunt = float(match[1])
        if shunt <= 0 or not math.isfinite(shunt):
            raise ValueError("Unexpected global node shunt")
        # Two removed internal nodes originally had the global node-to-ground shunt.
        referred_g += 2*n*n/shunt
        replacements.append(f"RfwWindingNodeShunts s0 0 {shunt/2:.17g}")
    replacements.append(f"RfwWindingReflected p b {1/referred_g:.17g}")
    output = []
    for i, line in enumerate(lines):
        if i == locations["Eupper"]:
            output.extend(replacements)
        if i not in winding_lines:
            output.append(line)
    return "\n".join(output)+"\n", {"ratio_Ns_Np": n, "upper_ohm": ru, "lower_ohm": rl,
                                 "original": [lines[i] for i in sorted(winding_lines)],
                                 "equivalent": replacements}


def certificate(original, out, ngspice):
    """Challenge the same three-port fixture with both polarities and unequal secondary currents."""
    native = original.read_text()
    _, meta = norton_windings(native)
    out.mkdir(parents=True, exist_ok=True)
    stimulus = (
        "Vb b 0 0.1\nVct s0 0 0.23\n"
        "Vp p b PWL(0 -38.8 1u -38.8 1.08u 38.8 3u 38.8 3.08u 0 5u 0 5.08u -38.8 7u -38.8)\n"
        "V1 s1 s0 PWL(0 -13.84 1u -13.84 1.08u 13.79 3u 13.82 3.08u .01 5u .03 5.08u -13.9 7u -13.83)\n"
        "V2 s2 s0 PWL(0 13.79 1u 13.81 1.08u -13.85 3u -13.90 3.08u -.03 5u .005 5.08u 13.80 7u 13.90)\n"
    )
    circuit = ("FW8 winding algebra replay\n" + stimulus + "\n".join(meta["original"]) +
               "\n.options rshunt=1e12 reltol=1e-8 abstol=1e-12\n"
               ".tran 1n 7u 0 1n\n.control\nset numdgt=16\nrun\n"
               "linearize i(Vp) i(V1) i(V2) i(Vct)\nset wr_singlescale\n"
               "wrdata port_currents.dat i(Vp) i(V1) i(V2) i(Vct)\nquit\n.endc\n.end\n")
    arrays = []
    for mode, source in [("native", circuit), ("norton", norton_windings(circuit)[0])]:
        run = out/mode
        run.mkdir(exist_ok=True)
        (run/"case.cir").write_text(source)
        subprocess.run([str(ngspice.resolve()), "-b", "-o", "case.log", "case.cir"],
                       cwd=run, check=True, stdout=subprocess.DEVNULL)
        arrays.append(np.loadtxt(run/"port_currents.dat"))
    a,b = arrays
    if a.shape != b.shape or not np.array_equal(a[:,0], b[:,0]) or abs(a[-1,0]-7e-6) > 1e-15:
        raise RuntimeError("Two fixture waveforms do not reach the same complete measurement grid")
    delta = np.max(np.abs(a[:,1:]-b[:,1:]), axis=0)
    report = {**meta, "scope":"Linear three-port winding substitution tested in isolation",
              "origin_deck_sha256":hashlib.sha256(original.read_bytes()).hexdigest(),
              "fixture_samples":len(a), "last_time_s":float(a[-1,0]),
              "port_names":["primary","upper","lower","center_tap_to_ground"],
              "peak_fixture_current_A":np.abs(a[:,1:]).max(axis=0).tolist(),
              "peak_current_difference_A":delta.tolist(), "agreement_at_100_nA":bool(np.max(delta) < 1e-7)}
    (out/"equivalence.json").write_text(json.dumps(report,indent=2)+"\n")
    if not report["agreement_at_100_nA"]:
        raise RuntimeError(f"Port agreement failed: {delta}")
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", type=Path, required=True, help="Native unsimplified transformer deck")
    p.add_argument("--out", type=Path, required=True, help="New directory for the two winding fixtures")
    p.add_argument("--ngspice", type=Path, required=True)
    args = p.parse_args()
    print(json.dumps(certificate(args.source,args.out,args.ngspice),indent=2))
