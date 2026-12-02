"""Independent equation verification (item 12): each critical equation against a
separate reference implementation written from first principles or taken
from a different library.

    python -m pytest -q tests/test_equations.py
"""
import math

import numpy as np
import pytest
from scipy.integrate import solve_ivp
from scipy.signal import lfilter
from scipy.special import ndtr

from pufkit import keygen as K
from pufkit.bch import BCH
from twin import calibrate as C, validation_v3 as V3
from twin.applications import hkdf
from twin.physics import TwinDevice, TwinParams
from twin.uq import Param, ParameterSpace

P = TwinParams()


def test_phases_match_rc_ode():
    """t_H, t_L of the Schmitt-trigger RC oscillator vs numerical integration of
    dv/dt = (Vdd - v)/tau (charge V_L -> V_H) and dv/dt = -v/tau (discharge V_H -> V_L)."""
    d = TwinDevice(P, 31)
    for vdd in (3.0, 3.3, 3.6):
        th, tl = d.phases_ns(vdd=vdd)
        vih, vil = d.thresholds(vdd)
        tau = P.r_ohm * (P.c_farad + d.cp) * 1e9
        for k in range(0, P.n_pins, 7):
            up = lambda t, v: [(vdd - v[0]) / tau]
            dn = lambda t, v: [-v[0] / tau]
            ev_h = lambda t, v: v[0] - vih[k]
            ev_l = lambda t, v: v[0] - vil[k]
            ev_h.terminal = ev_l.terminal = True
            r1 = solve_ivp(up, (0, 50 * tau), [vil[k]], events=ev_h, rtol=1e-10, atol=1e-12)
            r2 = solve_ivp(dn, (0, 50 * tau), [vih[k]], events=ev_l, rtol=1e-10, atol=1e-12)
            assert abs(r1.t_events[0][0] + d.d_h[k] - th[k]) < 1e-5 * th[k]
            assert abs(r2.t_events[0][0] + d.d_l[k] - tl[k]) < 1e-5 * tl[k]


@pytest.mark.parametrize("A", [1, 10, 100, 1000])
def test_drift_variance_factor_vs_ar1_simulation(A):
    L = P.drift_len
    phi = math.exp(-1.0 / L)
    rng = np.random.default_rng(A)
    n = 20000
    e = rng.standard_normal((n, A)) * math.sqrt(1 - phi ** 2)
    e[:, 0] = rng.standard_normal(n)
    x = lfilter([1.0], [1.0, -phi], e, axis=1).mean(1)
    assert abs(np.var(x) / C._drift_var_factor(A, L) - 1) < 0.05


def test_steadiness_with_drift_vs_independent_monte_carlo():
    """Closed form (Eq. 9-10 with drift) vs a virtual board simulated with explicit
    AR(1) drift and finite repeats (twin/validation_v3.virtual_board_steadiness)."""
    seed, sw, sd = 4242, 30.0, 2.0
    mu = C._nominal_periods(P, [seed])[0]
    want = np.array([C.steadiness_analytic(mu, sw, sd, A, P.drift_len) for A in C.A_LIST])
    got = V3.virtual_board_steadiness(P, seed, sw, sd, 1.0, K=3000)
    assert np.max(np.abs(got - want)) < 0.3


def test_student_t_averaging_approximation():
    """bayes.Forward models the mean of A Student-t(nu) samples as Student-t with
    nu*A degrees of freedom (variance matched). Check the pair probability it
    implies against direct simulation (nu = 5). Measured worst error: about 1.2
    percentage points at A = 1 (a difference of two t variables is not t)."""
    from scipy.stats import t as tdist
    rng = np.random.default_rng(2)
    nu, gap, s = 5.0, 20.0, 30.0
    for A in (1, 4, 16):
        x = rng.standard_t(nu, (400000, A)) * math.sqrt((nu - 2) / nu) * s
        sim = np.mean(gap + (x[:, 0::1].mean(1) - rng.standard_t(nu, (400000, A)).mean(1) * math.sqrt((nu - 2) / nu) * s) > 0)
        df = nu * A
        z = gap / math.sqrt(2 * s ** 2 / A)
        approx = tdist.cdf(z / math.sqrt((df - 2) / df), df)
        assert abs(sim - approx) < 0.015


