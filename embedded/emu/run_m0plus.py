"""Emulated Cortex-M0+ cost of on-device key reconstruction.

Builds embedded/common/pufkey.c for cortex-m0plus (-Os), executes it in the
Unicorn CPU emulator on real helper data and twin measurements, checks that
the emulated result equals the Python reference bit for bit, and reports:
  * flash / RAM footprint (arm-none-eabi-size, -fstack-usage)
  * executed instruction count (exact, from the emulator)
  * estimated cycles with the Cortex-M0+ timing model (ARM DDI 0484C, Table
    "Cortex-M0+ instruction timings"): 1 cycle ALU; 2 cycles load/store;
    branch taken 2 (B<cond>/B), BL 3, BX/BLX 2 (+ refill); PUSH/POP/LDM/STM
    1 + number of registers; POP with PC +2; MULS 1 (RP2040 single-cycle
    multiplier). Zero-wait-state memory assumed (RP2040 SRAM; XIP flash with
    cache misses would add cycles) -> a lower bound for code in flash.
"""
import os
import shutil
import struct
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
COMMON = os.path.join(ROOT, "embedded", "common")
BUILD = os.path.join(HERE, "build")
BASE = 0x20000000
STOP = 0x10000000


def build(defines=()):
    """defines: extra preprocessor symbols, e.g. ("PUFKEY_UNIFORM_FAIL",) for the
    hardened variant; each variant gets its own build folder."""
    BUILD = os.path.join(HERE, "build" + "".join("_" + d.lower() for d in defines))
    os.makedirs(BUILD, exist_ok=True)
    cc = "arm-none-eabi-gcc"
    if not shutil.which(cc):
        raise RuntimeError("arm-none-eabi-gcc not found (apt install gcc-arm-none-eabi)")
    elf = os.path.join(BUILD, "pufkey_m0p.elf")
    flags = ["-mcpu=cortex-m0plus", "-mthumb", "-Os", "-std=c99", "-ffreestanding", "-nostdlib",
             "-fno-builtin", "-Wall", "-Wextra", "-fstack-usage", "-I", COMMON] + ["-D" + d for d in defines]
    subprocess.check_call([cc] + flags + ["-T", os.path.join(HERE, "m0plus.ld"),
                           os.path.join(COMMON, "pufkey.c"), os.path.join(HERE, "entry.c"),
                           "-o", elf, "-lgcc"], cwd=BUILD)
    subprocess.check_call(["arm-none-eabi-objcopy", "-O", "binary", elf, elf + ".bin"])
    syms = {}
    for line in subprocess.check_output(["arm-none-eabi-nm", elf], text=True).splitlines():
        parts = line.split()
        if len(parts) == 3:
            syms[parts[2]] = int(parts[0], 16)
    # library-only footprint (what the firmware adds)
    obj = os.path.join(BUILD, "pufkey.o")
    subprocess.check_call([cc] + flags + ["-c", os.path.join(COMMON, "pufkey.c"), "-o", obj], cwd=BUILD)
    size = subprocess.check_output(["arm-none-eabi-size", obj], text=True).splitlines()[1].split()
    stack = {}
    for f in os.listdir(BUILD):
        if f.endswith(".su"):
            for line in open(os.path.join(BUILD, f)):
                name, n, _ = line.rsplit("\t", 2) if "\t" in line else (line, "0", "")
                stack[name.split(":")[-1]] = int(n)
    return elf, syms, dict(text=int(size[0]), data=int(size[1]), bss=int(size[2]), stack=stack)


