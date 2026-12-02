"""All PUF metrics and analyses of Grossi et al. (IEEE Access 2025), Sec. IV,
plus the extra security analysis described in docs/ANALYSIS.md.

Conventions
-----------
periods  : float array [rounds, N] in ns, one row = one SWEEP; NaN = timeout.
P (avg)  : float array [G, N]      periods averaged over A consecutive rounds
           ("period evaluated by averaging A measurements", Table 2).
challenge: int array [C, k, 2]     C challenges, each k ordered pin pairs
           (i, j), i != j, k distinct pairs per challenge. The paper's
           128-word challenge, each word 10 bits = (i: 5 bits, j: 5 bits).
response : bool [..., C, k]        bit = 1 if P_i > P_j  (Sec. II, step 3).

The response is a pure function of the per-pin periods, so any number of
challenges can be evaluated offline from one acquisition. That is how 10000
CRPs x 1000 repetitions becomes tractable; the paper does not say whether
they did the same, but the result is identical by construction.
"""
import math

import numpy as np

# ============================================================== basics
def pin_stats(periods):
    """Per-pin mean, std, error count, skewness, excess kurtosis."""
    mu = np.nanmean(periods, axis=0)
    sd = np.nanstd(periods, axis=0, ddof=1)
    z = (periods - mu) / np.where(sd > 0, sd, 1)
    skew = np.nanmean(z ** 3, axis=0)
    kurt = np.nanmean(z ** 4, axis=0) - 3.0
    errors = np.isnan(periods).sum(axis=0)
    return dict(mean=mu, std=sd, skew=skew, kurt=kurt, errors=errors,
                n=np.sum(~np.isnan(periods), axis=0))


def average_periods(periods, A):
    """Average A consecutive rounds -> [G, N] with G = rounds // A."""
    G = periods.shape[0] // A
    if G < 1:
        raise ValueError(f"need >= {A} rounds, have {periods.shape[0]}")
    return np.nanmean(periods[:G * A].reshape(G, A, -1), axis=1)


def all_pairs(N):
    return np.array([(i, j) for i in range(N) for j in range(i + 1, N)])


def gen_challenges(n_chal, k, N, seed=0, pair_pool=None):
    """n_chal challenges of k distinct pairs each; random orientation (i, j)."""
    rng = np.random.default_rng(seed)
    pool = all_pairs(N) if pair_pool is None else np.asarray(pair_pool)
    if k > len(pool):
        raise ValueError(f"k={k} > {len(pool)} available pairs")
    ch = np.empty((n_chal, k, 2), dtype=np.int64)
    for c in range(n_chal):
        sel = pool[rng.permutation(len(pool))[:k]].copy()
        flip = rng.random(k) < 0.5
        sel[flip] = sel[flip][:, ::-1]
        ch[c] = sel
    return ch


def responses(P, ch):
    """P [..., N], ch [C, k, 2] -> bool [..., C, k]."""
    return P[..., ch[..., 0]] > P[..., ch[..., 1]]


def challenge_words(ch):
    """Paper's 10-bit challenge words: (i << 5) | j."""
    return (ch[..., 0] << 5) | ch[..., 1]


# ============================================================== Eq. (6) uniqueness
def uniqueness(R):
    """R: [m_devices, n_bits] -> U in % (ideal 50)."""
    m, n = R.shape
    s = sum(np.sum(R[i] != R[j]) / n for i in range(m - 1) for j in range(i + 1, m))
    return 100.0 * 2.0 / (m * (m - 1)) * s


def uniqueness_per_challenge(P_dev, ch):
    """P_dev [m, N] (mean period per device), ch [C,k,2] -> U for each challenge."""
    R = responses(P_dev, ch)                      # [m, C, k]
    return np.array([uniqueness(R[:, c, :]) for c in range(ch.shape[0])])


# ============================================================== Eq. (7), (8)
def uniformity(bits):
    return float(np.mean(bits))


def randomness(p):
    p = min(max(p, 1e-12), 1 - 1e-12)
    return -100.0 * math.log2(max(p, 1 - p))


