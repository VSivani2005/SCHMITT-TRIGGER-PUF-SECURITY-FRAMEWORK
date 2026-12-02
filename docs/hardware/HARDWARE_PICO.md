> Copied from the hardware-oriented v3 project. Paths in this file: `fpga/` = `hardware_ready/fpga/`, `firmware/rp2040/` = `hardware_ready/rp2040/`, `firmware/common/` = `embedded/common/`, `host/pufkit` = `pufkit/`.

# Hardware — Raspberry Pi Pico (RP2040) platform (24 inputs)

Why a microcontroller: the base paper claims the PUF works on microcontrollers
but measures only FPGAs. A Pico also lets you (a) switch the Schmitt
hysteresis off in software (ablation), (b) sweep the supply safely, and
(c) cheaply build a population of devices for uniqueness / min-entropy.

## 1. Parts

| Qty | Item | Notes |
|---|---|---|
| 5 (min. 3, ideally 10) | Raspberry Pi Pico (RP2040) | identical boards, same batch if possible; one per "device" |
| 1 per board | R = 22 kΩ 1 % metal film | measure each with a DMM |
| 1 per board + 2 spare | C = 1 nF C0G; plus 4.7 nF and 10 nF C0G for the RC sweep | measure with an LCR meter |
| 1 per board | half-size perfboard or breadboard + pin headers | |
| 1 | adjustable bench supply 0–5 V, current limit | supply sweep; set the limit to 100 mA |
| 1 | DMM | read the actual 3V3 at the board, not the supply set-point |
| — | fridge / incubator / hot plate + thermocouple | temperature points; the RP2040 die sensor is logged automatically |

## 2. Wiring

```
 GP22 (pin 29) ──[R 22k]──┐
                          ●── Vx bus ── GP0 GP1 … GP21, GP26, GP27   (24 inputs)
                          │
                       [C 1n]
                          │
                         GND (pin 3, 8, 13, 18, 23, 28, 33 or 38)
```

| PUF index | GPIO | Pico pin | | PUF index | GPIO | Pico pin |
|---|---|---|---|---|---|---|
| 0 | GP0 | 1 | | 12 | GP12 | 16 |
| 1 | GP1 | 2 | | 13 | GP13 | 17 |
| 2 | GP2 | 4 | | 14 | GP14 | 19 |
| 3 | GP3 | 5 | | 15 | GP15 | 20 |
| 4 | GP4 | 6 | | 16 | GP16 | 21 |
| 5 | GP5 | 7 | | 17 | GP17 | 22 |
| 6 | GP6 | 9 | | 18 | GP18 | 24 |
| 7 | GP7 | 10 | | 19 | GP19 | 25 |
| 8 | GP8 | 11 | | 20 | GP20 | 26 |
| 9 | GP9 | 12 | | 21 | GP21 | 27 |
| 10 | GP10 | 14 | | 22 | GP26 | 31 |
| 11 | GP11 | 15 | | 23 | GP27 | 32 |

PIN_OUT = **GP22 (pin 29)**. GP28 (pin 34) is spare. The PUF uses no other pins:
the host link is USB, which is why UART stdio is disabled in the firmware
(UART0 would otherwise take GP0/GP1).

The firmware disables the pads' default pull-downs. If you ever port this to
other code, remember that 24 enabled pull-downs (~50 kΩ each) in parallel on Vx
make ~2 kΩ to ground, and the node can then never reach V_IH.

## 3. Firmware

```
git clone https://github.com/raspberrypi/pico-sdk && git -C pico-sdk submodule update --init
export PICO_SDK_PATH=$PWD/pico-sdk
cmake -S firmware/rp2040 -B build_pico -DPICO_BOARD=pico && cmake --build build_pico -j
```
Hold BOOTSEL, plug the Pico in, and copy `build_pico/puf_rp2040.uf2` to the
RPI-RP2 drive. The board then shows up as a USB serial port (`/dev/ttyACM0`, or
COMx on Windows). Check it with `python -m pufkit ping --port /dev/ttyACM0`, which
should report `MCU ... N_PINS=24, tick 8000 ps`.

Built here with Pico SDK 2.1.1 and arm-none-eabi-gcc 13.2: 32.7 KB flash and
5.7 KB RAM in total; the key generator alone is 2.66 KB flash plus 774 B RAM.

## 4. Supply sweep (N2)

The Pico's 3V3 rail comes from an on-board SMPS. To drive the RP2040 supply
yourself:
1. Tie **3V3_EN (pin 37) to GND**. This disables the on-board SMPS.
2. Feed **3V3 (pin 36)** from the bench supply (current limit 100 mA), with
   supply GND connected to Pico GND.
3. Keep USB connected for data. Its 5 V only feeds VBUS/VSYS, and the SMPS that
   would use it is now off.
4. Measure the actual voltage at pin 36 with the DMM and pass it as `--vdd`.

Check this against the current Pico datasheet ("Powering Pico" section) for
your board revision before connecting anything.

Range: **3.0–3.6 V**. The RP2040 I/O works from 1.62 to 3.63 V, but the USB PHY
(fed from the same 3V3 on the Pico) needs about 3.0–3.6 V, so going lower loses
the USB link. For a wider sweep you'd need a USB isolator plus separate
supplies. That is out of scope; mention it as a limitation.

The die-temperature conversion uses the actual VDD, because the ADC reference
is the 3V3 rail. The tool does this automatically from `--vdd`.

## 5. RC sweep (N1)

Swap C between 1, 4.7 and 10 nF (socketed). Pass the measured values with `--c`.
At 10 nF the period is ~50 µs. That is fine: the firmware timeout is 200 ms per
period.

## 6. Ablation (N1)

```
python -m pufkit acquire --port /dev/ttyACM0 --board P1 --schmitt off -o P1_schmitt_off.npz
```
With hysteresis disabled, the oscillator should collapse to loop-delay speed
(tens of ns) or chatter. That is direct evidence that the PUF's long period and
entropy need the Schmitt trigger. The FPGA can't do this experiment: it has no
hysteresis switch.
