"""Verify J7's suggested current-limit set point against US1's AUX ADC window."""
from concurrent.futures import ThreadPoolExecutor
from itertools import product
from run import config, setup, spice, csvout


def main():
    args = config()
    params, _ = setup(args)
    original = args.work / "cases/j7_powerup/limited_delayed_20ms_0.25ohm_13.65V/case.cir"
    seed = original.read_text(encoding="ascii")
    if params["board_sha256"] not in seed or "min(.200" not in seed:
        raise ValueError("The routed J7 ramp fixture must be generated first.")

    def run(test):
        source_limit, port_cap_uf, rail = test
        tag = f"limit_{source_limit:g}mA_{port_cap_uf:g}uF_{rail:g}V"
        dest = args.work / "cases/j7_practical" / tag
        dest.mkdir(exist_ok=True, parents=True)
        deck = seed.replace("limited_delayed_20ms_0.25ohm_13.65V", tag)
        deck = deck.replace("0.02 13.65", f"0.02 {rail}")
        deck = deck.replace("min(.200,", f"min({source_limit/1000:.14g},")
        deck = deck.replace("Cext port 0 10p", f"Cext port 0 {port_cap_uf:g}u IC=0" if port_cap_uf else "Cext port 0 10p IC=0")
        # A discharged 100 uF external reservoir can delay first qualification
        # beyond 45 ms at the 190 mA setting. Allow at least 24 ms afterwards.
        end = 0.100 if port_cap_uf else 0.065
        deck = deck.replace("0.0295", f"{end - 0.0005:.7g}").replace("0.03", f"{end:g}")
        if f".tran 1u {end:g} " not in deck:
            raise ValueError("Unexpected J7 transient horizon")
        # US1 pin 1 is +5V, pin 11 is the 39k/10k AUX divider. ADC conversion
        # thresholds follow the exact integer bounds of firmware/interlock.c.
        markers = (
            "* US1 AUX ADC. Current-budget draw already includes the divider.\n"
            "Badc acode 0 V=1023*v(j7)/(4.9*max(.1,v(out5)))\n"
            "Bqual qual 0 V=(v(out5)>4.75 && v(bp5)>4.75 && v(acode)>=479.5 && v(acode)<610.5 ? 5 : 0)\n"
        )
        deck = deck.replace(".options", markers + ".options", 1)
        deck = deck.replace(".control", ".save v(acode) v(qual)\n.control", 1)
        deck = deck.replace("quit\n.endc", (
            "meas tran first_qualified_s when v(qual)=2.5 rise=1\n"
            f"meas tran last24_min_qual_V min v(qual) from={end - 0.024:.7g} to={end:g}\n"
            f"meas tran final_aux_ADC find v(acode) at={end:g}\n"
            f"meas tran final_mcu_V find v(out5) at={end:g}\nquit\n.endc"))
        (dest / "case.cir").write_text(deck, encoding="ascii")
        m = spice(args, dest, ["max_j7_a", "first_qualified_s", "last24_min_qual_v",
                               "final_aux_adc", "final_mcu_v", "duration_s", "settled_j7_a"])
        return dict(case=tag, source_limit_mA=source_limit, initial_external_reservoir_uF=port_cap_uf,
                    initial_reservoir_V=0.0, rail_setting_V=rail, source_ramp_ms=20,
                    connector_peak_mA=m["max_j7_a"] * 1000, over_200p01mA_us=m["duration_s"] * 1e6,
                    final_J7_V=m["final_j7_v"], final_MCU_V=m["final_mcu_v"], final_BP5_V=m["final_bp5_v"],
                    final_aux_ADC_count=round(m["final_aux_adc"]), first_qualified_ms=m["first_qualified_s"] * 1000,
                    continuous_final_24ms_qualified=int(m["last24_min_qual_v"] > 4.5),
                    settled_current_mA=m["settled_j7_a"] * 1000)

    tests = product((190.0, 199.5), (0.0, 100.0), (12.35, 13.0, 13.65))
    with ThreadPoolExecutor(min(args.workers, 2)) as pool:
        results = list(pool.map(run, tests))
    csvout(args.out / "j7_practical_source.csv", results)
    print("Completed", len(results), "current-limited, preconnected J7 power-up cases.")


if __name__ == "__main__":
    main()
