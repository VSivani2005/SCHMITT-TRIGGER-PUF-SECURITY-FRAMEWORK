"""Statistical validation beyond "the fit matches".

Without hardware, a twin cannot be shown to describe UNMEASURED physical
devices. It can, however, be tested in ways that could have failed. Each test
below is one of those, and states what it can and cannot establish.

V1 held-out averaging levels   fit noise on A in {1,10,50}, predict A in {100,500,1000}
                               (and leave-one-A-out), for three noise models
V2 cross-board reliability     fit temperature spread on PUF#3, predict PUF#5 and vice versa
V3 identifiability             synthetic "papers" generated from known parameters, run
                               through the same estimators and fit: what is recovered,
                               and what only as a ratio
V4 sigma_v profile             sigma_v rests on 3 pin means (Fig. 13). Re-calibrate
                               everything for sigma_v x {0.5..2} and re-test conclusions
V5 held-out predictive check   only metrics NOT used in fitting, coverage vs. binomial
V6 global sensitivity          Latin hypercube over all unconstrained physics; fraction
                               of the space in which each headline conclusion holds;
                               partial rank correlations
V7 noise misspecification      Student-t white jitter (same variance): do key-generation
                               conclusions survive heavy tails?
"""
import math

import numpy as np
from scipy.optimize import minimize
from scipy.stats import binom, chi2, rankdata

from pufkit import metrics as M
from . import calibrate as C
from . import experiments as E
from .physics import TwinDevice


# ---------------------------------------------------------------- V1
def _fit_curve(p, target, A_idx, mus, model, k=None):
    A_sub = [C.A_LIST[k] for k in A_idx]
    SM = mus if isinstance(mus, C.SteadinessModel) else C.SteadinessModel(mus, p.drift_len)

    def curve(sw, sd, As):
        return SM.curve(sw, sd, list(As), k=k)

    def unpack(x):
        if model == "white+drift":
            return math.exp(x[0]), math.exp(x[1])
        if model == "white only":
            return math.exp(x[0]), 0.0
        return 1e-6, math.exp(x[0])                       # drift only

    def loss(x):
        sw, sd = unpack(x)
        return float(np.sum((curve(sw, sd, A_sub) - target[A_idx]) ** 2))
    starts = {"white+drift": ([3.0, 0.0], [3.7, 1.1], [2.3, -1.2], [3.4, 2.0]),
              "white only": ([2.3], [3.0], [3.7], [4.2]), "drift only": ([0.0], [1.0], [2.0], [3.0])}[model]
    best = min((minimize(loss, x0, method="Nelder-Mead", options=dict(xatol=1e-3, fatol=1e-5, maxiter=600))
                for x0 in starts), key=lambda r: r.fun)
    sw, sd = unpack(best.x)
    return sw, sd, curve(sw, sd, C.A_LIST)


def v1_holdout_averaging(p, n_dev=60):
    """What it shows: the white+drift noise model extrapolates from few-period
    averages (A <= 50) to long averages (A >= 100), which it was not given.
    What it cannot show: that the same holds on boards other than the paper's."""
    mus = C.SteadinessModel(C._nominal_periods(p, range(500, 500 + n_dev)), p.drift_len)
    train, test = [0, 1, 2], [3, 4, 5]
    rows = []
    for model in ("white+drift", "white only", "drift only"):
        ext, loo = [], []
        for b in range(C.TABLE2.shape[0]):
            tgt = C.TABLE2[b]
            _, _, cur = _fit_curve(p, tgt, train, mus, model)
            ext.append(cur[test] - tgt[test])
            for k in range(len(C.A_LIST)):                  # leave-one-A-out
                _, _, cur = _fit_curve(p, tgt, [j for j in range(len(C.A_LIST)) if j != k], mus, model)
                loo.append(cur[k] - tgt[k])
        ext = np.array(ext)
        rows.append(dict(model=model, extrap_rmse=float(np.sqrt(np.mean(ext ** 2))),
                         extrap_max_abs=float(np.max(np.abs(ext))),
                         extrap_rmse_per_board=np.sqrt(np.mean(ext ** 2, 1)).tolist(),
                         loo_rmse=float(np.sqrt(np.mean(np.square(loo))))))
    return rows