class M0Plus:
    def __init__(self, elf, syms):
        from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_MODE_MCLASS, UC_HOOK_CODE
        from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB, CS_MODE_MCLASS
        self.uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
        self.cs = Cs(CS_ARCH_ARM, CS_MODE_THUMB | CS_MODE_MCLASS)
        self.cs.detail = False
        img = open(elf + ".bin", "rb").read()
        self.uc.mem_map(BASE, 0x80000)
        self.uc.mem_write(BASE, img)
        self.uc.mem_map(STOP, 0x1000)
        self.syms = syms
        self.scratch = BASE + 0x40000                  # args + buffers
        self.cache = {}
        self.uc.hook_add(UC_HOOK_CODE, self._hook)

    def _cycles_of(self, addr, size):
        key = addr
        if key not in self.cache:
            code = bytes(self.uc.mem_read(addr, size))
            ins = next(self.cs.disasm(code, addr), None)
            m = ins.mnemonic if ins else "?"
            op = ins.op_str if ins else ""
            self.cache[key] = (m, op)
        return self.cache[key]

    def _hook(self, uc, addr, size, _):
        if self.prev is not None:
            m, op, paddr, psize = self.prev
            taken = addr != paddr + psize
            self.cycles += self._cost(m, op, taken)
        m, op = self._cycles_of(addr, size)
        self.prev = (m, op, addr, size)
        self.instr += 1

    @staticmethod
    def _cost(m, op, taken):
        m = m.split(".")[0]
        nregs = op.count(",") + 1 if "{" in op else 0
        if m in ("ldr", "ldrb", "ldrh", "ldrsb", "ldrsh", "str", "strb", "strh"):
            return 2
        if m in ("push", "stm", "stmia", "ldm", "ldmia"):
            return 1 + nregs
        if m == "pop":
            return 1 + nregs + (2 if "pc" in op else 0)
        if m == "bl":
            return 3
        if m in ("bx", "blx"):
            return 3
        if m.startswith("b") and m not in ("bic", "bics"):
            return 2 if taken else 1
        if m in ("mov", "movs", "add", "adds") and "pc" in op.split(",")[0]:
            return 3
        return 1

    def set_nvm(self, header=None, anchor=None):
        """Device NVM for the PUFKEY_HEADER_POLICY / PUFKEY_ANCHOR builds."""
        if header is not None:
            self.uc.mem_write(self.syms["pufkey_nvm_header"], bytes(header[:10]))
        if anchor is not None:
            self.uc.mem_write(self.syms["pufkey_nvm_anchor"], bytes(anchor[:16]))

    def run(self, helper, sum_h, sum_l, n):
        from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC
        uc, s = self.uc, self.scratch
        hp, shp, slp, ap = s + 0x1000, s + 0x1400, s + 0x1500, s
        uc.mem_write(hp, bytes(helper))
        uc.mem_write(shp, struct.pack(f"<{n}I", *[int(x) for x in sum_h]))
        uc.mem_write(slp, struct.pack(f"<{n}I", *[int(x) for x in sum_l]))
        uc.mem_write(ap, struct.pack("<IIIIi", hp, len(helper), shp, slp, n) + bytes(48))
        uc.reg_write(UC_ARM_REG_SP, BASE + 0x7FFF0)
        uc.reg_write(UC_ARM_REG_LR, STOP | 1)
        uc.reg_write(UC_ARM_REG_R0, ap)
        self.instr, self.cycles, self.prev = 0, 0, None
        uc.emu_start(self.syms["emu_entry"] | 1, STOP, count=50_000_000)
        if self.prev is not None:
            self.cycles += self._cost(self.prev[0], self.prev[1], True)
        out = bytes(uc.mem_read(ap + 20, 48))
        key, fp = out[:32], out[32:40]
        ne, st = struct.unpack("<ii", out[40:48])
        return dict(status=st, n_errors=ne, key=key, fp=fp, instructions=self.instr, cycles=self.cycles)


def measure(cases, clock_hz=125e6):
    """cases: list of (helper, sum_h, sum_l, expected (status, fp))."""
    elf, syms, size = build()
    cpu = M0Plus(elf, syms)
    rows, mismatches = [], 0
    for helper, sh, sl, exp in cases:
        r = cpu.run(helper, sh, sl, len(sh))
        got = (r["status"], r["fp"] if r["status"] == 0 else None)
        if got != exp:
            mismatches += 1
        rows.append(dict(status=r["status"], n_errors=r["n_errors"], instructions=r["instructions"],
                         cycles=r["cycles"], time_ms=r["cycles"] / clock_hz * 1e3))
    return dict(size=size, runs=rows, mismatches=mismatches, clock_hz=clock_hz)


if __name__ == "__main__":
    sys.path.insert(0, ROOT)
    import random
    import numpy as np
    from pufkit import keygen as K
    from twin.physics import TwinParams, TwinDevice
    d = TwinDevice(TwinParams(platform="mcu", n_pins=24, tick_ns=8.0), 1)
    eh, el = d.sums(64)
    e = K.enroll(eh, el, G=4, t=4, mode=1, rng=random.Random(0))
    cases = []
    for _ in range(3):
        sh, sl = d.sums(64, temp_c=45)
        st, key, _ = K.reconstruct(e["helper"], sh, sl)
        cases.append((e["helper"], sh, sl, (st, K.fingerprint(key) if st == 0 else None)))
    print(measure(cases))
