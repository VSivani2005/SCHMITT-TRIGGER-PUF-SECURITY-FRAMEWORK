"""N10 -- large-scale statistical security evaluation.

The headline security numbers re-estimated on several INDEPENDENT virtual
populations (different device seeds and RNG seeds), each with hundreds of
devices. For every metric: per-seed estimate with its interval, the pooled
estimate with its interval, the between-seed spread, and a homogeneity test
(chi-square across seeds for rates; Kruskal-Wallis for per-device values).
A metric is seed-sensitive if the homogeneity test rejects at p < 0.01.
"""
import math
import random
import time

import numpy as np
from scipy.stats import chi2_contingency, kruskal

from pufkit import keygen as K
from .physics import TwinDevice
from .uq import bootstrap_mean_ci, clopper_pearson

_JOB = {}


def _one_seed(s):
    from . import sec_helper as SH, sec_auth as SA
    p, cfg, n_dev, quick = _JOB["p"], _JOB["cfg"], _JOB["n_dev"], _JOB["quick"]
    rng = np.random.default_rng(1000 + s)
    seed0 = 400000 + 10000 * s
    devs = SH.enrolled_devices(p, cfg, n_dev, seed0=seed0)
    r = dict(seed=s, devices=len(devs))
    # helper-data attacks, every countermeasure
    for cm, kw in SH.COUNTERMEASURES.items():
        ok = q = fk = 0
        for d, e in devs:
            dev = SH.Device(d, e, **kw)
            key = SH.OracleAttack(dev, p.n_pins).recover_key(e["helper"])
            ok += key is not None and key == e["key"]
            q += dev.queries
            hp, k_att = SH.forced_key_helper(p.n_pins)
            st, kf, _ = SH.Device(d, e, **kw).reconstruct(hp)
            fk += st == 0 and kf == k_att
        r[f"oracle|{cm}"] = (ok, len(devs))
        r[f"forced|{cm}"] = (fk, len(devs))
        r[f"queries|{cm}"] = q / max(len(devs), 1)
    # key reconstruction in the field: random 5-65 C / 3.0-3.6 V sessions
    fails = tot = 0
    per_dev_fail = []
    for d, e in devs:
        f_ = 0
        for _ in range(_JOB["sessions"]):
            h, l = d.sums(64, temp_c=float(rng.uniform(5, 65)), vdd=float(rng.uniform(3.0, 3.6)))
            st, key, _ = K.reconstruct(e["helper"], h, l)
            f_ += key != e["key"]
        fails += f_
        tot += _JOB["sessions"]
        per_dev_fail.append(f_ / _JOB["sessions"])
    r["key_fail"] = (fails, tot)
    r["key_fail_per_device"] = per_dev_fail
    # conditional key entropy on this population
    n7 = SH.n7_leakage(p, cfg, n_dev=n_dev, seed0=seed0 + 5000, quick=quick, extras=False)
    r["hmin_per_device"] = n7["final_per_device"]
    r["keygen_estimate_median"] = n7["keygen_reported_residual_bits"]
    # modelling attack (Bradley-Terry) on raw CRPs
    accs = {}
    for n in (200, 800):
        a = []
        for k in range(_JOB["bt_dev"]):
            a.append(_bt_acc(p, seed0 + 9000 + k, n, rng))
        accs[n] = a
    r["bt_acc"] = accs
    return r


def _bt_acc(p, dev_seed, n, rng):
    from sklearn.linear_model import LogisticRegression
    from . import sec_auth as SA
    d = TwinDevice(p, dev_seed)
    N = p.n_pins
    P0 = sum(d.phases_ns())
    per = d.measure(n)[1]
    pairs = SA._pairs(N)
    sel = pairs[rng.integers(len(pairs), size=n)]
    y = (per[np.arange(n), sel[:, 0]] > per[np.arange(n), sel[:, 1]]).astype(int)
    if len(set(y)) < 2:
        return 0.5
    m = LogisticRegression(C=1e3, fit_intercept=False, max_iter=2000).fit(SA._feats(sel, N)["diff"], y)
    yt = (P0[pairs[:, 0]] > P0[pairs[:, 1]]).astype(int)
    return float(np.mean(m.predict(SA._feats(pairs, N)["diff"]) == yt))


def _rate_summary(rows, key):
    ks = np.array([r[key][0] for r in rows])
    ns = np.array([r[key][1] for r in rows])
    per = [dict(seed=r["seed"], k=int(k), n=int(n), rate=k / n, ci95=clopper_pearson(int(k), int(n)))
           for r, k, n in zip(rows, ks, ns)]
    K_, N_ = int(ks.sum()), int(ns.sum())
    tab = np.array([ks, ns - ks])
    if tab.min(1).max() == 0 or np.any(tab.sum(0) == 0) or np.any(tab.sum(1) == 0):
        p_hom = 1.0                                   # all zero or all one: identical across seeds
    else:
        p_hom = float(chi2_contingency(tab)[1])
    rates = ks / ns
    return dict(per_seed=per, pooled=K_ / N_, pooled_ci95=clopper_pearson(K_, N_), n=N_,
                between_seed_sd=float(np.std(rates, ddof=1)), homogeneity_p=p_hom, seed_sensitive=bool(p_hom < 0.01))


def _value_summary(rows, key, sub=None):
    groups = [np.asarray(r[key] if sub is None else r[key][sub], float) for r in rows]
    allv = np.concatenate(groups)
    meds = [float(np.median(g)) for g in groups]
    p_hom = float(kruskal(*groups).pvalue) if all(len(g) > 1 for g in groups) and np.ptp(allv) > 0 else 1.0
    return dict(per_seed_median=meds, per_seed_mean=[float(np.mean(g)) for g in groups],
                pooled_median=float(np.median(allv)), pooled_p10=float(np.quantile(allv, 0.1)),
                pooled_mean=float(np.mean(allv)), pooled_mean_ci95=bootstrap_mean_ci(allv), n=int(len(allv)),
                between_seed_sd_of_medians=float(np.std(meds, ddof=1)), homogeneity_p=p_hom,
                seed_sensitive=bool(p_hom < 0.01))


def n10_large_scale(p, cfg, quick=False, workers=2):
    import multiprocessing as mp
    t0 = time.time()
    seeds = list(range(3 if quick else 5))
    _JOB.update(p=p, cfg=cfg, quick=quick, n_dev=12 if quick else 300, sessions=5 if quick else 20,
                bt_dev=3 if quick else 30)
    with mp.get_context("fork").Pool(workers) as pool:
        rows = pool.map(_one_seed, seeds, chunksize=1)
    from . import sec_helper as SH
    out = dict(seeds=seeds, devices_per_seed=[r["devices"] for r in rows], metrics={})
    M = out["metrics"]
    for cm in SH.COUNTERMEASURES:
        M[f"oracle key recovery, {cm}"] = _rate_summary(rows, f"oracle|{cm}")
        M[f"forced known key, {cm}"] = _rate_summary(rows, f"forced|{cm}")
    M["field key-reconstruction failure"] = _rate_summary(rows, "key_fail")
    M["H_min(K|W) per device (bits)"] = _value_summary(rows, "hmin_per_device")
    for n in (200, 800):
        M[f"Bradley-Terry accuracy, {n} CRPs"] = _value_summary(rows, "bt_acc", sub=n)
    out["oracle_queries_mean"] = {cm: float(np.mean([r[f"queries|{cm}"] for r in rows])) for cm in SH.COUNTERMEASURES}
    out["seconds"] = time.time() - t0
    return out