# ---------------------------------------------------------------- V2
def _fit_asigma(p, target, n_dev=60):
    grid = np.linspace(2e-6, 8e-5, 40)
    err = [float(np.sum((C.reliability_curve(p.replace(a_sigma=g), n_dev=n_dev) - target) ** 2)) for g in grid]
    g0 = grid[int(np.argmin(err))]
    fine = np.linspace(max(1e-6, g0 - 3e-6), g0 + 3e-6, 13)
    err2 = [float(np.sum((C.reliability_curve(p.replace(a_sigma=g), n_dev=150) - target) ** 2)) for g in fine]
    return float(fine[int(np.argmin(err2))])


def v2_cross_board_reliability(p):
    """Fit the temperature-coefficient spread on one published board, predict
    the other board's reliability-vs-kept-pairs curve."""
    rows = []
    for fit_on, pred_on in (("PUF3", "PUF5"), ("PUF5", "PUF3")):
        a = _fit_asigma(p, np.array(C.REL[fit_on]))
        cur = C.reliability_curve(p.replace(a_sigma=a), n_dev=200)
        ins = cur - np.array(C.REL[fit_on])
        out = cur - np.array(C.REL[pred_on])
        rows.append(dict(fit_on=fit_on, predict=pred_on, a_sigma=a, curve=cur.tolist(),
                         in_sample_rmse=float(np.sqrt(np.mean(ins ** 2))),
                         out_of_sample_rmse=float(np.sqrt(np.mean(out ** 2))),
                         board_to_board_rmse=float(np.sqrt(np.mean((np.array(C.REL["PUF3"]) -
                                                                    np.array(C.REL["PUF5"])) ** 2)))))
    return rows


# ---------------------------------------------------------------- V3
def _mc_table2(d, ch, reps):
    """Steadiness vs A measured exactly as the paper does (repeated responses
    from averaged periods), on simulated measurements of device d."""
    out = []
    for A in C.A_LIST:
        r = reps
        big = d.measure(A * r)[1]
        out.append(M.steadiness_vs_averaging(big, ch, A_list=(A,), max_reps=r)[A]["steadiness"])
    return np.array(out)


def v3_identifiability(p, n_cases=10, reps=24, seed=11):
    """(a) Recovery: draw true (sigma_w, sigma_d), simulate a Table-2 row with
    the paper's estimator, fit it with the analytic model, compare.
    (b) Scale invariance: multiply sigma_v, sigma_w and sigma_d by the same
    factor; Table 2 is unchanged up to counter quantisation, so only noise /
    mismatch RATIOS are identifiable from the paper, never absolute ns."""
    rng = np.random.default_rng(seed)
    ch = M.gen_challenges(60, 128, p.n_pins, seed=seed)
    mus = C.SteadinessModel(C._nominal_periods(p, range(500, 560)), p.drift_len)
    rec = []
    for k in range(n_cases):
        sw_t = float(math.exp(rng.uniform(math.log(10), math.log(70))))
        sd_t = float(math.exp(rng.uniform(math.log(0.3), math.log(8))))
        d = TwinDevice(p, 70000 + k)
        d.sigma_w, d.sigma_d = sw_t, sd_t
        row = _mc_table2(d, ch, reps)
        sw, sd, cur = _fit_curve(p, row, list(range(len(C.A_LIST))), mus, "white+drift", k=reps)
        own = C.SteadinessModel(sum(d.phases_ns())[None], p.drift_len)
        sw_o, sd_o, _ = _fit_curve(p, row, list(range(len(C.A_LIST))), own, "white+drift", k=reps)
        rec.append(dict(sigma_w_true=sw_t, sigma_w_fit=sw, sigma_d_true=sd_t, sigma_d_fit=sd,
                        rel_err_w=sw / sw_t - 1, rel_err_d=sd / sd_t - 1, fit_rmse=float(np.sqrt(np.mean((cur - row) ** 2))),
                        sigma_w_fit_own_gaps=sw_o, sigma_d_fit_own_gaps=sd_o,
                        rel_err_w_own=sw_o / sw_t - 1, rel_err_d_own=sd_o / sd_t - 1))
    scale = []
    base = None
    for f in (0.5, 1.0, 2.0):
        q = p.replace(sigma_v=p.sigma_v * f, sigma_bank=p.sigma_bank * f)
        mq = C._nominal_periods(q, range(500, 540))
        sw, sd = p.noise_library[2]
        s = [np.mean([C.steadiness_analytic(m, sw * f, sd * f, A, p.drift_len) for m in mq]) for A in C.A_LIST]
        base = s if f == 1.0 else base
        scale.append(dict(factor=f, steadiness=[float(x) for x in s]))
    for r in scale:
        r["max_abs_diff_vs_1x"] = float(np.max(np.abs(np.array(r["steadiness"]) - np.array(base))))
    # bias of the k -> infinity model at the paper's k = 1000, calibrated boards
    kb = []
    for sw, sd in p.noise_library:
        kb.append(float(np.max(np.abs(mus.curve(sw, sd, k=1000) - mus.curve(sw, sd)))))
    ew = np.array([r["rel_err_w"] for r in rec])
    ed = np.array([r["rel_err_d"] for r in rec])
    ewo = np.array([r["rel_err_w_own"] for r in rec])
    edo = np.array([r["rel_err_d_own"] for r in rec])
    return dict(recovery=rec, sigma_w_median_abs_rel_err=float(np.median(np.abs(ew))),
                sigma_d_median_abs_rel_err=float(np.median(np.abs(ed))),
                sigma_w_median_abs_rel_err_own=float(np.median(np.abs(ewo))),
                sigma_d_median_abs_rel_err_own=float(np.median(np.abs(edo))),
                sigma_w_rel_err_range=[float(ew.min()), float(ew.max())],
                sigma_w_bias=float(np.median(ew)), sigma_d_bias=float(np.median(ed)), scale_invariance=scale,
                finite_k_bias_at_k1000_max_points=float(max(kb)), reps=reps)


