"""Unit tests: fast checks of the pieces every result rests on.

    python -m pytest -q tests        (about 30 s; the C test needs gcc)
"""
import math
import random

import numpy as np
import pytest

from pufkit import keygen as K, metrics as M
from twin import calibrate as C
from twin.physics import TwinDevice, TwinParams


@pytest.fixture(scope="module")
def p():
    return C.load(C.__file__.replace("twin/calibrate.py", "results/calibration.json"))[0] \
        if __import__("os").path.exists(C.__file__.replace("twin/calibrate.py", "results/calibration.json")) \
        else TwinParams()


def test_phases_match_rc_equations(p):
    """t_H, t_L follow Eq. (1) exactly when delays are zero."""
    q = p.replace(delay_ns=0.0, delay_sigma_ns=0.0)
    d = TwinDevice(q, 1)
    vh, vl = d.thresholds(q.vdd_nom, 0.0)
    th, tl = d.phases_ns(vdd=q.vdd_nom, temp_c=25.0)
    tau = q.r_ohm * (q.c_farad + d.cp) * 1e9
    np.testing.assert_allclose(th, tau * np.log((q.vdd_nom - vl) / (q.vdd_nom - vh)), rtol=1e-6)
    np.testing.assert_allclose(tl, tau * np.log(vh / vl), rtol=1e-6)


def test_tl_invariant_to_common_threshold_scaling(p):
    """t_L = tau ln(V_H/V_L) does not change when both thresholds scale together (kappa = 1)."""
    q = p.replace(kappa_h=1.0, kappa_l=1.0, delay_sigma_ns=0.0)
    d = TwinDevice(q, 2)
    a = d.phases_ns(vdd=3.0)[1]
    b = d.phases_ns(vdd=3.6)[1]
    np.testing.assert_allclose(a, b, rtol=1e-9)


def test_vectorised_steadiness_equals_loop(p):
    mus = C._nominal_periods(p, range(500, 506))
    loop = np.array([np.mean([C.steadiness_analytic(m, 30.0, 2.0, A, p.drift_len) for m in mus]) for A in C.A_LIST])
    vec = C.SteadinessModel(mus, p.drift_len).curve(30.0, 2.0)
    np.testing.assert_allclose(vec, loop, atol=1e-10)


def test_finite_k_converges_to_analytic(p):
    sm = C.SteadinessModel(C._nominal_periods(p, range(500, 504)), p.drift_len)
    inf = sm.curve(30.0, 2.0)
    big = sm.curve(30.0, 2.0, k=4000)
    small = sm.curve(30.0, 2.0, k=10)
    assert np.max(np.abs(big - inf)) < 0.2
    assert np.all(small >= big - 1e-9)           # plug-in estimator is biased upward at small k


def test_uniqueness_of_independent_devices_is_half(p):
    ch = M.gen_challenges(200, 128, p.n_pins, seed=0)
    mus = np.array([sum(TwinDevice(p, 9000 + k).phases_ns()) for k in range(40)])
    assert abs(M.uniqueness_per_challenge(mus, ch).mean() - 50) < 2.0


def test_hmin_of_ideal_bits_saturates_at_small_m():
    """E[H_min] for ideal bits at m = 5: p_max = E[max(k, 5-k)]/5 with k ~ Bin(5, 1/2)."""
    from math import comb
    pmax = sum(comb(5, k) * max(k, 5 - k) for k in range(6)) / 32 / 5
    assert abs(-math.log2(pmax) - 0.56) < 0.03


def test_keygen_roundtrip_noiseless(p):
    d = TwinDevice(p, 42)
    h, l = d.phases_ns()
    e = K.enroll(np.array(h), np.array(l), G=4, t=2, mode=0, rng=random.Random(1))
    st, key, nerr = K.reconstruct(e["helper"], np.array(h), np.array(l))
    assert st == 0 and key == e["key"] and nerr == 0


def test_keygen_corrects_one_swap(p):
    d = TwinDevice(p, 43)
    h, l = map(np.array, d.phases_ns())
    e = K.enroll(h, l, G=4, t=2, mode=0, rng=random.Random(2))
    order = np.argsort(h)
    h2 = h.copy()
    i, j = order[10], order[11]                  # swap two adjacent periods
    h2[i], h2[j] = h[j], h[i]
    st, key, _ = K.reconstruct(e["helper"], h2, l)
    assert st == 0 and key == e["key"]


def test_tampered_helper_is_rejected(p):
    d = TwinDevice(p, 44)
    h, l = map(np.array, d.phases_ns())
    e = K.enroll(h, l, G=4, t=2, mode=0, rng=random.Random(3))
    bad = bytearray(e["helper"])
    bad[-1] ^= 0xFF
    st, key, _ = K.reconstruct(bytes(bad), h, l)
    assert st != 0 and key is None
