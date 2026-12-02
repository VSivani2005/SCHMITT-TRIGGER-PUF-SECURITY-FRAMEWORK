"""Uncertainty-propagation engine: one sampling and reporting framework for
every experiment, so that all of them use the same parameter distributions
and the same definitions of intervals, worst cases and failure probabilities.

    space = uq.ParameterSpace.v6()                    # the unconstrained physics of V6
    X = space.sample(96, seed=3)                      # identical to V6's Latin hypercube
    res = uq.propagate(p, space, fn, n=64, seed=7)    # fn(twin_params) -> {output: value}
    res.summary()                                     # per-output statistics
    res.failure_probability("key_fail", lambda v: v > 0.05)

Distributions: uniform, loguniform, normal, truncated normal, fixed, and
empirical (posterior draws from twin.bayes). Sampling: Latin hypercube
(default), plain Monte Carlo, or rows of a posterior sample.
"""
import math
import time
from dataclasses import dataclass, field

import numpy as np
from scipy.stats import beta as _beta, norm as _norm


# ------------------------------------------------------------------ distributions
@dataclass
class Param:
    name: str
    dist: str                     # uniform | loguniform | normal | truncnormal | fixed | empirical
    a: float = 0.0                # low / mean / value
    b: float = 1.0                # high / sd
    lo: float = -np.inf           # truncation for truncnormal
    hi: float = np.inf
    values: np.ndarray = field(default=None, repr=False)   # empirical draws
    apply: str = ""               # how it maps onto TwinParams (see apply())
    note: str = ""

    def ppf(self, u):
        u = np.asarray(u, float)
        if self.dist == "uniform":
            return self.a + u * (self.b - self.a)
        if self.dist == "loguniform":
            return np.exp(np.log(self.a) + u * (np.log(self.b) - np.log(self.a)))
        if self.dist == "normal":
            return self.a + self.b * _norm.ppf(u)
        if self.dist == "truncnormal":
            cl, ch = _norm.cdf((self.lo - self.a) / self.b), _norm.cdf((self.hi - self.a) / self.b)
            return self.a + self.b * _norm.ppf(cl + u * (ch - cl))
        if self.dist == "fixed":
            return np.full_like(u, self.a)
        if self.dist == "empirical":
            v = np.sort(np.asarray(self.values, float))
            return v[np.minimum((u * len(v)).astype(int), len(v) - 1)]
        raise ValueError(self.dist)


def lhs(n, k, rng):
    """Latin hypercube in [0,1)^k (identical to validation_plus._lhs)."""
    return (rng.permuted(np.tile(np.arange(n), (k, 1)), axis=1).T + rng.random((n, k))) / n


class ParameterSpace:
    def __init__(self, params):
        self.params = list(params)
        self.names = [q.name for q in self.params]

    def __getitem__(self, name):
        return self.params[self.names.index(name)]

    def sample(self, n, seed=0, method="lhs"):
        rng = np.random.default_rng(seed)
        U = lhs(n, len(self.params), rng) if method == "lhs" else rng.random((n, len(self.params)))
        return np.column_stack([q.ppf(U[:, j]) for j, q in enumerate(self.params)])

    def describe(self):
        return [dict(name=q.name, dist=q.dist, a=q.a, b=q.b, note=q.note) for q in self.params]

    # ---- the spaces used in this project
    @staticmethod
    def v6():
        """The unconstrained physics swept in V6 (same order, ranges and scales)."""
        P = Param
        return ParameterSpace([
            P("kappa_h", "uniform", 0.0, 1.0, note="supply ratiometricity of V_H"),
            P("kappa_l", "uniform", 0.0, 1.0, note="supply ratiometricity of V_L"),
            P("rho_hl", "uniform", -0.5, 0.9, note="V_H/V_L mismatch correlation"),
            P("a_hl_corr", "uniform", 0.0, 0.95, note="temperature split over t_H/t_L"),
            P("delay_sigma_ns", "loguniform", 0.5, 40.0, note="loop/routing delay spread"),
            P("age_mean_mV", "uniform", 0.0, 20.0, note="10-year mean threshold shift"),
            P("a_sigma_x", "loguniform", 0.5, 2.0, note="temperature-coefficient spread scale"),
            P("sigma_w_x", "loguniform", 0.8, 1.4, note="white-noise scale (covers V3 bias)"),
            P("sigma_d_x", "loguniform", 0.25, 4.0, note="slow-drift scale (weakly identified)"),
        ])

    @staticmethod
    def environment():
        """Operating envelope, sampled uniformly."""
        return ParameterSpace([Param("temp_c", "uniform", 5.0, 65.0), Param("vdd", "uniform", 3.0, 3.6)])