# ---------------------------------------------------------------- V4
def sigma_v_ci(level=0.95):
    """Sampling CI of a CV estimated from n = 3 pin means (chi-square, df = 2)."""
    n = len(C.FIG13_MU)
    lo = math.sqrt((n - 1) / chi2.ppf(1 - (1 - level) / 2, n - 1))
    hi = math.sqrt((n - 1) / chi2.ppf((1 - level) / 2, n - 1))
    return lo, hi


def recalibrate_given_sigma_v(p, factor):
    """Re-run every downstream fit with sigma_v fixed at factor x calibrated."""
    q = p.replace(sigma_v=p.sigma_v * factor)
    for _ in range(3):
        meanP = C._nominal_periods(q, range(40)).mean() / 1000
        q = q.replace(v_width=q.v_width * (C.TARGETS["mean_period_us"] / meanP))
    fits, noise = C.fit_noise(q)
    q = q.replace(**noise)
    q = q.replace(a_sigma=C.fit_temperature(q))
    return q, dict(table2_rmse=float(np.mean([f["rmse"] for f in fits])),
                   rel_rmse=float(np.sqrt(np.mean((C.reliability_curve(q, n_dev=100) -
                                                   0.5 * (np.array(C.REL["PUF5"]) + np.array(C.REL["PUF3"]))) ** 2))))


def _physics(q, quick=False, m=6):
    """Hardware-independent of the key design: supply/temperature flips and the attack."""
    sup = E.n2_supply(q, kappas=((q.kappa_h, q.kappa_l),), vdds=(3.0, 3.6), m=m)[0]
    flo = E.n2_supply(q, kappas=((q.kappa_h, q.kappa_l),), vdds=(3.3,), m=m)[0]
    tmp = E.n2_temperature(q, splits=(q.a_hl_corr,), temps=(5, 65), m=m)[0]
    mu = sum(TwinDevice(q, 77).phases_ns())
    return dict(supply_flip_P=sup["P"], noise_floor_P=flo["P"], supply_excess_P=sup["P"] - flo["P"],
                temp_flip_P=tmp["P"], temp_excess_P=tmp["P"] - flo["P"],
                ranking_attack_acc=100 * M.ml_attacks(mu, q.n_pins, n_chal=150 if quick else 300)["lr_ranking_features"])


