> Copied from the hardware-oriented v3 project. Paths in this file: `fpga/` = `hardware_ready/fpga/`, `firmware/rp2040/` = `hardware_ready/rp2040/`, `firmware/common/` = `embedded/common/`, `host/pufkit` = `pufkit/`.

# Hardware — Basys 3 FPGA platform (30 inputs)

## 1. What you need

| Qty | Item | Notes |
|---|---|---|
| 1 | Digilent **Basys 3** (XC7A35T-1CPG236C) | Same board and FPGA as the paper |
| 1 | Micro-USB data cable | Programming (JTAG) and UART on the same cable |
| 1 | **R = 22 kΩ**, 1 % metal film | Paper value (Sec. III) |
| 1 | **C = 1 nF**, C0G/NP0 ceramic | Paper value. C0G so C doesn't drift with temperature and get mixed up with the threshold drift you're measuring |
| 2 | Perfboards + 2×6 right-angle male headers (2.54 mm), or Pmod prototype boards | The paper's Fig. 2 uses two perfboards: one on JXADC+JC (left edge), one on JA+JB (right edge) |
| ~35 | Short solid wires | Keep the Vx bus short and compact |
| 1 | Bridge wire | Joins the Vx bus of the two perfboards (the orange wire in Fig. 2) |
| — | Multimeter with continuity mode | Mandatory before power-up |
| — | Optional: oscilloscope | Probe Vx and PIN_OUT; Vx should be a sawtooth between ~V_IL and ~V_IH, PIN_OUT a square wave of ~5–6 µs |
| — | Temperature: climatic chamber (paper: 5–65 °C, 7 points), or a cheaper incubator/oven + fridge with a thermocouple logged next to the board | Only for the reliability experiment |
| — | Ideally 3–5 Basys 3 boards | Only for uniqueness and H_min (inter-device metrics). Everything else needs one board |

Software: Vivado (free ML Standard/WebPACK edition, Artix-7), Python ≥ 3.9 with
`pip install -r host/requirements.txt`, optionally Icarus Verilog ≥ 11 for simulation.

## 2. Pin map (identical to `constraints/basys3_puf.xdc`)

Pmod header pin numbering (looking at the connector): **top row 1 2 3 4 5(GND) 6(VCC)**,
**bottom row 7 8 9 10 11(GND) 12(VCC)**. The silkscreen marks pin 1.

| PIN_in,i | Header pin | FPGA pin | | PIN_in,i | Header pin | FPGA pin |
|---|---|---|---|---|---|---|
| 0 | JA1 | J1 | | 15 | JB10 | C16 |
| 1 | JA2 | L2 | | 16 | JC1 | K17 |
| 2 | JA3 | J2 | | 17 | JC2 | M18 |
| 3 | JA4 | G2 | | 18 | JC3 | N17 |
| 4 | JA7 | H1 | | 19 | JC4 | P18 |
| 5 | JA8 | K2 | | 20 | JC7 | L17 |
| 6 | JA9 | H2 | | 21 | JC8 | M19 |
| 7 | JA10 | G3 | | 22 | JC9 | P17 |
| 8 | JB1 | A14 | | 23 | JC10 | R18 |
| 9 | JB2 | A16 | | 24 | JXADC1 | J3 |
| 10 | JB3 | B15 | | 25 | JXADC2 | L3 |
| 11 | JB4 | B16 | | 26 | JXADC3 | M2 |
| 12 | JB7 | A15 | | 27 | JXADC4 | N2 |
| 13 | JB8 | A17 | | 28 | JXADC7 | K3 |
| 14 | JB9 | C15 | | 29 | JXADC8 | M3 |

| Signal | Header pin | FPGA pin |
|---|---|---|
| **PIN_OUT** | **JXADC9** | M1 |
| spare (leave open) | JXADC10 | N1 |
| GND for C | any pin 5 or 11 (e.g. JXADC5) | — |

The Basys 3 brings exactly 32 general I/O out to its four headers, so 30 inputs +
PIN_OUT + 1 spare is the only way to get N = 30 on this board. It is also what
the paper's Fig. 2 shows: perfboards on all four headers.

## 3. Circuit (Fig. 1 / Fig. 3 of the paper)

```
            JXADC9 (PIN_OUT) ──[ R 22 kΩ ]──┐
                                            │
                                    Vx bus ─●──┬──────────────┬─────────── ... ──┐
                                            │  │              │                  │
                               C 1 nF ─────┤  JA1 (in 0)    JA2 (in 1)  ...   JXADC8 (in 29)
                                            │
                                    GND (pin 5/11)
```

All 30 input pins and one end of R form **one** electrical node, Vx. Nothing else
touches Vx.

## 4. Assembly, step by step

1. **Left perfboard (JXADC + JC):** solder the 2×6 headers so the board plugs into
   JXADC (upper left) and JC (lower left). Run a bus wire along it. Connect to the bus:
   JC1–4, JC7–10 (8 pins) and JXADC1–4, JXADC7, JXADC8 (6 pins).
   Solder **R** from JXADC9 to the bus and **C** from the bus to JXADC5 or JXADC11 (GND).
   Leave JXADC10 unconnected.
2. **Right perfboard (JA + JB):** headers into JA and JB; bus wire; connect JA1–4,
   JA7–10, JB1–4, JB7–10 (16 pins).
3. **Bridge wire** between the two buses (the orange wire in Fig. 2).
4. **Do not** connect any pin 5, 6, 11 or 12 to the bus. Pin 6/12 is 3.3 V: tying it
   to Vx pins the node at VDD and nothing oscillates. Pin 5/11 is GND: same, at 0 V.

## 5. Checks before power-up (board unplugged)

| Check | Expected |
|---|---|
| Continuity: each of the 30 input pins ↔ bus | beep, all 30 |
| Continuity: JXADC9 ↔ bus | **no** beep (R is in between); resistance ≈ 22 kΩ |
| Bus ↔ GND | no short (≫ 1 MΩ after C charges up) |
| Bus ↔ 3.3 V (pin 6) | no short |
| Resistance JXADC9 ↔ GND | ≈ 22 kΩ + open (≫ 1 MΩ) |

## 6. Power-up and bring-up order

1. Build and program the bitstream (`fpga/scripts/build.tcl`, `fpga/scripts/program.tcl`).
2. LEDs: LD8 on (clock locked), LD15 blinking (design running). **LD9 glowing dimly** means
   PIN_OUT is oscillating (on channel 0). If LD9 is fully on or fully off, the loop isn't
   oscillating; go straight to `conntest`.
3. `python -m pufkit ping --port <COM>`: the link works.
4. `python -m pufkit conntest --port <COM>`: all 30 pins must read "ok".
5. `python -m pufkit diag --port <COM>`: every pin oscillates, period around 5–6 µs.

`docs/ANALYSIS.md` explains how to read failures at each step.

## 7. Extra steps for the v3 experiments

* **RC sweep (N1):** repeat the acquisition with C = 1 nF, 4.7 nF and 10 nF (C0G).
  Solder C on a 2-pin socket so you can swap it without touching the 30 wires.
  Measure R and each C with an LCR meter and pass the measured values
  (`--r`, `--c`): the threshold inversion depends on them.
* **Die temperature:** every acquisition now logs the XADC die temperature
  automatically (`die_temp_c` in the file).
* **Supply sweep:** don't do it on the Basys 3 (the I/O banks are fed by on-board
  regulators; modifying them can damage the board). The supply experiment is run
  on the Pico (`HARDWARE_PICO.md`).
