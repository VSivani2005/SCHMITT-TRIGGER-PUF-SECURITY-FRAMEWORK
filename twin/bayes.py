"""V9 -- Bayesian calibration, model comparison and model discrepancy.

    y_paper = f(theta) + delta + eps

f      digital-twin prediction (closed-form steadiness from simulated pin-gap
       sets; reliability from a precomputed emulator grid)
delta  model discrepancy, N(0, sigma_delta^2) per data block, sigma_delta
       learned (half-normal prior): a mismatch between paper and model is
       absorbed here instead of distorting physical parameters
eps    reporting / sampling uncertainty of the published numbers (fixed)

Model variants
  base        independent V_H/V_L mismatch, white + slow-drift noise, Gaussian
  corr        + correlated V_H/V_L mismatch (rho_HL free)
  white       white noise only (no slow drift)
  heavy       base with Student-t white noise (nu free)

Data used for fitting: Table 2 (5 boards x 6 averaging levels) and the
reliability-vs-kept-pairs curves of PUF#3 and PUF#5 (Fig. 14).
Held-out tests: (i) fit A <= 50, predict A >= 100; (ii) fit PUF#3, predict PUF#5.
Discrepancy check: the acceptable-CRP fractions of Figs. 9-12, never fitted.

Approximations (stated): pin gaps scale linearly with the mismatch scale x
(V3 showed joint scaling changes Table 2 by <= 0.03 points); with Student-t
noise the average of A samples is modelled as Student-t with nu*A degrees of
freedom and matched variance; reliability depends on the temperature spread
relative to x only.
"""
import math
import time

import numpy as np
from scipy.special import ndtr, stdtr
from scipy.stats import chi2

from . import calibrate as C
from .physics import TwinDevice

SE_T2, SE_REL = 0.25, 0.20                     # eps: reporting/sampling uncertainty (points)
RHO_GRID = (-0.6, -0.3, 0.0, 0.3, 0.6, 0.85)
NAMES_BASE = ["log_sw1", "log_sw2", "log_sw3", "log_sw4", "log_sw5",
              "log_sd1", "log_sd2", "log_sd3", "log_sd4", "log_sd5",
              "log_x", "log_atheta", "log_sdelta_T2", "log_sdelta_rel"]


