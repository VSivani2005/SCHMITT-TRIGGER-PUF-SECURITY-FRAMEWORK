"""Adversarial-input tests: helper data and protocol messages chosen by an
attacker must be rejected cleanly -- no exception, no key, no acceptance.

    python -m pytest -q tests/test_adversarial.py
"""
import random

import numpy as np
import pytest
from hypothesis import HealthCheck, given, settings, strategies as st

from pufkit import keygen as K
from twin.physics import TwinDevice, TwinParams
from twin.sec_auth import Device, Server

SET = settings(max_examples=150, deadline=None, suppress_health_check=[HealthCheck.too_slow,
                                                                       HealthCheck.function_scoped_fixture])
P = TwinParams()
_D = TwinDevice(P, 4242)
H, L = map(np.array, _D.phases_ns())
E = K.enroll(H, L, G=5, t=2, mode=0, rng=random.Random(7))
GENUINE = E["helper"]


@SET
@given(st.binary(min_size=0, max_size=200))
def test_random_bytes_never_raise_or_yield_key(blob):
    for uniform in (False, True):
        st_, key, _ = K.reconstruct(blob, H, L, uniform=uniform)
        assert st_ in (1, 2, 3) or blob == GENUINE
        assert (key is None) == (st_ != 0)


@SET
@given(st.integers(0, len(GENUINE) - 1), st.integers(1, 255))
def test_any_byte_change_is_rejected_or_harmless(pos, x):
    bad = bytearray(GENUINE)
    bad[pos] ^= x
    st_, key, _ = K.reconstruct(bytes(bad), H, L)
    assert st_ != 0 or key == E["key"]          # never a DIFFERENT accepted key
    assert st_ != 0                             # the tag covers every byte of the core


@SET
@given(st.integers(0, len(GENUINE) - 1), st.integers(1, 64))
def test_truncation_and_extension(cut, extra):
    for blob in (GENUINE[:cut], GENUINE + bytes(extra)):
        st_, key, _ = K.reconstruct(blob, H, L)
        assert st_ != 0 and key is None


@SET
@given(st.binary(min_size=10, max_size=10))
def test_crafted_header_with_policy_rejected(hdr):
    """With a header policy, any helper whose header fields differ is rejected (status 3)."""
    pol = {k: K.unpack_helper(GENUINE)[k] for k in ("N", "G", "m", "t", "mode", "beta_q", "L")}
    blob = bytes([1]) + hdr[1:] + GENUINE[10:]
    try:
        h = K.unpack_helper(blob)
        differs = any(h[k] != v for k, v in pol.items())
    except ValueError:
        differs = True
    st_, key, _ = K.reconstruct(blob, H, L, policy=pol)
    if differs:
        assert st_ == 3 and key is None


@SET
@given(st.binary(min_size=1, max_size=len(GENUINE) + 8))
def test_anchor_rejects_everything_but_the_enrolled_helper(blob):
    anc = K.helper_anchor(GENUINE)
    st_, key, _ = K.reconstruct(blob, H, L, anchor=anc)
    if blob != GENUINE:
        assert st_ == 3 and key is None


@pytest.fixture
def pair():
    key = bytes(range(32))
    srv = Server(rng=np.random.default_rng(3))
    srv.register(b"dev1", key)
    return srv, Device(b"dev1", key, rng=np.random.default_rng(4))


@SET
@given(st.binary(min_size=0, max_size=64), st.binary(min_size=0, max_size=64))
def test_server_rejects_forged_auth(pair, nd, tag):
    srv, _ = pair
    ns = srv.challenge()
    assert srv.verify_device(b"dev1", ns, nd, tag) is False


@SET
@given(st.integers(0, 2 ** 32 - 1), st.binary(min_size=12, max_size=12), st.binary(min_size=0, max_size=80))
def test_server_rejects_forged_telemetry(pair, ctr, nonce, ct):
    srv, _ = pair
    assert srv.accept_telemetry(b"dev1", ctr, nonce, ct) is False


def test_genuine_session_and_replay(pair):
    srv, dev = pair
    ns = srv.challenge()
    nd, tag = dev.respond(ns)
    assert srv.verify_device(b"dev1", ns, nd, tag)
    assert dev.check_server(ns, nd, srv.server_tag(b"dev1", ns, nd))
    ns2 = srv.challenge()
    assert not srv.verify_device(b"dev1", ns2, nd, tag)          # replay under a fresh nonce
    t = dev.telemetry(b"temp=21.5")
    assert srv.accept_telemetry(b"dev1", *t)
    assert not srv.accept_telemetry(b"dev1", *t)                 # duplicate rejected by the counter
