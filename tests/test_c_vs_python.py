"""Cross-check firmware/common/pufkey.c against pufkit.keygen (bit-exact).
Run from host/:  python tests/test_c_vs_python.py   (needs gcc)"""
import hashlib
import os
import random
import subprocess
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from pufkit import keygen as K                      # noqa: E402
from pufkit.virtual import VirtualDevice            # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
EXE = os.path.join(HERE, "c_harness")


def build():
    src = [os.path.join(HERE, "c_harness.c"),
           os.path.join(HERE, "..", "embedded", "common", "pufkey.c")]
    subprocess.check_call(["gcc", "-std=c99", "-O2", "-Wall", "-Wextra", "-o", EXE] + src)


def sums(dev, avg):
    sh = np.zeros(dev.n_pins, dtype=np.int64)
    sl = np.zeros(dev.n_pins, dtype=np.int64)
    for _ in range(avg):
        th, p = dev.sweep_hl()
        sh += np.array(th)
        sl += np.array(p) - np.array(th)
    return sh, sl


def main(n_cases=400):
    build()
    rng = random.Random(1)
    lines, expect = [], []
    for c in range(n_cases):
        plat = rng.choice(["fpga", "mcu"])
        seed = rng.randrange(10 ** 6)
        mode = rng.choice([0, 1])
        dev = VirtualDevice(seed=seed, platform=plat, noise_seed=seed + 1,
                            jitter_ns=rng.choice([4, 8, 20, 60]))
        eh, el = sums(dev, 64)
        G = rng.choice([3, 4, 5, 6])
        t = rng.choice([1, 2, 3, 4, 6, 8])
        stress, noise = (), None
        if c % 3 == 0:                                    # temperature-aware helpers (0xFF slots)
            dev.ambient_c = 65
            sh2, sl2 = sums(dev, 64)
            dev.ambient_c = 5
            sh3, sl3 = sums(dev, 64)
            dev.ambient_c = 25
            stress = [(sh2, sl2), (sh3, sl3)]
            noise = (np.full(dev.n_pins, 8.0), np.full(dev.n_pins, 8.0))   # sd of 64-sample sums (ticks)
        try:
            e = K.enroll(eh, el, G=G, t=t, mode=mode, rng=rng, stress=stress, noise=noise)
        except ValueError:
            continue
        helper = e["helper"]
        if c % 10 == 0:                                   # tamper some helpers
            h = bytearray(helper)
            h[rng.randrange(10, len(h))] ^= 1 << rng.randrange(8)
            helper = bytes(h)
        dev.ambient_c = rng.choice([25, 5, 65])           # stress: other temperature
        rh, rl = sums(dev, rng.choice([1, 8, 64]))
        st, key, ne = K.reconstruct(helper, rh, rl)
        fp = K.fingerprint(key).hex() if st == 0 else "-"
        n = dev.n_pins
        lines.append(f"{n} {helper.hex()} " + " ".join(map(str, rh)) + " " + " ".join(map(str, rl)))
        expect.append((st, ne if st in (0, 2) else -1, fp))
    out = subprocess.run([EXE], input="\n".join(lines) + "\n", capture_output=True,
                         text=True, check=True).stdout.split("\n")
    assert out[0] == hashlib.sha256(b"abc").hexdigest(), "SHA-256 known-answer test failed"
    bad = 0
    stats = {0: 0, 1: 0, 2: 0, 3: 0}
    for exp, got in zip(expect, out[1:]):
        st, ne, fp = got.split()
        gotc = (int(st), int(ne) if int(st) in (0, 2) else -1, fp)
        stats[exp[0]] += 1
        if gotc != exp:
            bad += 1
            print("MISMATCH python", exp, "c", gotc)
    n_drop = sum(1 for l in lines if "ff" in l.split()[1][20:20 + 4 * 32])
    print(f"SHA-256 KAT ok; {len(expect)} cases, {bad} mismatches; "
          f"status counts (ok/ecc/tag/bad) = {stats}")
    return bad == 0


if __name__ == "__main__":
    sys.exit(0 if main() else 1)