class Forward:
    """Precomputed pieces of f(theta)."""

    def __init__(self, p, n_dev=40, max_gaps=800, quick=False):
        self.p = p
        self.L = p.drift_len
        self.g = np.array([C._drift_var_factor(A, self.L) for A in C.A_LIST])
        self.A = np.array(C.A_LIST, float)
        self.gaps = {}
        for rho in RHO_GRID + (p.rho_hl,):
            q = p.replace(rho_hl=rho)
            mus = C._nominal_periods(q, range(500, 500 + (20 if quick else n_dev)))
            i, j = np.triu_indices(mus.shape[1], 1)
            gp = np.abs(mus[:, i] - mus[:, j]).ravel()
            self.gaps[rho] = gp[:: max(1, len(gp) // max_gaps)]
        rng = np.random.default_rng(11)
        base = self.gaps[p.rho_hl]
        self.crp_idx = rng.integers(len(base), size=(300, 128))   # 300 CRPs x 128 pairs, fixed
        grid = np.exp(np.linspace(np.log(2e-6), np.log(1.2e-4), 14 if quick else 28))
        self.a_grid = np.log(grid)
        self.rel_grid = np.array([C.reliability_curve(p.replace(a_sigma=a), n_dev=80 if quick else 200) for a in grid])

    def gaps_at(self, rho):
        if rho is None:
            return [(1.0, self.gaps[self.p.rho_hl])]
        r = float(np.clip(rho, RHO_GRID[0], RHO_GRID[-1]))
        k = np.searchsorted(RHO_GRID, r)
        if k == 0:
            return [(1.0, self.gaps[RHO_GRID[0]])]
        lo, hi = RHO_GRID[k - 1], RHO_GRID[min(k, len(RHO_GRID) - 1)]
        w = (r - lo) / (hi - lo) if hi > lo else 0.0
        return [(1 - w, self.gaps[lo]), (w, self.gaps[hi])]

    def steadiness(self, sw, sd, x, rho=None, nu=None, A_idx=None):
        """Board curve over A (6 values) -> steadiness (%)."""
        idx = np.arange(6) if A_idx is None else np.asarray(A_idx)
        var = sw ** 2 / self.A[idx] + sd ** 2 * self.g[idx]
        out = np.zeros(len(idx))
        for wgt, gp in self.gaps_at(rho):
            if wgt == 0:
                continue
            z = (x * gp)[None, :] / np.sqrt(2 * var)[:, None]
            if nu is None:
                pp = ndtr(z)
            else:
                df = nu * self.A[idx]
                scale = np.sqrt((df - 2) / df)[:, None]
                pp = stdtr(df[:, None], z / scale)
            out += wgt * 100 * (1 + np.mean(np.log2(np.maximum(pp, 1e-300)), 1))
        return out

    def reliability(self, log_atheta):
        a = np.clip(log_atheta, self.a_grid[0], self.a_grid[-1])
        return np.array([np.interp(a, self.a_grid, self.rel_grid[:, k]) for k in range(self.rel_grid.shape[1])])

    def acceptable(self, sw, sd, x, A, thr=1e-7, rho=None):
        """Paper's acceptable-CRP fraction (Figs. 9-12): 128-bit CRPs whose
        probability of any bit error, 1 - prod(1 - p_bit), is <= thr."""
        k = C.A_LIST.index(A)
        s = math.sqrt(sw ** 2 / A + sd ** 2 * self.g[k])
        gp = self.gaps[self.p.rho_hl][self.crp_idx] * x
        pe = ndtr(-gp / (math.sqrt(2) * s))
        p_crp = -np.expm1(np.sum(np.log1p(-np.minimum(pe, 1 - 1e-16)), 1))
        return 100 * float(np.mean(p_crp <= thr))


class Model:
    def __init__(self, kind, fw, fit_T2_idx=None, fit_rel=("PUF3", "PUF5")):
        self.kind, self.fw = kind, fw
        self.names = list(NAMES_BASE)
        if kind == "white":
            self.names = [n for n in self.names if not (n.startswith("log_sd") and not n.startswith("log_sdelta"))]
        if kind == "corr":
            self.names.append("z_rho")
        if kind == "heavy":
            self.names.append("log_nu_m2")
        self.T2_idx = np.arange(6) if fit_T2_idx is None else np.asarray(fit_T2_idx)
        self.fit_rel = fit_rel
        self.x_obs_cv = float(np.std(C.FIG13_MU, ddof=1) / np.mean(C.FIG13_MU))

    def unpack(self, th):
        d = dict(zip(self.names, th))
        sw = np.exp([d[f"log_sw{b}"] for b in range(1, 6)])
        sd = np.exp([d[f"log_sd{b}"] for b in range(1, 6)]) if self.kind != "white" else np.full(5, 1e-3)
        rho = 0.9 * math.tanh(d["z_rho"]) if self.kind == "corr" else None
        nu = 2 + math.exp(d["log_nu_m2"]) if self.kind == "heavy" else None
        return dict(sw=sw, sd=sd, x=math.exp(d["log_x"]), la=d["log_atheta"],
                    sT=math.exp(d["log_sdelta_T2"]), sR=math.exp(d["log_sdelta_rel"]), rho=rho, nu=nu)

    def log_prior(self, th):
        d = dict(zip(self.names, th))
        lp = 0.0
        for b in range(1, 6):
            lp += -0.5 * ((d[f"log_sw{b}"] - math.log(35)) / 1.0) ** 2
            if self.kind != "white":
                lp += -0.5 * ((d[f"log_sd{b}"] - math.log(1.0)) / 1.5) ** 2
        x = math.exp(d["log_x"])                             # sigma_v scale from a CV of 3 pin means
        Q = 2.0 / x ** 2
        if not 1e-6 < Q < 200:
            return -np.inf
        lp += chi2.logpdf(Q, 2) + math.log(4.0 / x ** 2)
        lp += -0.5 * ((d["log_atheta"] - math.log(1.3e-5)) / 1.5) ** 2
        for k in ("log_sdelta_T2", "log_sdelta_rel"):         # half-normal(1) on sigma_delta
            s = math.exp(d[k])
            lp += -0.5 * s ** 2 + d[k]
        if self.kind == "corr":
            lp += math.log(max(1 - math.tanh(d["z_rho"]) ** 2, 1e-300))
        if self.kind == "heavy":
            lp += -0.5 * ((d["log_nu_m2"] - math.log(8)) / 1.0) ** 2
        return lp

    def pointwise(self, th, T2_idx=None, rel=None):
        """Log-likelihood per data point (Table 2 points, then reliability points)."""
        u = self.unpack(th)
        T2_idx = self.T2_idx if T2_idx is None else T2_idx
        rel = self.fit_rel if rel is None else rel
        out = []
        vT = SE_T2 ** 2 + u["sT"] ** 2
        for b in range(5):
            f = self.fw.steadiness(u["sw"][b], u["sd"][b], u["x"], u["rho"], u["nu"], T2_idx)
            y = C.TABLE2[b][T2_idx]
            out.extend(-0.5 * (y - f) ** 2 / vT - 0.5 * math.log(2 * math.pi * vT))
        fr = self.fw.reliability(u["la"])
        vR = SE_REL ** 2 + u["sR"] ** 2
        for brd in rel:
            y = np.array(C.REL[brd])
            out.extend(-0.5 * (y - fr) ** 2 / vR - 0.5 * math.log(2 * math.pi * vR))
        return np.array(out)

    def log_post(self, th):
        lp = self.log_prior(th)
        if not np.isfinite(lp):
            return -np.inf
        ll = self.pointwise(th).sum()
        return lp + ll if np.isfinite(ll) else -np.inf

    def start(self, p, rng, W):
        base = {}
        for b, (sw, sd) in enumerate(p.noise_library, 1):
            base[f"log_sw{b}"] = math.log(sw)
            base[f"log_sd{b}"] = math.log(max(sd, 0.05))
        base.update(log_x=0.0, log_atheta=math.log(p.a_sigma), log_sdelta_T2=math.log(0.5),
                    log_sdelta_rel=math.log(0.3), z_rho=0.0, log_nu_m2=math.log(8))
        x0 = np.array([base[n] for n in self.names])
        return x0 + 0.05 * rng.standard_normal((W, len(x0)))


def ensemble_sampler(logp, x0, steps, rng, a=2.0, de_frac=0.0):
    """Affine-invariant ensemble sampler (Goodman & Weare 2010). Each update is a
    stretch move, or with probability de_frac a differential-evolution move
    (ter Braak 2006; gamma = 2.38/sqrt(2D), occasionally 1 for mode jumps)."""
    W, D = x0.shape
    x = x0.copy()
    lp = np.array([logp(v) for v in x])
    chain = np.empty((steps, W, D))
    acc = 0
    half = W // 2
    g0 = 2.38 / math.sqrt(2 * D)
    for s in range(steps):
        for first in (True, False):
            S = np.arange(half) if first else np.arange(half, W)
            O = np.arange(half, W) if first else np.arange(half)
            for k in S:
                if de_frac and rng.random() < de_frac:
                    j1, j2 = rng.choice(O, 2, replace=False)
                    g = 1.0 if rng.random() < 0.1 else g0
                    y = x[k] + g * (x[j1] - x[j2]) + 1e-5 * rng.standard_normal(D)
                    ly = logp(y)
                    ok = np.log(rng.random()) < ly - lp[k]
                else:
                    j = rng.choice(O)
                    z = ((a - 1) * rng.random() + 1) ** 2 / a
                    y = x[j] + z * (x[k] - x[j])
                    ly = logp(y)
                    ok = np.log(rng.random()) < (D - 1) * math.log(z) + ly - lp[k]
                if ok:
                    x[k], lp[k] = y, ly
                    acc += 1
        chain[s] = x
    return chain, acc / (steps * W)


def _diagnose(chain, burn, W):
    c = chain[burn:]
    n = c.shape[0] // 2
    parts = np.concatenate([c[:n], c[n:2 * n]], 1)
    Wv = parts.var(0, ddof=1).mean(0)
    Bv = n * parts.mean(0).var(0, ddof=1)
    rhat = np.sqrt(((n - 1) / n * Wv + Bv / n) / np.maximum(Wv, 1e-300))
    taus = np.array([autocorr_time(c[:, :, i]) for i in range(c.shape[2])])
    ess = c.shape[0] * W / taus
    conv = bool(rhat.max() <= RHAT_MAX and ess.min() >= ESS_MIN and c.shape[0] >= TAU_MULT * taus.max())
    return dict(rhat=rhat, taus=taus, ess=ess, converged=conv)


RHAT_MAX, ESS_MIN, TAU_MULT = 1.1, 400, 20     # convergence rule (all three must hold)


def fit(model, p, steps=1500, burn=500, walkers=None, seed=0, max_steps=None):
    """Ensemble MCMC. With max_steps the chain is extended in blocks of `steps`
    until _diagnose() says converged (walker-split R-hat <= 1.1, min ESS >= 400,
    >= 20 autocorrelation times after burn-in) or max_steps is reached; burn-in
    is then a quarter of the chain."""
    rng = np.random.default_rng(seed)
    W = walkers or max(2 * len(model.names) + 2, 24)
    W += W % 2
    t0 = time.time()
    chain, acc = ensemble_sampler(model.log_post, model.start(p, rng, W), steps, rng)
    while max_steps and len(chain) < max_steps:
        if _diagnose(chain, max(burn, len(chain) // 4), W)["converged"]:
            break
        more, acc2 = ensemble_sampler(model.log_post, chain[-1], min(steps, max_steps - len(chain)), rng)
        acc = (acc * len(chain) + acc2 * len(more)) / (len(chain) + len(more))
        chain = np.concatenate([chain, more])
    if max_steps:
        burn = max(burn, len(chain) // 4)
    steps = len(chain)
    post = chain[burn:].reshape(-1, len(model.names))
    d = _diagnose(chain, burn, W)
    return dict(post=post, acc=acc, seconds=time.time() - t0, rhat_max=float(d["rhat"].max()), walkers=W,
                steps=steps, burn=burn, tau_max=float(d["taus"].max()), ess_min=float(d["ess"].min()),
                converged=d["converged"], tau=dict(zip(model.names, map(float, d["taus"]))),
                rhat=dict(zip(model.names, map(float, d["rhat"]))))


def autocorr_time(x, c=5.0):
    """Integrated autocorrelation time of an ensemble trace x[step, walker]
    (walker-averaged autocorrelation, Sokal automatic window)."""
    x = x - x.mean(0)
    n = x.shape[0]
    f = np.fft.rfft(x, 2 * n, axis=0)
    ac = np.fft.irfft(f * np.conj(f), axis=0)[:n].mean(1)
    if ac[0] <= 0:
        return 1.0
    t = 2 * np.cumsum(ac / ac[0]) - 1
    win = np.arange(n) >= c * t
    return float(t[np.argmax(win)] if win.any() else t[-1])


def waic(model, post, n_draw=400, seed=0):
    rng = np.random.default_rng(seed)
    S = post[rng.choice(len(post), min(n_draw, len(post)), replace=False)]
    ll = np.array([model.pointwise(s) for s in S])
    lppd = np.sum(np.log(np.mean(np.exp(ll - ll.max(0)), 0)) + ll.max(0))
    pw = np.sum(ll.var(0, ddof=1))
    return dict(waic=float(-2 * (lppd - pw)), lppd=float(lppd), p_waic=float(pw))


def heldout_elpd(model_full, post, T2_idx, rel, n_draw=400, seed=0):
    rng = np.random.default_rng(seed)
    S = post[rng.choice(len(post), min(n_draw, len(post)), replace=False)]
    ll = np.array([model_full.pointwise(s, T2_idx=T2_idx, rel=rel) for s in S])
    return float(np.sum(np.log(np.mean(np.exp(ll - ll.max(0)), 0)) + ll.max(0))), int(ll.shape[1])


def posterior_summary(model, post):
    rows = {}
    for j, n in enumerate(model.names):
        v = post[:, j]
        rows[n] = dict(mean=float(v.mean()), sd=float(v.std()), ci95=[float(np.quantile(v, 0.025)), float(np.quantile(v, 0.975))])
    phys = []
    for s in post[:: max(1, len(post) // 2000)]:
        u = model.unpack(s)
        phys.append(np.concatenate([u["sw"], u["sd"], [u["x"], math.exp(u["la"]) * u["x"], u["sT"], u["sR"],
                                                       u["rho"] if u["rho"] is not None else np.nan,
                                                       u["nu"] if u["nu"] is not None else np.nan]]))
    phys = np.array(phys)
    pn = [f"sigma_w{b} (ns)" for b in range(1, 6)] + [f"sigma_d{b} (ns)" for b in range(1, 6)] + \
         ["sigma_v scale x", "a_sigma (abs)", "sigma_delta Table2", "sigma_delta reliability", "rho_HL", "nu"]
    prow = {}
    for j, n in enumerate(pn):
        v = phys[:, j]
        if np.all(np.isnan(v)):
            continue
        prow[n] = dict(median=float(np.nanmedian(v)), ci95=[float(np.nanquantile(v, 0.025)), float(np.nanquantile(v, 0.975))])
    corr = np.corrcoef(post.T)
    return dict(params=rows, physical=prow, corr=corr.tolist(), names=model.names)


def predictive(model, post, n_draw=300, seed=1):
    rng = np.random.default_rng(seed)
    S = post[rng.choice(len(post), min(n_draw, len(post)), replace=False)]
    T2 = np.zeros((len(S), 5, 6))
    REL = np.zeros((len(S), 5))
    acc1, acc1000 = [], []
    for k, s in enumerate(S):
        u = model.unpack(s)
        for b in range(5):
            T2[k, b] = model.fw.steadiness(u["sw"][b], u["sd"][b], u["x"], u["rho"], u["nu"]) + \
                rng.normal(0, math.sqrt(SE_T2 ** 2 + u["sT"] ** 2), 6)
        REL[k] = model.fw.reliability(u["la"]) + rng.normal(0, math.sqrt(SE_REL ** 2 + u["sR"] ** 2), 5)
        acc1.append(np.mean([model.fw.acceptable(u["sw"][b], u["sd"][b], u["x"], 1, rho=u["rho"]) for b in range(5)]))
        acc1000.append(np.mean([model.fw.acceptable(u["sw"][b], u["sd"][b], u["x"], 1000, rho=u["rho"]) for b in range(5)]))
    q = lambda a: dict(q05=np.quantile(a, 0.05, axis=0).tolist(), median=np.median(a, axis=0).tolist(),
                       q95=np.quantile(a, 0.95, axis=0).tolist())
    # discrepancy flags: published value vs posterior predictive (two-sided tail probability)
    flags = []
    for b in range(5):
        for a in range(6):
            v = T2[:, b, a]
            tail = 2 * min(np.mean(v <= C.TABLE2[b, a]), np.mean(v >= C.TABLE2[b, a]))
            flags.append(dict(quantity=f"Table 2 board {b+1}, A={C.A_LIST[a]}", paper=float(C.TABLE2[b, a]),
                              pred_median=float(np.median(v)), tail_p=float(tail), flagged=bool(tail < 0.01)))
    for brd in ("PUF3", "PUF5"):
        for k, keep in enumerate(C.KEEP):
            v = REL[:, k]
            y = C.REL[brd][k]
            tail = 2 * min(np.mean(v <= y), np.mean(v >= y))
            flags.append(dict(quantity=f"reliability {brd}, keep {int(keep*100)}%", paper=float(y),
                              pred_median=float(np.median(v)), tail_p=float(tail), flagged=bool(tail < 0.01)))
    for name, v, y in (("acceptable CRPs @1e-7, A=1 (Fig. 9-12, not fitted)", np.array(acc1), 15.0),
                       ("acceptable CRPs @1e-7, A=1000 (Fig. 9-12, not fitted)", np.array(acc1000), 92.0)):
        tail = 2 * min(np.mean(v <= y), np.mean(v >= y))
        flags.append(dict(quantity=name, paper=y, pred_median=float(np.median(v)),
                          pred_q95=float(np.quantile(v, 0.95)), tail_p=float(tail), flagged=bool(tail < 0.01)))
    return dict(T2=q(T2), REL=q(REL), flags=flags)


def to_params(model, s, p):
    u = model.unpack(s)
    upd = dict(sigma_v=p.sigma_v * u["x"], a_sigma=math.exp(u["la"]) * u["x"],
               noise_library=[[float(u["sw"][b]), float(max(u["sd"][b], 0.05))] for b in range(5)])
    if u["rho"] is not None:
        upd["rho_hl"] = float(u["rho"])
    if u["nu"] is not None:
        upd["noise_df"] = float(u["nu"])
    return p.replace(**upd)


def conclusion_sensitivity(model, post, p, cfg, n_draw=12, seed=2, quick=False):
    from . import validation_plus as VP
    from .uq import summarise
    rng = np.random.default_rng(seed)
    S = post[rng.choice(len(post), min(n_draw, len(post)), replace=False)]
    outs = {}
    for s in S:
        q = to_params(model, s, p)
        o = {**VP._physics(q, quick, m=4 if quick else 6), **VP._key(q, cfg, m=4 if quick else 6,
                                                                    trials=8 if quick else 15, n_ent=24)}
        for k in ("supply_excess_P", "temp_excess_P", "ranking_attack_acc", "robust_worst_fail_env", "bits_typical"):
            outs.setdefault(k, []).append(o[k])
    return {k: summarise(v) for k, v in outs.items()}


_JOB = {}


def _fit_kind(kind):
    p, cfg, quick, fw = _JOB["p"], _JOB["cfg"], _JOB["quick"], _JOB["fw"]
    steps, burn = (300, 100) if quick else (8000, 2000)
    mx, hmx = (None, None) if quick else (48000, 16000)
    m = Model(kind, fw)
    f = fit(m, p, steps=steps, burn=burn, seed=1, max_steps=mx)
    # held-out (i): fit A <= 50, predict A >= 100
    m1 = Model(kind, fw, fit_T2_idx=[0, 1, 2])
    f1 = fit(m1, p, steps=steps // 2 + 100, burn=burn // 2, seed=2, max_steps=hmx)
    e1, n1 = heldout_elpd(m, f1["post"], T2_idx=np.array([3, 4, 5]), rel=())
    # held-out (ii): fit PUF#3 reliability (+ all Table 2), predict PUF#5
    m2 = Model(kind, fw, fit_rel=("PUF3",))
    f2 = fit(m2, p, steps=steps // 2 + 100, burn=burn // 2, seed=3, max_steps=hmx)
    e2, n2 = heldout_elpd(m, f2["post"], T2_idx=np.array([], int), rel=("PUF5",))
    slow = sorted(f["tau"], key=lambda k: -f["tau"][k])[:3]
    return kind, dict(names=m.names, acceptance=f["acc"], rhat_max=f["rhat_max"], tau_max=f["tau_max"],
                      ess_min=f["ess_min"], converged=f["converged"], seconds=f["seconds"], steps=f["steps"],
                      burn=f["burn"], slowest_params={k: dict(tau=f["tau"][k], rhat=f["rhat"][k]) for k in slow},
                      heldout_fits=[dict(steps=g["steps"], rhat_max=g["rhat_max"], ess_min=g["ess_min"],
                                         converged=g["converged"]) for g in (f1, f2)],
                      waic=waic(m, f["post"]), heldout_A_ge_100=dict(elpd=e1, points=n1),
                      heldout_PUF5=dict(elpd=e2, points=n2), summary=posterior_summary(m, f["post"]),
                      predictive=predictive(m, f["post"], n_draw=100 if quick else 300),
                      sensitivity=conclusion_sensitivity(m, f["post"], p, cfg, n_draw=4 if quick else 12, quick=quick),
                      draws=f["post"][:: max(1, len(f["post"]) // 1000)].tolist())


def v9_bayes(p, cfg, quick=False, workers=2):
    """Four model variants, fitted in parallel processes (results do not depend
    on scheduling: every fit has its own fixed seed)."""
    t0 = time.time()
    _JOB.update(p=p, cfg=cfg, quick=quick, fw=Forward(p, quick=quick))
    kinds = ("heavy", "base", "corr", "white")                 # slowest first
    if workers > 1:
        import multiprocessing as mp
        with mp.get_context("fork").Pool(workers) as pool:
            out = dict(pool.map(_fit_kind, kinds, chunksize=1))
    else:
        out = dict(map(_fit_kind, kinds))
    res = {k: out[k] for k in ("base", "corr", "white", "heavy")}
    conv = [k for k, r in res.items() if r["converged"]]
    best = min(conv or res, key=lambda k: res[k]["waic"]["waic"])
    return dict(models=res, best_by_waic=best, best_among_converged=bool(conv), se_T2=SE_T2, se_rel=SE_REL,
                rule=dict(rhat_max=RHAT_MAX, ess_min=ESS_MIN, tau_mult=TAU_MULT),
                status="validated posterior" if len(conv) == len(res) else "exploratory",
                seconds=time.time() - t0)