def _key(q, cfg, m=6, trials=20, conds=None, nominal=False, n_ent=24):
    rows = E.n4_keygen(q, m=m, G_list=(cfg["G"],), t_list=(cfg["t"],), trials=trials, modes=(cfg["mode"],),
                       margins=(cfg["margin"],), conds=conds, include_nominal=nominal, seed0=19500)
    out = {}
    rob = [r for r in rows if r["robust"]]
    out["robust_worst_fail"] = rob[0]["worst_fail_max"] if rob else 1.0
    out["robust_worst_fail_env"] = rob[0]["worst_fail_env"] if rob else 1.0
    out["robust_worst_fail_aged"] = rob[0]["worst_fail_aged"] if rob and rob[0]["worst_fail_aged"] is not None else None
    out["robust_pooled_fail"] = rob[0]["pooled_fail"] if rob else 1.0
    out["robust_residual_min"] = rob[0]["residual_min"] if rob else 0.0
    out["robust_residual_median"] = rob[0]["residual_median"] if rob else 0.0
    ent = E.key_entropy(q, cfg, n_dev=n_ent)
    out["bits_typical"] = ent["median"]          # median device
    out["bits_weak"] = ent["p10"]                # 10th-percentile device
    if nominal:
        nom = [r for r in rows if not r["robust"]]
        out["nominal_worst_fail"] = nom[0]["worst_fail_max"] if nom else float("nan")
    return out


def _headline(q, cfg, m=6, trials=12, quick=False, conds=None):
    return {**_physics(q, quick, m), **_key(q, cfg, m, trials, conds, nominal=True)}


def cfg_name(c):
    return f"mode{c['mode']}/margin{c['margin']:g}/G{c['G']}/t{c['t']}"


def v4_sigma_v_profile(p, cfg, factors=(0.5, 0.75, 1.0, 1.5, 2.0), quick=False):
    lo, hi = sigma_v_ci()
    rows = []
    ch = M.gen_challenges(300, 128, p.n_pins, seed=5)
    for f in factors:
        q, fit = recalibrate_given_sigma_v(p, f)
        P5 = np.array([sum(TwinDevice(q, 3000 + b).phases_ns()) for b in range(5)])
        Pm = np.array([sum(TwinDevice(q, 3000 + b).phases_ns()) for b in range(40)])
        rows.append(dict(factor=f, sigma_v_mV=q.sigma_v * 1e3, sigma_w_median_ns=q.sigma_w_ns,
                         noise_to_mismatch=q.sigma_w_ns / (q.sigma_v * 1e3), a_sigma=q.a_sigma, **fit,
                         uniqueness_m40=float(M.uniqueness_per_challenge(Pm, ch).mean()),
                         hmin_m5=float(M.min_entropy_per_challenge(P5, ch).mean()),
                         **_headline(q, cfg, m=4 if quick else 6, trials=8 if quick else 12, quick=quick)))
    return dict(ci95_factor=(lo, hi), n_pins_in_fig13=len(C.FIG13_MU), rows=rows)


