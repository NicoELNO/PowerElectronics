"""Native observer on the supplied 1.20 ohm overload event."""
def instrument(deck,group):
    if group!='overload':
        return deck
    probe='set wr_singlescale\nwrdata fw_fault_native.dat v(shuntamps) i(vprobe) v(guarded) v(mem)\n'
    anchor='quit\n.endc'
    if anchor not in deck:
        raise ValueError('Missing ngspice control terminator')
    return deck.replace(anchor,probe+anchor)
