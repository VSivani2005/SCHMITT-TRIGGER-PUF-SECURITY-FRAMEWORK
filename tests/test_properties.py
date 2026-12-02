"""Property-based tests (hypothesis): invariants that must hold for ANY input,
not just the hand-picked cases in test_core.py.

    python -m pytest -q tests/test_properties.py
"""
import math
import random

import numpy as np
from hypothesis import HealthCheck, given, settings, strategies as st

from pufkit import keygen as K
from pufkit.bch import BCH
from twin import calibrate as C
from twin.physics import TwinDevice, TwinParams

SET = settings(max_examples=60, deadline=None, suppress_health_check=[HealthCheck.too_slow])
P = TwinParams()


def _gray_to_digits(bits, g):
    out, o = [], 0
    for w in K.digit_widths(g):
        gc = 0
        for b in bits[o:o + w]:
            gc = (gc << 1) | b
        o += w
        d, s = gc, gc >> 1
        while s:
            d ^= s
            s >>= 1
        out.append(d)
    return out


@SET
@given(st.permutations(list(range(7))))
def test_lehmer_gray_is_injective_and_decodable(perm):
    """Lehmer digit k = number of later members with a smaller value; Gray coding is invertible."""
    vals = np.array(perm, float)
    members = list(range(len(perm)))
    d = _gray_to_digits(K.lehmer_gray_bits(vals, members), len(perm))
    want = [sum(1 for l in range(k + 1, len(perm)) if perm[l] < perm[k]) for k in range(len(perm))]
    assert d == want


@SET
@given(st.permutations(list(range(8))), st.integers(0, 6))
def test_adjacent_rank_swap_flips_exactly_one_bit(perm, r):
    """Swapping the two pins whose values are adjacent in rank flips exactly one bit of w."""
    vals = np.array(perm, float)
    members = list(range(len(perm)))
    a = K.lehmer_gray_bits(vals, members)
    i, j = perm.index(r), perm.index(r + 1)
    v2 = vals.copy()
    v2[i], v2[j] = vals[j], vals[i]
    b = K.lehmer_gray_bits(v2, members)
    assert sum(x != y for x, y in zip(a, b)) == 1


@SET
@given(st.integers(2, 40), st.integers(1, 8), st.integers(5, 8), st.integers(1, 16), st.integers(0, 1),
       st.integers(-32768, 32767), st.data())
def test_helper_pack_unpack_roundtrip(N, G, m, t, mode, bq, data):
    L = data.draw(st.integers(1, (1 << m) - 1))
    gh = data.draw(st.lists(st.integers(0, 255), min_size=N, max_size=N))
    gl = data.draw(st.lists(st.integers(0, 255), min_size=N, max_size=N))
    s = data.draw(st.integers(0, (1 << L) - 1))
    tag = data.draw(st.binary(min_size=16, max_size=16))
    blob = K.pack_helper(N, G, m, t, L, gh, gl, s, tag=tag, mode=mode, beta_q=bq)
    h = K.unpack_helper(blob)
    assert (h["N"], h["G"], h["m"], h["t"], h["mode"], h["beta_q"], h["L"]) == (N, G, m, t, mode, bq, L)
    assert h["grp_h"] == gh and h["grp_l"] == gl and h["s"] == s and h["tag"] == tag


_CODES = {(m, t): BCH(m, t) for m in (5, 6, 7) for t in (1, 2, 3)}


@SET
@given(st.sampled_from(sorted(_CODES)), st.data())
def test_bch_corrects_up_to_t_errors(mt, data):
    code = _CODES[mt]
    msg = data.draw(st.integers(0, (1 << code.k) - 1))
    c = code.encode(msg)
    ne = data.draw(st.integers(0, code.t))
    pos = data.draw(st.lists(st.integers(0, code.n - 1), min_size=ne, max_size=ne, unique=True))
    r = c
    for q in pos:
        r ^= 1 << q
    dec, n = code.decode(r)
    assert dec == c and n == ne


@SET
@given(st.integers(0, 10 ** 6), st.integers(3, 6), st.sampled_from([0, 1]))
def test_keygen_roundtrip_any_device(seed, G, mode):
    """Noise-free reconstruction always returns the enrolled key, for any device, G and mode."""
    d = TwinDevice(P, seed)
    h, l = map(np.array, d.phases_ns())
    e = K.enroll(h, l, G=G, t=2, mode=mode, rng=random.Random(seed))
    st_, key, ne = K.reconstruct(e["helper"], h, l)
    assert st_ == 0 and key == e["key"] and ne == 0


@SET
@given(st.integers(0, 10 ** 6), st.floats(5e-12, 5e-10))
def test_phases_scale_with_capacitance(seed, c):
    """Both phases are proportional to the RC time constant: larger C, longer phases (all pins)."""
    d = TwinDevice(P.replace(delay_ns=0.0, delay_sigma_ns=0.0), seed)
    h1, l1 = map(np.array, d.phases_ns(c_farad=c))
    h2, l2 = map(np.array, d.phases_ns(c_farad=1.5 * c))
    assert np.all(h2 > h1) and np.all(l2 > l1)


@SET
@given(st.floats(1.0, 200.0), st.floats(0.0, 10.0), st.integers(0, 10 ** 4))
def test_steadiness_monotone_in_averaging_and_bounded(sw, sd, seed):
    """More averaging never makes the bits less steady; steadiness stays in [0, 100]."""
    mus = C._nominal_periods(P, [seed])
    curve = C.SteadinessModel(mus, P.drift_len).curve(sw, sd)
    assert np.all(np.diff(curve) >= -1e-9)
    assert np.all((curve >= -1e-9) & (curve <= 100 + 1e-9))


@SET
@given(st.integers(0, 10 ** 6))
def test_threshold_order_and_positive_phases(seed):
    d = TwinDevice(P, seed)
    for vdd in (3.0, 3.3, 3.6):
        vh, vl = d.thresholds(vdd)
        assert np.all(vh > vl) and np.all(vl > 0) and np.all(vh < vdd)
        h, l = d.phases_ns(vdd=vdd)
        assert np.all(np.asarray(h) > 0) and np.all(np.asarray(l) > 0)
