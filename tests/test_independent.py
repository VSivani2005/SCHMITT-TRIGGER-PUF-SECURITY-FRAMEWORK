"""Independent-implementation checks: each core routine against a second,
deliberately naive implementation (Monte Carlo, brute force, closed form).

    python -m pytest -q tests/test_independent.py
"""
import itertools
import math

import numpy as np
from scipy.stats import binomtest

from pufkit import keygen as K
from pufkit.bch import BCH
from twin import calibrate as C, uq
from twin.bayes import autocorr_time
from twin.physics import TwinParams

P = TwinParams()


def test_steadiness_analytic_vs_monte_carlo():
    """Eq. 9-10 closed form vs simulating noisy bits (white noise, k -> large)."""
    rng = np.random.default_rng(0)
    mu = np.sort(rng.normal(0, 40, 24))
    sw, A, k = 30.0, 4, 20000
    want = C.steadiness_analytic(mu, sw, 0.0, A, P.drift_len)
    i, j = np.triu_indices(len(mu), 1)
    s = sw / math.sqrt(A)
    x = mu[None, :] + s * rng.standard_normal((k, len(mu)))
    p = np.mean(x[:, i] > x[:, j], 0)
    p = np.clip(p, 1e-12, 1 - 1e-12)
    got = 100 * (1 + np.mean(np.log2(np.maximum(p, 1 - p))))
    assert abs(got - want) < 0.5


def test_lehmer_rank_equals_itertools_lexicographic_index():
    g = 5
    lex = {perm: idx for idx, perm in enumerate(itertools.permutations(range(g)))}
    for perm, idx in lex.items():
        digits = [sum(1 for l in range(k + 1, g) if perm[l] < perm[k]) for k in range(g)]
        rank = sum(d * math.factorial(g - 1 - k) for k, d in enumerate(digits))
        assert rank == idx
        bits = K.lehmer_gray_bits(np.array(perm, float), list(range(g)))
        assert len(bits) == sum(K.digit_widths(g))


def test_bch_matches_brute_force_nearest_codeword():
    """BCH(31, 16, t=3): decoder output equals the unique nearest codeword (brute force over 2^16)."""
    code = BCH(5, 3)
    cws = np.array([code.encode(m) for m in range(1 << code.k)], dtype=np.int64)
    wts = np.array([bin(int(c)).count("1") for c in cws[1:]])
    assert wts.min() >= 2 * code.t + 1                          # designed distance holds
    rng = np.random.default_rng(1)
    for _ in range(200):
        c = int(cws[rng.integers(len(cws))])
        r = c
        for q in rng.choice(code.n, rng.integers(0, code.t + 1), replace=False):
            r ^= 1 << int(q)
        d = np.array([bin(int(x) ^ r).count("1") for x in cws])
        assert code.decode(r)[0] == int(cws[d.argmin()])


def test_ordering_entropy_equals_log2_factorial():
    """One group holding all N pins: log2 N! (both features)."""
    for N in (8, 20, 35):
        grp = [0] * N
        assert abs(K.ordering_entropy(grp, grp, 1) - 2 * math.lgamma(N + 1) / math.log(2)) < 1e-9


def test_hmin_closed_form_for_ideal_bits():
    """Expected per-bit H_min estimate from m samples of an ideal bit, closed form vs simulation."""
    m = 5
    rng = np.random.default_rng(2)
    k = rng.binomial(m, 0.5, 200000)
    sim = -np.log2(np.mean(np.maximum(k, m - k) / m))
    pmax = sum(math.comb(m, j) * max(j, m - j) for j in range(m + 1)) / 2 ** m / m
    assert abs(sim + math.log2(pmax)) < 0.01


def test_clopper_pearson_matches_scipy():
    for k, n in ((0, 10), (3, 10), (10, 10), (17, 400), (399, 400)):
        ci = binomtest(k, n).proportion_ci(0.95, method="exact")
        assert np.allclose(uq.clopper_pearson(k, n), (ci.low, ci.high), atol=1e-9)


def test_autocorr_time_on_ar1():
    """Integrated autocorrelation time of AR(1) is (1 + phi) / (1 - phi)."""
    rng = np.random.default_rng(3)
    phi, n, W = 0.8, 20000, 8
    x = np.zeros((n, W))
    e = rng.standard_normal((n, W))
    for t in range(1, n):
        x[t] = phi * x[t - 1] + e[t]
    assert abs(autocorr_time(x) / ((1 + phi) / (1 - phi)) - 1) < 0.15


def test_lhs_marginals_are_stratified():
    rng = np.random.default_rng(4)
    X = uq.lhs(200, 3, rng)
    for k in range(3):
        counts = np.histogram(X[:, k], bins=200, range=(0, 1))[0]
        assert np.all(counts == 1)
