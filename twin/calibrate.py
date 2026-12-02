"""Calibrate the twin to the numbers published by Grossi et al. (2025).

Targets (read from the paper; table/figure noted):
  mean period 5.48 us (Sec. IV-C)
  pin-period spread: Fig. 13, PUF #5 pins 13/18/29: mu = 5.97, 5.67, 5.73 us
  temperature law: lambda = -1.26e-3, -1.45e-3, -1.58e-3 us/degC^1.6 (Fig. 13)
  Table 2: steadiness vs number of averaged measurements, 5 boards
  Reliability over 5-65 degC for 100/95/90/85/80 % of pairs:
     PUF #5: 95.19 97.11 98.38 99.01 99.61   PUF #3: 94.53 96.74 97.84 98.75 99.29
  Checks (not fitted): uniqueness 49.75 +/- 1.17 (m = 5), H_min 0.56 +/- 0.02,
     uniformity ~50 % / randomness >= 99.73 % (Table 1), LR 64.15 %,
     acceptable CRPs at 1e-7: 15 % (A = 1), > 92 % (A = 1000).

Stages
  1 width of the hysteresis   <- mean period             (bisection)
  2 pin mismatch sigma_v      <- pin spread of Fig. 13   (bisection)
  3 noise (white, drift) per board <- Table 2 rows        (Nelder-Mead, analytic S(A))
  4 temperature spread a_sigma <- reliability curves      (1-D search, Monte Carlo)
Not identifiable from the paper (kept as UNCERTAIN and swept later): threshold
centre, rho_HL, kappa_H/L, split of the temperature law over t_H/t_L, C_p, loop
delay, aging.
"""
import json
import math

import numpy as np
from scipy.special import ndtr
from scipy.optimize import minimize, brentq
from scipy.stats import norm

from .physics import TwinParams, TwinDevice

A_LIST = [1, 10, 50, 100, 500, 1000]
TABLE2 = np.array([[93.65, 84.08, 89.02, 78.25, 86.59],
                   [98.38, 93.89, 96.86, 90.19, 95.39],
                   [99.47, 96.35, 98.59, 94.85, 97.70],
                   [99.66, 96.88, 98.98, 96.03, 98.30],
                   [99.88, 98.29, 99.63, 97.98, 99.29],
                   [99.96, 98.94, 99.78, 98.45, 99.54]]).T     # [board, A]
REL = {"PUF5": [95.19, 97.11, 98.38, 99.01, 99.61], "PUF3": [94.53, 96.74, 97.84, 98.75, 99.29]}
KEEP = [1.0, 0.95, 0.90, 0.85, 0.80]
TEMPS = [5, 15, 25, 35, 45, 55, 65]
FIG13_MU = [5.97, 5.67, 5.73]
FIG13_LAMBDA = [-1.26e-3, -1.45e-3, -1.58e-3]
TARGETS = dict(mean_period_us=5.48, uniqueness=49.75, uniqueness_sd=1.17, hmin=0.56,
               hmin_sd=0.02, randomness_min=99.73, lr_acc=64.15, acc_crp_A1=15.0,
               acc_crp_A1000_min=92.0, table2=TABLE2.tolist(), reliability=REL)


# ------------------------------------------------------------------ stage 1-2
def _nominal_periods(p, seeds):
    return np.array([sum(TwinDevice(p, s).phases_ns()) for s in seeds])


def fit_width(p, target_us=5.48):
    def f(w):
        q = p.replace(v_width=w, sigma_v=0.0, sigma_dev=0.0, sigma_bank=0.0, delay_sigma_ns=0.0)
        return _nominal_periods(q, [1]).mean() / 1000 - target_us
    return brentq(f, 0.02, 0.8)


def fit_sigma_v(p, target_cv, seeds=range(60)):
    def f(s):
        P = _nominal_periods(p.replace(sigma_v=s), seeds)
        return float(np.mean(P.std(1, ddof=1) / P.mean(1))) - target_cv
    return brentq(f, 1e-4, 0.08)