# ---------------------------------------------------------------- V5
def v5_heldout_predictive(p, n_fleets=200, n_lr=60, seed=0, level=0.90):
    """Predictive check restricted to quantities never used in calibration.
    Each fleet = 5 new twin boards with the 5 calibrated noise profiles."""
    rng = np.random.default_rng(seed)
    ch = M.gen_challenges(300, 128, p.n_pins, seed=seed)
    res = {k: [] for k in ("uniqueness", "hmin", "uniformity_min", "uniformity_max", "lr_raw_word", "r2_min")}
    for f_ in range(n_fleets):
        devs = [TwinDevice(p, 200000 + 10 * f_ + b) for b in range(5)]
        mus = np.array([sum(d.phases_ns()) for d in devs])
        res["uniqueness"].append(float(M.uniqueness_per_challenge(mus, ch).mean()))
        res["hmin"].append(float(M.min_entropy_per_challenge(mus, ch).mean()))
        # uniformity over noisy single measurements, random tie-break
        u = []
        for d, (sw, sd) in zip(devs, p.noise_library):
            d.sigma_w, d.sigma_d = sw, sd
            per = d.measure(100)[1] + rng.uniform(-0.5, 0.5, (100, p.n_pins)) * p.tick_ns
            u.append(100 * M.uniformity_over_repetitions(per, ch[:200], max_reps=100))
        res["uniformity_min"].append(float(min(u)))
        res["uniformity_max"].append(float(max(u)))
        if f_ < n_lr:
            res["lr_raw_word"].append(100 * float(np.mean([M.ml_attacks(m, p.n_pins, n_chal=1500)["lr_raw_word_bits"]
                                                           for m in mus])))
            r2 = []
            for d in devs:
                Pm = np.array([sum(d.phases_ns(temp_c=T)) + rng.normal(0, d.sigma_w / math.sqrt(1000), p.n_pins)
                               for T in C.TEMPS]).T
                r2.append(min(M.fit_power_law(C.TEMPS, Pm[h])[2] for h in range(p.n_pins)))
            res["r2_min"].append(float(min(r2)))
    paper = dict(uniqueness=49.75, hmin=0.56, uniformity_min=49.92, uniformity_max=50.09, lr_raw_word=64.15,
                 r2_min=0.99)
    a = (1 - level) / 2
    out = {}
    for k, v in res.items():
        v = np.array(v)
        lo, med, hi = np.quantile(v, [a, 0.5, 1 - a])
        pct = float(100 * np.mean(v <= paper[k]))
        out[k] = dict(paper=paper[k], median=float(med), lo=float(lo), hi=float(hi), percentile=pct,
                      inside=bool(lo <= paper[k] <= hi) if k != "r2_min" else bool(lo >= paper[k]),
                      n=len(v))
    n_in = sum(x["inside"] for x in out.values())
    n = len(out)
    out["_summary"] = dict(level=level, inside=n_in, total=n,
                           p_at_least_this_bad=float(binom.cdf(n_in, n, level)),
                           note="metrics are correlated (uniqueness/hmin share inputs); the binomial "
                                "figure is indicative only")
    return out


# ---------------------------------------------------------------- V6
SPACE = dict(kappa_h=(0.0, 1.0), kappa_l=(0.0, 1.0), rho_hl=(-0.5, 0.9), a_hl_corr=(0.0, 0.95),
             delay_sigma_ns=(0.5, 40.0), age_mean_mV=(0.0, 20.0), a_sigma_x=(0.5, 2.0),
             sigma_w_x=(0.8, 1.4), sigma_d_x=(0.25, 4.0))
# scale factors and spreads are sampled log-uniformly, so that x0.5 and x2 are
# equally likely (a uniform draw on [0.25, 4] would make the "typical" sample
# carry twice the calibrated drift)
LOG_DIMS = {"a_sigma_x", "sigma_w_x", "sigma_d_x", "delay_sigma_ns"}


def _scale(names, U):
    X = np.empty_like(U)
    for j, k in enumerate(names):
        lo, hi = SPACE[k]
        X[:, j] = np.exp(np.log(lo) + U[:, j] * (np.log(hi) - np.log(lo))) if k in LOG_DIMS else lo + U[:, j] * (hi - lo)
    return X
C3_MAX_FAIL = 0.05       # worst-device key failure, any envelope condition
ROBUST_LEVEL = 0.90      # fraction of the sampled physics in which that must hold


def _lhs(n, k, rng):
    return (rng.permuted(np.tile(np.arange(n), (k, 1)), axis=1).T + rng.random((n, k))) / n


def _prcc(X, y):
    """Partial rank correlation of each input with y."""
    R = np.column_stack([rankdata(c) for c in X.T])
    ry = rankdata(y)
    out = []
    for j in range(R.shape[1]):
        Z = np.column_stack([np.ones(len(ry)), np.delete(R, j, 1)])
        rx = R[:, j] - Z @ np.linalg.lstsq(Z, R[:, j], rcond=None)[0]
        rr = ry - Z @ np.linalg.lstsq(Z, ry, rcond=None)[0]
        den = np.sqrt(np.sum(rx ** 2) * np.sum(rr ** 2))
        out.append(float(np.sum(rx * rr) / den) if den > 0 else 0.0)
    return out


def _sample_params(p, kw):
    return p.replace(kappa_h=kw["kappa_h"], kappa_l=kw["kappa_l"], rho_hl=kw["rho_hl"], a_hl_corr=kw["a_hl_corr"],
                     delay_sigma_ns=kw["delay_sigma_ns"], age_mean_v=kw["age_mean_mV"] * 1e-3,
                     age_sigma_v=0.25 * kw["age_mean_mV"] * 1e-3, a_sigma=p.a_sigma * kw["a_sigma_x"],
                     noise_library=[[sw * kw["sigma_w_x"], max(sd * kw["sigma_d_x"], 0.05)]
                                    for sw, sd in p.noise_library])


