"""pufkit -- measurement, paper-metric and novelty analyses for GPIO
Schmitt-trigger PUFs (base: Grossi et al., IEEE Access 13, 2025).

Platforms
  fpga : Digilent Basys 3, 30 inputs, 10 ns tick   (fpga/ in this project)
  mcu  : Raspberry Pi Pico (RP2040), 24 inputs, 8 ns tick (firmware/rp2040/)
All analysis is done in nanoseconds so the two platforms are comparable.
Run:  python -m pufkit --help
"""

FPGA_LABELS = (
    [f"JA{n}" for n in (1, 2, 3, 4, 7, 8, 9, 10)] +
    [f"JB{n}" for n in (1, 2, 3, 4, 7, 8, 9, 10)] +
    [f"JC{n}" for n in (1, 2, 3, 4, 7, 8, 9, 10)] +
    [f"JXADC{n}" for n in (1, 2, 3, 4, 7, 8)]
)
MCU_GPIO = list(range(0, 22)) + [26, 27]
MCU_LABELS = [f"GP{g}" for g in MCU_GPIO]

# physical grouping used by the spatial analysis
FPGA_GROUPS = ["JA"] * 8 + ["JB"] * 8 + ["JC"] * 8 + ["JXADC"] * 6
MCU_GROUPS = ["GP0-7"] * 8 + ["GP8-15"] * 8 + ["GP16-21"] * 6 + ["GP26-27"] * 2


def labels_for(platform, n):
    lab = MCU_LABELS if platform == "mcu" else FPGA_LABELS
    return list(lab[:n]) + [f"pin{i}" for i in range(len(lab), n)]


def groups_for(platform, n):
    g = MCU_GROUPS if platform == "mcu" else FPGA_GROUPS
    return list(g[:n]) + ["other"] * max(0, n - len(g))