def apply(p, names, x):
    """Map one sample row onto TwinParams (same mapping as validation_plus._sample_params)."""
    kw = dict(zip(names, x))
    upd = {}
    for k in ("kappa_h", "kappa_l", "rho_hl", "a_hl_corr", "delay_sigma_ns"):
        if k in kw:
            upd[k] = float(kw[k])
    if "age_mean_mV" in kw:
        upd["age_mean_v"] = kw["age_mean_mV"] * 1e-3
        upd["age_sigma_v"] = 0.25 * kw["age_mean_mV"] * 1e-3
    if "a_sigma_x" in kw:
        upd["a_sigma"] = p.a_sigma * kw["a_sigma_x"]
    if "sigma_w_x" in kw or "sigma_d_x" in kw:
        fw, fd = kw.get("sigma_w_x", 1.0), kw.get("sigma_d_x", 1.0)
        upd["noise_library"] = [[sw * fw, max(sd * fd, 0.05)] for sw, sd in p.noise_library]
    for k in ("sigma_v", "a_mean", "noise_df", "cp_farad"):
        if k in kw:
            upd[k] = float(kw[k])
    return p.replace(**upd)


# ------------------------------------------------------------------ statistics
def clopper_pearson(k, n, level=0.95):
    a = (1 - level) / 2
    lo = float(_beta.ppf(a, k, n - k + 1)) if k > 0 else 0.0
    hi = float(_beta.ppf(1 - a, k + 1, n - k)) if k < n else 1.0
    return lo, hi


def bootstrap_mean_ci(v, level=0.95, B=2000, seed=0):
    v = np.asarray(v, float)
    v = v[np.isfinite(v)]
    if len(v) < 2:
        return float("nan"), float("nan")
    rng = np.random.default_rng(seed)
    m = rng.choice(v, (B, len(v))).mean(1)
    a = (1 - level) / 2
    return float(np.quantile(m, a)), float(np.quantile(m, 1 - a))


def summarise(v, worst="max"):
    v = np.asarray(v, float)
    f = v[np.isfinite(v)]
    if not len(f):
        return dict(n=0)
    lo, hi = bootstrap_mean_ci(f)
    return dict(n=int(len(f)), mean=float(f.mean()), sd=float(f.std(ddof=1)) if len(f) > 1 else 0.0,
                mean_ci95=[lo, hi], median=float(np.median(f)), q05=float(np.quantile(f, 0.05)),
                q95=float(np.quantile(f, 0.95)), worst=float(f.max() if worst == "max" else f.min()))


@dataclass
class UQResult:
    names: list
    X: np.ndarray
    outputs: dict
    seconds: float
    seed: int
    method: str

    def summary(self, worst=None):
        worst = worst or {}
        return {k: summarise(v, worst.get(k, "max")) for k, v in self.outputs.items()}

    def failure_probability(self, output, is_failure, level=0.95):
        v = np.asarray(self.outputs[output], float)
        k = int(sum(bool(is_failure(x)) for x in v))
        lo, hi = clopper_pearson(k, len(v), level)
        return dict(k=k, n=len(v), p=k / len(v), ci=[lo, hi])

    def to_json(self):
        return dict(names=self.names, X=np.asarray(self.X).tolist(), seed=self.seed, method=self.method,
                    seconds=self.seconds, outputs={k: np.asarray(v).tolist() for k, v in self.outputs.items()},
                    summary=self.summary())


def propagate(p, space, fn, n=64, seed=0, method="lhs", X=None):
    """Run fn(twin_params_for_sample, row_dict) -> {output: float} over a population."""
    t0 = time.time()
    X = space.sample(n, seed, method) if X is None else np.asarray(X)
    outs = {}
    for x in X:
        q = apply(p, space.names, x)
        o = fn(q, dict(zip(space.names, x)))
        for k, v in o.items():
            outs.setdefault(k, []).append(float(v) if v is not None else math.nan)
    return UQResult(space.names, X, {k: np.array(v) for k, v in outs.items()}, time.time() - t0, seed, method)


def posterior_space(draws, names):
    """Empirical space from posterior draws (rows), sampled jointly by row index."""
    return ParameterSpace([Param(n, "empirical", values=np.asarray(draws)[:, j]) for j, n in enumerate(names)])


def posterior_rows(draws, n, seed=0):
    """Joint posterior samples (keeps correlations: rows, not independent marginals)."""
    rng = np.random.default_rng(seed)
    d = np.asarray(draws)
    return d[rng.choice(len(d), size=min(n, len(d)), replace=False)]