def _gf2_rank(M):
    M = M.copy() % 2
    r = 0
    for c in range(M.shape[1]):
        piv = np.nonzero(M[r:, c])[0]
        if len(piv) == 0:
            continue
        M[[r, r + piv[0]]] = M[[r + piv[0], r]]
        for i in range(M.shape[0]):
            if i != r and M[i, c]:
                M[i] ^= M[r]
        r += 1
        if r == M.shape[0]:
            break
    return r


@pytest.mark.parametrize("m,t", [(5, 1), (5, 3), (6, 2), (7, 1)])
def test_bch_dimension_and_leakage_by_gf2_rank(m, t):
    """k = rank of the generator matrix over GF(2); the code-offset leakage is n - k."""
    code = BCH(m, t)
    G = np.array([[(code.encode(1 << i) >> j) & 1 for j in range(code.n)] for i in range(code.k)], dtype=np.uint8)
    assert _gf2_rank(G) == code.k
    assert code.n - code.k <= m * t


def test_hkdf_against_cryptography_and_rfc5869():
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF
    ikm = bytes(range(40))
    for info in (b"auth", b"enc", b""):
        ref = HKDF(algorithm=hashes.SHA256(), length=32, salt=b"\x00" * 32, info=info).derive(ikm)
        assert hkdf(ikm, info) == ref
    # RFC 5869 test case 3 (salt and info empty; first 32 octets of the OKM)
    okm = bytes.fromhex("8da4e775a563c18f715f802a063c5a31b8a11f5c5ee1879ec3454e5f3c738d2d")
    assert hkdf(b"\x0b" * 22, b"") == okm


@pytest.mark.parametrize("xi", [0.2, 0.5, 0.9])
def test_psis_khat_recovers_pareto_tail(xi):
    rng = np.random.default_rng(int(10 * xi))
    from scipy.stats import genpareto
    w = genpareto.rvs(xi, size=4000, random_state=rng)
    _, k = V3.psis(np.log(w))
    assert abs(k - xi) < 0.15


def test_rank_rhat_separates_mixed_and_stuck_chains():
    rng = np.random.default_rng(1)
    good = rng.standard_normal((2000, 8))
    bad = good.copy()
    bad[:, :4] += 2.0
    assert V3.rhat_rank(good) < 1.01
    assert V3.rhat_rank(bad) > 1.1


def test_sobol_estimator_on_ishigami(monkeypatch):
    """Jansen S1/ST of the Ishigami function vs the analytic values (a=7, b=0.1)."""
    a, b = 7.0, 0.1
    monkeypatch.setattr(V3, "_v11_apply", lambda p, names, x: np.asarray(x))
    monkeypatch.setattr(V3, "_v11_out", lambda x, m=4: dict(
        y=float(np.sin(x[0]) + a * np.sin(x[1]) ** 2 + b * x[2] ** 4 * np.sin(x[0]))))
    sp = ParameterSpace([Param(f"x{i}", "uniform", -math.pi, math.pi) for i in range(3)])
    r = V3.sobol(None, sp, n=4000, boot=20)["outputs"]["y"]["indices"]
    S1 = [0.3139, 0.4424, 0.0]
    ST = [0.5576, 0.4424, 0.2437]
    for i in range(3):
        assert abs(r[f"x{i}"]["S1"] - S1[i]) < 0.05
        assert abs(r[f"x{i}"]["ST"] - ST[i]) < 0.05


def test_min_entropy_of_uniform_lehmer_digits():
    """For uniformly random in-group orders, digit k of a group of g is uniform on g - k values,
    so the summed min-entropy equals log2(g!) (closed form vs enumeration)."""
    import itertools
    g = 5
    counts = [np.zeros(g - k) for k in range(g)]
    for perm in itertools.permutations(range(g)):
        for k in range(g):
            counts[k][sum(1 for l in range(k + 1, g) if perm[l] < perm[k])] += 1
    hmin = sum(-math.log2(c.max() / c.sum()) for c in counts if len(c) > 1)
    assert abs(hmin - math.log2(math.factorial(g))) < 1e-12
