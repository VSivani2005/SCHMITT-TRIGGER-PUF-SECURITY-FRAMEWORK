"""Firmware header policy and helper anchor (emulated Cortex-M0+): the genuine
helper works, crafted helpers are rejected before decoding, and the default
build still accepts the crafted forced-key helper (the attack is real).

    python -m pytest -q tests/test_firmware_countermeasures.py   (needs arm-none-eabi-gcc, unicorn)
"""
import os
import random
import shutil
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "embedded", "emu"))
pytest.importorskip("unicorn")
if not shutil.which("arm-none-eabi-gcc"):
    pytest.skip("arm-none-eabi-gcc not found", allow_module_level=True)

import run_m0plus as RM  # noqa: E402
from pufkit import keygen as K  # noqa: E402
from twin.physics import TwinDevice, TwinParams  # noqa: E402
from twin.sec_helper import forced_key_helper  # noqa: E402


@pytest.fixture(scope="module")
def device():
    d = TwinDevice(TwinParams(), 777)
    h, l = d.sums(256)
    e = K.enroll(h / 4, l / 4, G=5, t=2, mode=0, rng=random.Random(3))
    return d, e


@pytest.mark.parametrize("define", ["PUFKEY_HEADER_POLICY", "PUFKEY_ANCHOR"])
def test_countermeasure_build(device, define):
    d, e = device
    elf, syms, _ = RM.build((define,))
    cpu = RM.M0Plus(elf, syms)
    cpu.set_nvm(header=e["helper"][:10] if define == "PUFKEY_HEADER_POLICY" else None,
                anchor=K.helper_anchor(e["helper"]) if define == "PUFKEY_ANCHOR" else None)
    sh, sl = d.sums(64)
    assert cpu.run(e["helper"], sh, sl, len(sh))["key"] == e["key"]
    hp, _ = forced_key_helper(len(sh))
    assert cpu.run(hp, sh, sl, len(sh))["status"] == 3
    bad = bytearray(e["helper"])
    bad[2] ^= 1                                           # change G only
    assert cpu.run(bytes(bad), sh, sl, len(sh))["status"] == 3


def test_default_build_accepts_forced_key_helper(device):
    d, _ = device
    elf, syms, _ = RM.build(())
    cpu = RM.M0Plus(elf, syms)
    sh, sl = d.sums(64)
    hp, k_att = forced_key_helper(len(sh))
    r = cpu.run(hp, sh, sl, len(sh))
    assert r["status"] == 0 and r["key"] == k_att
