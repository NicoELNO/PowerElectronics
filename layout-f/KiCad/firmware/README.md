# Input interlock firmware

US1 is a Microchip ATtiny84A-SSU in SOIC-14. Program `interlock.hex` over JISP1. The HEX contains application flash only. JISP1 follows the 6-pin AVR ISP pattern, with MISO, VCC, SCK, MOSI, RESET and GND on pins 1–6. Use one target supply. Keep the bridge inhibited with a shunt on JCAL1 and a current-limited auxiliary supply while programming. US3 asserts RESET when VIN_RAW is low. An ISP tool must be able to enter programming with RESET held low, for example by following the power-on serial-programming sequence. Verify the fuse and flash readback before powering the bridge.

| Fuse | Value | Function |
|---|---|---|
| Low | 0x62 | Internal 8 MHz RC with CKDIV8, nominal 1 MHz core |
| High | 0xDC | 4.3 V brownout, SPI programming and external RESET enabled |
| Extended | 0xFF | Default self-programming option |

Build with avr-gcc 7.3.0 and avr-libc. Check the device signature is ATtiny84A before writing fuses. An ISP clock of 125 kHz or lower is suitable at the 1 MHz default clock.

```sh
avr-gcc -std=c11 -Os -mmcu=attiny84a -DF_CPU=1000000UL -Wall -Wextra -o interlock.elf interlock.c
avr-objcopy -O ihex -R .eeprom interlock.elf interlock.hex
```

BUS_READY is accessible at TPB3. A missing or reset MCU leaves all three command outputs low. A 30 ms watchdog returns stalled firmware to reset. JCAL1 grounds BUS_READY through a removable link, and RS8 limits current from the MCU output. To trim the primary trip, fit JCAL1, remove the JTR1 shunt and inject at JTR1 pin 2. Restore JTR1 for operation.

## Sequence tests

The host fixture includes `interlock.c` directly and executes the same state transitions as the AVR build. Run it with a C11 compiler from this folder.

```sh
cc -O2 -std=c11 sequence_test.c -lm -o sequence_test
./sequence_test > precharge_cases.csv
```

The committed CSV contains 108 runs. Each case uses one of three input voltages, one of two resistor tolerances, one of two bus-capacitance tolerances and one of the nine sequences below. The bus is stepped every 5 µs and the state machine samples every 1 ms. The model uses a 30 mV reverse-block forward drop, 68 mΩ fitted bypass resistance, 6 ms switch settling, a 1.028 kΩ proof load, 120 µA idle bank demand and a 0.52 V upper clamp approximation. Cases 0–7 apply 1.55 A after release. Case 8 removes the bypass during idle operation. The source model is ideal and the optical switch has no mechanical bounce.

| Scenario | Excitation and expected result |
|---:|---|
| 0 | Simultaneous cold plug. Reach BUS_READY after both proof steps. |
| 1 | Bypass stays open. Closed-path proof inhibits PWM. |
| 2 | AUX first, raw input arrives at 40 ms. Re-arm normally. |
| 3 | Raw input first, AUX arrives at 40 ms. Re-arm normally. |
| 4 | Start charged, then interrupt raw input for 10 ms. Requalify on return. |
| 5 | Bypass welded from power-on. The open-path test latches out. Initial current depends on the source and wiring. |
| 6 | Reconnect to a bank initially at 60 V. Lower-line cases remain inhibited during the 2 s window. Equal-line operation qualifies normally. |
| 7 | Interrupt AUX for 18 ms with raw input retained. Re-run qualification. |
| 8 | Force the bypass open at 260 ms at idle. The active witness test trips. |

For Layout F, capture the UB2 input nodes VIN_RAW and FILTER_PA, bridge VIN, J1 current, BP5V, both bypass VGS, K_CMD, RESET_N, SS, both bridge gate commands and the first HB–HS pulse. The host fixture in this folder represents the released E input path. Routed Layout F precharge results are in the F simulation package. The firmware model exercises the precharge decision logic. The bench captures establish real reset timing, analogue thresholds and transient stress.



