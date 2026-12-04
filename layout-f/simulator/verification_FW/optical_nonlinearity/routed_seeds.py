"""Verify that replacement switched fixtures actually contain the supplied PCB's extracted branches."""
import hashlib
import json
import math
import re
from pathlib import Path

from device_model import value


def verify(deck, params):
    p=json.loads(Path(params).read_text(encoding="utf-8-sig"))
    h=p["board_sha256"]
    if h.lower() not in deck.lower():
        raise ValueError(f"Exact board SHA {h} missing from native fixture")
    checks=(("Lfwroute",p["connector_loop_nh"]*1e-9),
            ("Lr_bypass",p["bypass_loop_nh"]*1e-9),("Lcatch_pcb",p["catch_loop_nh"]*1e-9))
    for ref,expected in checks:
        m=re.search(r"^"+ref+r"\s+\S+\s+\S+\s+(\S+)",deck,re.M|re.I)
        if not m or not math.isclose(value(m[1]),expected,rel_tol=1e-7,abs_tol=1e-16):
            raise ValueError(f"Native {ref} does not match extracted {expected:g} H")
    return h


def path_for(root, suite, line):
    return Path(root)/suite/str(line)/"case.cir"