def v6_global_sensitivity(p, configs, n=64, seed=3, quick=False, m=6, trials=20):
    """Latin hypercube over every unconstrained parameter. For each sample:
    physics conclusions once, and the key generator for each candidate
    configuration, evaluated over the operating envelope and, separately, two
    10-year aged conditions with the sampled aging magnitude. The robust
    design is the highest-entropy configuration whose envelope failure
    criterion holds in >= ROBUST_LEVEL of the samples. Aging is reported as a
    boundary (largest magnitude up to which aged keys still meet the criterion),
    because no enrolment-time measurement can anticipate it."""
    rng = np.random.default_rng(seed)
    names = list(SPACE)
    X = _scale(names, _lhs(n, len(names), rng))
    phys, keys = [], {cfg_name(c): [] for c in configs}
    for x in X:
        q = _sample_params(p, dict(zip(names, x)))
        phys.append(_physics(q, quick, m))
        for k_, c in enumerate(configs):
            keys[cfg_name(c)].append(_key(q, c, m, trials, E.EVAL_CONDS_AGED, nominal=(k_ == 0)))
    age = X[:, names.index("age_mean_mV")]
    first = keys[cfg_name(configs[0])]
    physics_holds = {
        "C1 supply adds <= 1 point of P flips over the noise floor (3.0-3.6 V)":
            _cp([o["supply_excess_P"] <= 1.0 for o in phys]),
        "C1b temperature adds > supply (5/65 degC vs 3.0/3.6 V)":
            _cp([o["temp_excess_P"] > o["supply_excess_P"] for o in phys]),
        "C2 nominal-only enrolment fails (worst device >= 50 %)": _cp([o["nominal_worst_fail"] >= 0.5 for o in first]),
        "C5 ranking attack >= 95 % (structural)": _cp([o["ranking_attack_acc"] >= 95 for o in phys])}
    per_cfg = []
    for c in configs:
        ks = keys[cfg_name(c)]
        env_ok = [o["robust_worst_fail_env"] <= C3_MAX_FAIL for o in ks]
        aged_ok = np.array([o["robust_worst_fail_aged"] is not None and o["robust_worst_fail_aged"] <= C3_MAX_FAIL
                            for o in ks])
        boundary = 0.0
        for a in np.linspace(0, 20, 81):
            sel = age <= a
            if sel.sum() >= 5 and aged_ok[sel].mean() >= ROBUST_LEVEL:
                boundary = float(a)
        res = np.array([o["bits_typical"] for o in ks])
        weak = np.array([o["bits_weak"] for o in ks])
        per_cfg.append(dict(config=c, name=cfg_name(c), c3_env=_cp(env_ok), c3_aged_all=_cp(aged_ok),
                            aging_boundary_mV=boundary,
                            residual_min_median=float(np.median(res)), residual_min_p10=float(np.quantile(res, 0.1)),
                            residual_min_p90=float(np.quantile(res, 0.9)),
                            weak_device_median=float(np.median(weak)),
                            instances_128_median=int(math.ceil(128 / max(np.median(res), 1e-9))),
                            instances_128_p10=int(math.ceil(128 / max(np.quantile(res, 0.1), 1e-9)))
                            if np.quantile(res, 0.1) > 0 else None,
                            prcc_fail_env=dict(zip(names, _prcc(X, np.array([o["robust_worst_fail_env"] for o in ks])))),
                            prcc_residual=dict(zip(names, _prcc(X, res)))))
    robust = [r for r in per_cfg if r["c3_env"]["frac"] >= ROBUST_LEVEL]
    chosen = max(robust, key=lambda r: (r["residual_min_median"], r["residual_min_p10"])) if robust else \
        max(per_cfg, key=lambda r: r["c3_env"]["frac"])
    prcc_phys = {k: dict(zip(names, _prcc(X, np.array([o[k] for o in phys])))) for k in ("supply_excess_P", "temp_excess_P", "noise_floor_P")}
    return dict(names=names, X=X.tolist(), physics=phys, keys=keys, n=n, m=m, trials=trials,
                physics_holds=physics_holds, prcc_physics=prcc_phys, configs=per_cfg, robust_choice=chosen,
                robust_found=bool(robust), criteria=dict(c3_max_fail=C3_MAX_FAIL, robust_level=ROBUST_LEVEL))