# ------------------------------------------------------------------ stage 3
def _drift_var_factor(A, L):
    """Var(mean of A AR(1) samples) / sigma^2, rho = exp(-1/L)."""
    rho = math.exp(-1.0 / L)
    k = np.arange(1, A)
    return (A + 2 * np.sum((A - k) * rho ** k)) / A ** 2


def steadiness_analytic(mu, sw, sd, A, L):
    """Expected steadiness (Eq. 9-10, k -> infinity) of one device with mean
    periods mu, for all pairs. Pin noise var = sw^2/A + sd^2*g(A)."""
    var = sw ** 2 / A + sd ** 2 * _drift_var_factor(A, L)
    i, j = np.triu_indices(len(mu), 1)
    p = norm.cdf((mu[i] - mu[j]) / math.sqrt(2 * var))
    return 100 * (1 + np.mean(np.log2(np.maximum(p, 1 - p))))


class SteadinessModel:
    """Vectorised steadiness over a set of devices. Every device has the same
    number of pairs, so the mean over devices of per-device means equals the
    mean over all pair gaps: identical to looping steadiness_analytic."""

    def __init__(self, mus, L):
        mus = np.atleast_2d(mus)
        i, j = np.triu_indices(mus.shape[1], 1)
        self.gap = np.abs(mus[:, i] - mus[:, j]).ravel()
        self.g = {A: _drift_var_factor(A, L) for A in A_LIST}
        self.L = L

    def at(self, sw, sd, A):
        g = self.g[A] if A in self.g else _drift_var_factor(A, self.L)
        var = sw ** 2 / A + sd ** 2 * g
        pp = ndtr(self.gap / math.sqrt(2 * var))
        return 100 * (1 + float(np.mean(np.log2(pp))))

    def at_k(self, sw, sd, A, k, max_gaps=3000):
        """Expected value of the paper's plug-in estimator (Eqs. 9-10) with k
        finite repetitions: E[1 + log2 max(X/k, 1 - X/k)], X ~ Bin(k, q)."""
        from scipy.stats import binom
        g = self.g[A] if A in self.g else _drift_var_factor(A, self.L)
        var = sw ** 2 / A + sd ** 2 * g
        gap = self.gap if len(self.gap) <= max_gaps else self.gap[:: max(1, len(self.gap) // max_gaps)]
        q = np.clip(ndtr(-gap / math.sqrt(2 * var)), 1e-12, 0.5)
        x = np.arange(k + 1) / k
        h = np.log2(np.maximum(np.maximum(x, 1 - x), 1e-300))
        pmf = binom.pmf(np.arange(k + 1)[None, :], k, q[:, None])
        return 100 * (1 + float(np.mean(pmf @ h)))

    def curve(self, sw, sd, As=None, k=None):
        As = list(As or A_LIST)
        if k is None:
            return np.array([self.at(sw, sd, A) for A in As])
        return np.array([self.at_k(sw, sd, A, k) for A in As])


def steadiness_curve(p, sw, sd, mus):
    return SteadinessModel(mus, p.drift_len).curve(sw, sd)


def fit_noise(p, n_dev=100):
    fits = []
    mus = _nominal_periods(p, range(500, 500 + max(n_dev, 100)))
    SM = SteadinessModel(mus, p.drift_len)
    for b in range(TABLE2.shape[0]):
        target = TABLE2[b]

        def loss(x):
            sw, sd = math.exp(x[0]), math.exp(x[1])
            return float(np.sum((SM.curve(sw, sd) - target) ** 2))
        best = None
        for x0 in ([math.log(20), math.log(1)], [math.log(40), math.log(3)], [math.log(10), math.log(0.3)],
                   [math.log(30), math.log(8)]):
            r = minimize(loss, x0, method="Nelder-Mead", options=dict(xatol=1e-3, fatol=1e-4, maxiter=400))
            if best is None or r.fun < best.fun:
                best = r
        sw, sd = math.exp(best.x[0]), max(math.exp(best.x[1]), 0.05)
        fits.append(dict(board=b + 1, sigma_w_ns=sw, sigma_d_ns=sd, rmse=math.sqrt(best.fun / len(A_LIST)),
                         curve=SM.curve(sw, sd).tolist()))
    lib = [[f["sigma_w_ns"], f["sigma_d_ns"]] for f in fits]
    return fits, dict(noise_library=lib,
                      sigma_w_ns=float(np.median([x[0] for x in lib])),
                      sigma_d_ns=float(np.median([x[1] for x in lib])))


# ------------------------------------------------------------------ stage 4
def reliability_curve(p, n_dev=30, A=1000, seed=0):
    """Mean RL (Eq. 13) over the 6 non-nominal temperatures, for each kept
    fraction of pairs, averaged over n_dev twin devices (pair-level expectation
    of the paper's 128-bit challenges)."""
    rng = np.random.default_rng(seed)
    out = np.zeros(len(KEEP))
    for s in range(n_dev):
        d = TwinDevice(p, 2000 + s)
        noise = math.sqrt(d.sigma_w ** 2 / A + d.sigma_d ** 2 * _drift_var_factor(A, p.drift_len))
        PT = {T: sum(d.phases_ns(temp_c=T)) + noise * rng.standard_normal(p.n_pins) for T in TEMPS}
        i, j = np.triu_indices(p.n_pins, 1)
        gap = np.abs(PT[25][i] - PT[25][j])
        order = np.argsort(-gap)
        for k, f in enumerate(KEEP):
            sel = order[:int(round(f * len(gap)))]
            ii, jj = i[sel], j[sel]
            ref = PT[25][ii] > PT[25][jj]
            flips = [np.mean((PT[T][ii] > PT[T][jj]) != ref) for T in TEMPS if T != 25]
            out[k] += 100 * (1 - np.mean(flips))
    return out / n_dev


def fit_temperature(p):
    target = 0.5 * (np.array(REL["PUF5"]) + np.array(REL["PUF3"]))
    grid = np.linspace(2e-6, 8e-5, 40)
    err = [float(np.sum((reliability_curve(p.replace(a_sigma=g)) - target) ** 2)) for g in grid]
    g0 = grid[int(np.argmin(err))]
    fine = np.linspace(max(1e-6, g0 - 3e-6), g0 + 3e-6, 13)
    err2 = [float(np.sum((reliability_curve(p.replace(a_sigma=g), n_dev=150) - target) ** 2)) for g in fine]
    return float(fine[int(np.argmin(err2))])


# ------------------------------------------------------------------ stage 5
def lr_raw(p, n_dev=12, n_chal=1500):
    from pufkit import metrics as M
    return 100 * float(np.mean([M.ml_attacks(sum(TwinDevice(p, 4000 + s).phases_ns()), p.n_pins,
                                             n_chal=n_chal)["lr_raw_word_bits"] for s in range(n_dev)]))


def fit_bank(p, target=64.15):
    """The paper's LR on raw 10-bit challenge words can only exploit a link
    between pin INDEX and period, i.e. spatial structure (header/bank). Its
    64.15 % therefore calibrates the bank-offset size."""
    grid = np.array([0.0, 0.25, 0.5, 0.75, 1.0, 1.5, 2.0, 3.0]) * 1e-3
    acc = np.array([lr_raw(p.replace(sigma_bank=g)) for g in grid])
    k = int(np.argmin(np.abs(acc - target)))
    return float(grid[k]), dict(grid_mV=(grid * 1e3).tolist(), lr_acc=acc.tolist())


# ------------------------------------------------------------------ consistency check
def consistency_check(p, n_dev=40):
    """Table 2 vs Figs. 9-12 under the paper's own Gaussian model (Eq. 11-12):
    which single-measurement sigma does each published result require?"""
    from pufkit import metrics as M
    mus = _nominal_periods(p, range(600, 600 + n_dev))
    ch = M.gen_challenges(1000, 128, p.n_pins, seed=1)

    def S1(sig):
        return float(np.mean([steadiness_analytic(m, sig, 0.0, 1, p.drift_len) for m in mus]))

    def acc(sig, A):
        return float(np.mean([M.acceptable_crp_curve(m, np.full(p.n_pins, sig), ch, A, [1e-7])[0]
                              for m in mus[:10]]))
    s_tab = brentq(lambda s: S1(s) - TABLE2[:, 0].mean(), 0.1, 500)
    s_fig = brentq(lambda s: acc(s, 1) - 15.0, 0.01, 50)
    return dict(sigma_from_table2_ns=s_tab, acc_A1_at_that=acc(s_tab, 1), acc_A1000_at_that=acc(s_tab, 1000),
                sigma_from_figs9_12_ns=s_fig, steadiness_A1_at_that=S1(s_fig),
                acc_A1000_at_fig_sigma=acc(s_fig, 1000), ratio=s_tab / s_fig,
                pin_spread_ns=float(np.mean(mus.std(1))), counter_lsb_ns=p.tick_ns)


# ------------------------------------------------------------------ driver
def calibrate(verbose=True):
    p = TwinParams()
    log = {}
    p = p.replace(a_mean=float(np.mean(FIG13_LAMBDA) / TARGETS["mean_period_us"]))
    w = fit_width(p)
    p = p.replace(v_width=w)
    cv = float(np.std(FIG13_MU, ddof=1) / np.mean(FIG13_MU))
    sv = fit_sigma_v(p, cv)
    p = p.replace(sigma_v=sv)
    # re-centre the width now that mismatch exists (mean of ln is not ln of mean)
    for _ in range(3):
        meanP = _nominal_periods(p, range(40)).mean() / 1000
        p = p.replace(v_width=p.v_width * (TARGETS["mean_period_us"] / meanP))
    if verbose:
        print(f"stage 1-2: width {p.v_width*1e3:.1f} mV, sigma_v {p.sigma_v*1e3:.2f} mV (pin CV {cv*100:.2f} %), "
              f"a_mean {p.a_mean:.3e}")
    # stage 5 first: spatial structure from the LR result, then re-fit sigma_v with it
    sb, log["bank_fit"] = fit_bank(p)
    p = p.replace(sigma_bank=sb)
    p = p.replace(sigma_v=fit_sigma_v(p, cv))
    for _ in range(3):
        meanP = _nominal_periods(p, range(40)).mean() / 1000
        p = p.replace(v_width=p.v_width * (TARGETS["mean_period_us"] / meanP))
    if verbose:
        print(f"stage 5: sigma_bank {sb*1e3:.2f} mV (LR raw-word vs bank offset: "
              f"{np.round(log['bank_fit']['lr_acc'], 1)}); sigma_v re-fit {p.sigma_v*1e3:.2f} mV")
    fits, noise = fit_noise(p)
    p = p.replace(**noise)
    log["noise_fits"] = fits
    if verbose:
        for f in fits:
            print(f"stage 3: board {f['board']}: sigma_w {f['sigma_w_ns']:.1f} ns, sigma_d {f['sigma_d_ns']:.2f} ns, "
                  f"RMSE {f['rmse']:.2f} %-points")
    a_sig = fit_temperature(p)
    p = p.replace(a_sigma=a_sig)
    log["reliability_twin"] = reliability_curve(p, n_dev=100).tolist()
    if verbose:
        print(f"stage 4: a_sigma {a_sig:.2e} -> RL {np.round(log['reliability_twin'], 2)}")
    log["consistency"] = consistency_check(p)
    if verbose:
        c = log["consistency"]
        print(f"consistency: Table 2 needs sigma {c['sigma_from_table2_ns']:.1f} ns, Figs. 9-12 need "
              f"{c['sigma_from_figs9_12_ns']:.2f} ns (x{c['ratio']:.0f})")
    return p, log


def save(p, log, path):
    from dataclasses import asdict
    with open(path, "w") as f:
        json.dump(dict(params=asdict(p), log=log, targets=TARGETS), f, indent=2)


def load(path):
    with open(path) as f:
        d = json.load(f)
    return TwinParams(**d["params"]), d.get("log", {})
