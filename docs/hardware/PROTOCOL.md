> Copied from the hardware-oriented v3 project. Paths in this file: `fpga/` = `hardware_ready/fpga/`, `firmware/rp2040/` = `hardware_ready/rp2040/`, `firmware/common/` = `embedded/common/`, `host/pufkit` = `pufkit/`.

# Host protocol v3 (identical on FPGA and Pico)

FPGA: Basys 3 USB-UART, 115200 8N1. Pico: USB CDC (the baud setting is ignored).
Send one command and wait for the complete reply. Multi-byte values are big-endian.
Times are in device ticks: 10 ns on the FPGA, 1 system clock (8 ns at 125 MHz)
on the Pico. INFO reports the tick. `0xFFFFFF` means timeout or invalid pin.

| Cmd | Args | Reply | Platform | Notes |
|---|---|---|---|---|
| `0x0A` | pin | period (3 B) | both | **the base paper's command (decimal 10)** |
| `0x01` | — | `A5`, N, FW (3 B) | both | FW bit 7 = MCU; low bits = protocol version (3) |
| `0x02` | — | tick in ps (4 B) | both | FPGA 10000, Pico 8000 at 125 MHz |
| `0x0B` | — | N × period (3N B) | both | sweep, single-period measurements |
| `0x0C` | pin | t_H (3 B), period (3 B) | both | |
| `0x0E` | — | N × (t_H, period) (6N B) | both | sweep with high times, used by `acquire` |
| `0x0D` | — | conn_hi (4 B), conn_lo (4 B) | both | wiring test: PIN_OUT forced high, then low |
| `0x11` | — | raw temperature (2 B) | both | FPGA XADC: T = raw·503.975/4096 − 273.15; Pico: V = raw·VDD/4096, T = 27 − (V − 0.706)/0.001721 |
| `0x10` | 0/1 | `0x10` | Pico | Schmitt hysteresis off/on on all PUF inputs |
| `0x20` | len, bytes | `0x20` / `0xEE` | Pico | load helper data (≤ 255 B) |
| `0x21` | avg_lo, avg_hi | status, fp[8], n_err, µs (4 B) | Pico | on-device key reconstruction; status 0 ok, 1 ECC fail, 2 tag fail, 3 bad helper, 4 measurement timeout |
| `0x22` | — | µs (4 B) | Pico | compute-only time of the last `0x21` |

Measurement semantics: one measurement is one steady-state period, from a rising
edge of PIN_OUT to the next one.
- **FPGA:** the oscillator runs all the time, as in the paper's Fig. 5.
- **Pico:** the PIO restarts on the selected channel and discards two periods
  before measuring. t_H = 2·nx + 4 and t_L = 2·ny + 3 cycles; the cycle-accurate
  model of `relax.pio` matches the PIN_OUT waveform exactly.