# ============================================================== Eq. (9), (10)
def steadiness(R_rep):
    """R_rep [k_repetitions, C, n] (same challenges applied k times) -> S %."""
    p = R_rep.mean(axis=0)
    return 100.0 * (1.0 + np.mean(np.log2(np.maximum(p, 1 - p))))


def steadiness_vs_averaging(periods, ch, A_list=(1, 10, 50, 100, 500, 1000),
                            max_reps=1000):
    """Table 2: steadiness when each period is the average of A measurements.
    Repetition g uses rounds [gA, (g+1)A). Needs >= 2 repetitions per A.
    Streams over repetitions, so memory stays O(C*k) at the paper's sizes."""
    out = {}
    for A in A_list:
        G = min(periods.shape[0] // A, max_reps)
        if G < 2:
            continue
        ones = np.zeros(ch.shape[:2])
        for g in range(G):
            ones += responses(np.nanmean(periods[g * A:(g + 1) * A], axis=0), ch)
        p = ones / G
        S = 100.0 * (1.0 + np.mean(np.log2(np.maximum(p, 1 - p))))
        out[A] = dict(steadiness=float(S), repetitions=G)
    return out


def uniformity_over_repetitions(periods, ch, max_reps=1000):
    """Eq. (8) literally: mean of R_{i,j,l} over CRPs i, repetitions j, bits l."""
    G = min(periods.shape[0], max_reps)
    tot = 0.0
    for g in range(G):
        tot += responses(periods[g], ch).mean()
    return tot / G


# ============================================================== Eq. (11), (12)
def _phi_neg(x):
    """P(N(0,1) < -x) for array x >= 0, accurate in the far tail."""
    return np.vectorize(lambda v: 0.5 * math.erfc(v / math.sqrt(2.0)))(x)


def p_error_br(mu, sd, A=1):
    """Eq. (11) for all pairs: P(N(|mu_i-mu_j|, sqrt(s_i^2+s_j^2)) < 0), with
    s = sigma/sqrt(A) when the period is averaged over A measurements.
    Returns square matrix [N, N]."""
    s = sd / math.sqrt(A)
    d = np.abs(mu[:, None] - mu[None, :])
    ss = np.sqrt(s[:, None] ** 2 + s[None, :] ** 2)
    with np.errstate(divide="ignore", invalid="ignore"):
        x = np.where(ss > 0, d / ss, np.inf)
    pe = _phi_neg(x)
    np.fill_diagonal(pe, np.nan)
    return pe


def p_error_crp(pe_br, ch):
    """Eq. (12): probability of >= 1 wrong bit in each challenge's response."""
    p = pe_br[ch[..., 0], ch[..., 1]]
    return -np.expm1(np.sum(np.log1p(-np.clip(p, 0, 1 - 1e-16)), axis=-1))


def acceptable_crp_curve(mu, sd, ch, A, thresholds):
    """Figs. 9-12: % of challenges with p_error,CRP < threshold."""
    pc = p_error_crp(p_error_br(mu, sd, A), ch)
    return np.array([100.0 * np.mean(pc < t) for t in thresholds])


# ============================================================== Eq. (13) reliability
def reliability_vs_temperature(P_by_T, T_list, T_nom, N, k=128, n_chal=1000,
                               keep_fracs=(1.0, 0.95, 0.90, 0.85, 0.80), seed=1):
    """Fig. 14 / Sec. IV-D. P_by_T: dict T -> mean period per pin [N].
    Pairs are ranked by |P_i - P_j| at the nominal temperature and the
    smallest-difference pairs are discarded (keep 100/95/90/85/80 %).
    Returns {keep_frac: {"per_T": {T: RL%}, "mean": RL% over T != T_nom}}."""
    pairs = all_pairs(N)
    Pn = P_by_T[T_nom]
    order = np.argsort(-np.abs(Pn[pairs[:, 0]] - Pn[pairs[:, 1]]))
    out = {}
    for f in keep_fracs:
        pool = pairs[order[:int(round(f * len(pairs)))]]
        ch = gen_challenges(n_chal, min(k, len(pool)), N, seed=seed, pair_pool=pool)
        Rn = responses(Pn, ch)
        per_T = {}
        for T in T_list:
            HD = np.sum(Rn != responses(P_by_T[T], ch), axis=-1) / ch.shape[1]
            per_T[T] = 100.0 * (1.0 - float(np.mean(HD)))
        others = [per_T[T] for T in T_list if T != T_nom]
        out[f] = dict(per_T=per_T, mean=float(np.mean(others)) if others else float("nan"),
                      n_pairs=len(pool))
    return out


# ============================================================== Eq. (14) fit
def fit_power_law(T, P, exponent=1.6):
    """P = lambda * T^exponent + mu (least squares). Returns lam, mu, R^2."""
    T = np.asarray(T, float)
    P = np.asarray(P, float)
    X = np.column_stack([T ** exponent, np.ones_like(T)])
    (lam, mu), *_ = np.linalg.lstsq(X, P, rcond=None)
    fit = X @ np.array([lam, mu])
    ss_res = np.sum((P - fit) ** 2)
    ss_tot = np.sum((P - P.mean()) ** 2)
    return float(lam), float(mu), float(1 - ss_res / ss_tot) if ss_tot > 0 else float("nan")


def best_exponent(T, P, grid=np.linspace(0.5, 3.0, 51)):
    r2 = [fit_power_law(T, P, e)[2] for e in grid]
    i = int(np.nanargmax(r2))
    return float(grid[i]), float(r2[i])


def crossing_pairs(T, P_by_pin_T, exponent=1.6, n_grid=200):
    """Pairs whose fitted curves intersect inside [min T, max T] (unreliable,
    like pins 18/29 in Fig. 13). P_by_pin_T: [N, n_T]."""
    T = np.asarray(T, float)
    N = P_by_pin_T.shape[0]
    tg = np.linspace(T.min(), T.max(), n_grid)
    curves = np.array([(lambda l, m: l * tg ** exponent + m)(*fit_power_law(T, P_by_pin_T[h], exponent)[:2])
                       for h in range(N)])
    bad = []
    for i, j in all_pairs(N):
        d = curves[i] - curves[j]
        if np.any(d > 0) and np.any(d < 0):
            bad.append((int(i), int(j)))
    return bad


# ============================================================== Eq. (15), (16)
def min_entropy(R):
    """R [m_devices, n_bits] -> H_min per bit."""
    m = R.shape[0]
    hw = R.sum(axis=0)
    pmax = np.where(hw > m / 2.0, hw / m, 1 - hw / m)
    return float(-np.mean(np.log2(pmax)))


def min_entropy_per_challenge(P_dev, ch):
    R = responses(P_dev, ch)
    return np.array([min_entropy(R[:, c, :]) for c in range(ch.shape[0])])


# ============================================================== ML attacks
def _logreg_fit(X, y, l2=1e-3, iters=50):
    """Logistic regression by Newton/IRLS (small feature counts)."""
    w = np.zeros(X.shape[1])
    for _ in range(iters):
        z = np.clip(X @ w, -30, 30)
        p = 1 / (1 + np.exp(-z))
        g = X.T @ (p - y) / len(y) + l2 * w
        H = (X * (p * (1 - p))[:, None]).T @ X / len(y) + l2 * np.eye(X.shape[1])
        step = np.linalg.solve(H, g)
        w -= step
        if np.max(np.abs(step)) < 1e-8:
            break
    return w


def _acc(w, X, y):
    return float(np.mean(((X @ w) > 0) == (y > 0.5)))


def features_paper(ch):
    """Raw 10-bit challenge word as 10 binary features + bias (the obvious
    encoding; the paper does not specify its feature vector)."""
    words = challenge_words(ch).reshape(-1)
    bits = ((words[:, None] >> np.arange(10)[None, :]) & 1).astype(float)
    return np.column_stack([bits, np.ones(len(words))])


def features_ranking(ch, N):
    """x = e_i - e_j. Since bit = [P_i > P_j] = [w.x > 0] with w = P, the
    response is EXACTLY linearly separable in this space."""
    flat = ch.reshape(-1, 2)
    X = np.zeros((len(flat), N))
    X[np.arange(len(flat)), flat[:, 0]] += 1
    X[np.arange(len(flat)), flat[:, 1]] -= 1
    return X


def ml_attacks(P, N, n_chal=10000, k=128, train_frac=0.8, seed=7, max_samples=200_000):
    """Sec. IV-E reproduction + stronger attacks on the same CRPs.
    P: response-defining period vector [N] (mean over all rounds).
    Each (challenge word -> bit) is one sample; the 80/20 split is by challenge."""
    rng = np.random.default_rng(seed)
    ch = gen_challenges(n_chal, k, N, seed=seed)
    flat = ch.reshape(-1, 2)
    y = (P[flat[:, 0]] > P[flat[:, 1]]).astype(float)
    chal_id = np.repeat(np.arange(n_chal), k)
    train_chal = rng.random(n_chal) < train_frac
    tr = np.flatnonzero(train_chal[chal_id])
    te = np.flatnonzero(~train_chal[chal_id])
    if len(tr) > max_samples:
        tr = rng.choice(tr, max_samples, replace=False)
    if len(te) > max_samples:
        te = rng.choice(te, max_samples, replace=False)
    sub = lambda idx: flat[idx][None]            # shape [1, n, 2] for feature fns

    res = {}
    # (a) paper-style LR on the raw challenge-word bits
    w = _logreg_fit(features_paper(sub(tr)), y[tr])
    res["lr_raw_word_bits"] = _acc(w, features_paper(sub(te)), y[te])

    # (b) same LR with ranking features e_i - e_j
    w = _logreg_fit(features_ranking(sub(tr), N), y[tr])
    res["lr_ranking_features"] = _acc(w, features_ranking(sub(te), N), y[te])

    # (c) generalisation to pairs NEVER seen in training (20 % of pairs held out)
    pairs = all_pairs(N)
    held = rng.random(len(pairs)) < 0.2
    key = lambda a, b: np.minimum(a, b) * N + np.maximum(a, b)
    held_keys = key(pairs[held, 0], pairs[held, 1])
    is_held = np.isin(key(flat[:, 0], flat[:, 1]), held_keys)
    tr_c, te_c = np.flatnonzero(~is_held), np.flatnonzero(is_held)
    if len(tr_c) > max_samples:
        tr_c = rng.choice(tr_c, max_samples, replace=False)
    if len(te_c) > max_samples:
        te_c = rng.choice(te_c, max_samples, replace=False)
    w = _logreg_fit(features_ranking(sub(tr_c), N), y[tr_c])
    res["lr_ranking_unseen_pairs"] = _acc(w, features_ranking(sub(te_c), N), y[te_c])
    res["n_train_samples"] = int(len(tr))
    res["n_test_samples"] = int(len(te))
    res["n_heldout_pairs"] = int(held.sum())
    return res


def entropy_upper_bound_bits(N):
    """All responses are determined by the ordering of N periods: at most
    log2(N!) bits of entropy per device, whatever the response length."""
    return math.lgamma(N + 1) / math.log(2)


# ============================================================== thresholds
def estimate_thresholds(t_high, period, tau_counts, vdd=3.3):
    """Invert Eq. (2) and (4): from t_H and t_L = P - t_H (counts) and the
    time constant tau = R*C_eff (counts) get V_iL and V_iH.
        a = t_L/tau = ln(VIH/VIL),  b = t_H/tau = ln((VDD-VIL)/(VDD-VIH))
        VIL = VDD (1 - e^-b) / (e^a - e^-b),   VIH = VIL e^a
    Absolute values scale with tau (R and C tolerance, pin capacitance);
    pin-to-pin differences are much less sensitive to it."""
    th = np.asarray(t_high, float)
    tl = np.asarray(period, float) - th
    a, b = tl / tau_counts, th / tau_counts
    vil = vdd * (1 - np.exp(-b)) / (np.exp(a) - np.exp(-b))
    return vil, vil * np.exp(a)