def _cp(flags, level=0.95):
    """Fraction with a Clopper-Pearson interval."""
    from scipy.stats import beta
    f = np.asarray(flags, bool)
    k, n = int(f.sum()), len(f)
    a = (1 - level) / 2
    lo = float(beta.ppf(a, k, n - k + 1)) if k > 0 else 0.0
    hi = float(beta.ppf(1 - a, k + 1, n - k)) if k < n else 1.0
    return dict(frac=k / n, k=k, n=n, lo=lo, hi=hi)


def candidate_configs(design_space, k=4):
    """Zero-failure configurations at the calibrated point, by worst-device
    entropy, plus the strongest-code variant of the best one."""
    ok = [r for r in design_space if r["robust"] and r["worst_fail_max"] == 0]
    ok.sort(key=lambda r: -r["residual_min"])
    out, seen = [], set()
    for r in ok:
        c = dict(mode=r["mode"], margin=r["margin"], G=r["G"], t=r["t"])
        if cfg_name(c) not in seen:
            out.append(c)
            seen.add(cfg_name(c))
        if len(out) == k:
            break
    if out:
        strong = dict(out[0], t=max(out[0]["t"] + 2, 3))
        if cfg_name(strong) not in seen:
            out.append(strong)
    return out


# ---------------------------------------------------------------- V7
def v7_heavy_tails(p, cfg, dfs=(0, 10, 5, 3), quick=False):
    rows = []
    for df in dfs:
        q = p.replace(noise_df=float(df))
        o = _headline(q, cfg, m=4 if quick else 8, trials=10 if quick else 20, quick=quick)
        rows.append(dict(noise="Gaussian" if df == 0 else f"Student-t, {df} dof", **o))
    return rows


def run_all(p, cfg, configs, quick=False):
    return dict(
        v1=v1_holdout_averaging(p),
        v2=v2_cross_board_reliability(p),
        v3=v3_identifiability(p, n_cases=3 if quick else 12, reps=12 if quick else 24),
        v4=v4_sigma_v_profile(p, cfg, factors=(0.5, 1.0, 2.0) if quick else (0.5, 0.75, 1.0, 1.5, 2.0), quick=quick),
        v5=v5_heldout_predictive(p, n_fleets=40 if quick else 200, n_lr=15 if quick else 60),
        v6=v6_global_sensitivity(p, configs, n=10 if quick else 96, quick=quick, trials=10 if quick else 20),
        v7=v7_heavy_tails(p, cfg, dfs=(0, 3) if quick else (0, 10, 5, 3), quick=quick))


# ---------------------------------------------------------------- V8
def v8_enrolment_ablation(p, configs, n=24, seed=5, m=6, trials=20):
    """Single-factor stress points vs the four temperature x supply corners, on
    the same Latin-hypercube physics with aging switched off (aging is not
    visible at enrolment, so it cannot distinguish the two)."""
    rng = np.random.default_rng(seed)
    names = list(SPACE)
    X = _scale(names, _lhs(n, len(names), rng))
    out = []
    for c in configs:
        for label, st in (("single-factor", E.STRESS_SINGLE), ("corners", E.STRESS_CORNERS)):
            ok, res = [], []
            for x in X:
                kw = dict(zip(names, x))
                kw["age_mean_mV"] = 0.0
                q = _sample_params(p, kw)
                r = E.n4_keygen(q, m=m, G_list=(c["G"],), t_list=(c["t"],), trials=trials, modes=(c["mode"],),
                                margins=(c["margin"],), stress_conds=st, include_nominal=False, seed0=19500)
                r = r[0] if r else dict(worst_fail_max=1.0)
                ok.append(r["worst_fail_max"] <= C3_MAX_FAIL)
                res.append(E.key_entropy(q, c, n_dev=24, stress_conds=st)["median"])
            out.append(dict(config=c, name=cfg_name(c), stress=label, c3=_cp(ok),
                            residual_min_median=float(np.median(res))))
    return dict(n=n, m=m, trials=trials, rows=out)
