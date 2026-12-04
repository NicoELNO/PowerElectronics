"""Generate the settled-J2 small-signal model of the independent secondary overvoltage assist."""
import argparse
from pathlib import Path


def render(rseries, coss_pF, j_ref, offset_mV, r_off, lower=False):
    # REF bias and input current, divider loading and 100 nF local bypass are included.
    # The independent reference is in regulation at these operating points. Cold POR and
    # switching transients use the startup/time-domain models. Qoff is represented by its
    # bounded residual conductance and capacitance; for overload use the nonlinear deck.
    upper=f"""* Upper window: LT1634AI-2.5, TLV1811, BSS123LT1G
Vauxref aux_ref 0 {j_ref:.12g}
Rauxbias out aux_ref 47k
Raux_top out aux_h 38632
Raux_down aux_h 0 10k
Raux_hyst aux_drv aux_h 9.09meg
Caux_bypass out 0 100n
IauxIq out 0 7.5u
Baux_logic aux_op 0 V=v(out)*(.5+.5*tanh((v(aux_h)-v(aux_ref)+{offset_mV*1e-3:.12g})/.00025))
Raux_drv aux_op aux_drv 100
Raux_gate aux_drv aux_gate 1k
Raux_offgate aux_gate 0 100k
Caux_gs aux_gate 0 25p
Caux_gd aux_gate aux_d {coss_pF*.35:.8g}p
Caux_ds aux_d 0 {coss_pF*.65:.8g}p
Raux_limit fbk aux_d {rseries:.12g}
Baux_channel aux_d 0 I=v(aux_d)*({1/r_off:.12g}+(.5+.5*tanh((v(aux_gate)-2.1)/.065))/6)
"""
    if lower:
        # Conservative off-state loading of the optional switch across the LED/shunt.
        upper+=f"""Raux_lo_in out aux_l 37500
Raux_lo_down aux_l 0 10000
Raux_lo_off leda fbk {r_off:.12g}
Caux_lo_off leda fbk {coss_pF:.8g}p
"""
    return upper


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--series-ohm",type=float,required=True)
    p.add_argument("--coss-pf",type=float,default=25)
    p.add_argument("--ref-v",type=float,default=2.500)
    p.add_argument("--offset-mv",type=float,default=0)
    p.add_argument("--roff",type=float,default=1e9)
    p.add_argument("--lower",action="store_true")
    a=p.parse_args()
    a.out.parent.mkdir(parents=True,exist_ok=True)
    a.out.write_text(render(a.series_ohm,a.coss_pf,a.ref_v,a.offset_mv,a.roff,a.lower))
