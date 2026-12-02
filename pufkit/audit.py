"""N3 -- structural security audit of the base PUF on MEASURED data.

Known results that are APPLIED here, not claimed (cite them):
  * a pairwise-comparison PUF is a tuple of N reals; the whole challenge space
    is the N(N-1)/2 pairs and sorting learns it with O(N log N) queries
    (Ruehrmair et al., CCS 2010; TIFS 2013);
  * entropy <= log2(N!) (Suh & Devadas, DAC 2007).
What this module adds for THIS PUF, on measured CRPs:
  * attack curves vs number of comparison bits, against the measured noise
    ceiling (best accuracy any model can reach against fresh responses);
  * why the paper's 64.15 % LR figure is a feature-encoding artefact;
  * min-entropy with m devices saturates (m = 5 -> 0.561 for ideal bits);
  * within-response predictability through transitivity;
  * the "DNL-COM" defence (public PRNG challenge permutation with response
    feedback + 3-pair XOR) implemented as proposed, then broken by a
    structure-aware model, and its reliability cost measured.
"""
import hashlib
import math

import numpy as np

from . import metrics as M


# ================================================================ helpers
def pair_probs(periods):
    """p_ij = P(bit(i,j) = 1) estimated over all rounds -> [N, N]."""
    R, N = periods.shape
    P = np.zeros((N, N))
    for i in range(N):
        P[i] = np.nanmean(periods[:, [i]] > periods, axis=0)
    np.fill_diagonal(P, np.nan)
    return P


def noise_ceiling(pp):
    """Best possible accuracy against FRESH single-shot responses."""
    i, j = np.triu_indices(pp.shape[0], 1)
    p = pp[i, j]
    return float(np.mean(np.maximum(p, 1 - p)))


def _accuracies(pred_rank, pp):
    """pred_rank: higher = predicted larger period. Returns (vs majority
    truth, expected vs fresh single-shot)."""
    i, j = np.triu_indices(pp.shape[0], 1)
    p = pp[i, j]
    pred = pred_rank[i] > pred_rank[j]
    truth = p > 0.5
    fresh = np.where(pred, p, 1 - p)
    return float(np.mean(pred == truth)), float(np.mean(fresh))


def _query(periods, rng):
    R = periods.shape[0]

    def q(i, j):
        r = rng.integers(R)
        return periods[r, i] > periods[r, j]
    return q


# ================================================================ attacks
def attack_read_all(periods, seed=0):
    """Query each of the N(N-1)/2 pairs once; predict everything from it."""
    rng = np.random.default_rng(seed)
    pp = pair_probs(periods)
    N = periods.shape[1]
    q = _query(periods, rng)
    wins = np.zeros(N)
    for i in range(N):
        for j in range(i + 1, N):
            if q(i, j):
                wins[i] += 1
            else:
                wins[j] += 1
    t, f = _accuracies(wins + 1e-6 * np.arange(N), pp)
    return dict(queries=N * (N - 1) // 2, acc_truth=t, acc_fresh=f)


def attack_merge_sort(periods, repeats=1, seed=0):
    """Adaptive merge sort; each comparison = majority of `repeats` queries."""
    rng = np.random.default_rng(seed)
    pp = pair_probs(periods)
    q = _query(periods, rng)
    count = [0]

    def less(a, b):                      # True if P_a < P_b
        v = 0
        for _ in range(repeats):
            count[0] += 1
            v += 0 if q(a, b) else 1
        return v * 2 > repeats

    def msort(xs):
        if len(xs) <= 1:
            return xs
        mid = len(xs) // 2
        a, b = msort(xs[:mid]), msort(xs[mid:])
        out = []
        while a and b:
            out.append(a.pop(0) if less(a[0], b[0]) else b.pop(0))
        return out + a + b

    order = msort(list(range(periods.shape[1])))
    rank = np.empty(len(order))
    rank[order] = np.arange(len(order))
    t, f = _accuracies(rank, pp)
    N = periods.shape[1]
    return dict(queries=count[0], comparisons=count[0] // repeats, repeats=repeats,
                lower_bound=math.ceil(math.lgamma(N + 1) / math.log(2)),
                acc_truth=t, acc_fresh=f)


def learning_curves(periods, sizes=(10, 20, 50, 100, 150, 200, 300, 435, 1000, 2000),
                    reps=20, seed=0):
    """Logistic regression on random single-shot comparison bits:
    ranking features (Bradley-Terry, x = e_i - e_j) vs the raw 10-bit
    challenge word (the base paper's encoding)."""
    rng = np.random.default_rng(seed)
    R, N = periods.shape
    pp = pair_probs(periods)
    rows = []
    for s in sizes:
        acc = {"bt_truth": [], "bt_fresh": [], "raw_truth": [], "raw_fresh": []}
        for _ in range(reps):
            i = rng.integers(N, size=s)
            j = (i + rng.integers(1, N, size=s)) % N
            r = rng.integers(R, size=s)
            y = (periods[r, i] > periods[r, j]).astype(float)
            ch = np.stack([i, j], axis=1)[None]
            # Bradley-Terry / ranking
            w = M._logreg_fit(M.features_ranking(ch, N), y, l2=1e-2)
            t, f = _accuracies(w, pp)
            acc["bt_truth"].append(t)
            acc["bt_fresh"].append(f)
            # raw word bits, evaluated on all ordered pairs
            wr = M._logreg_fit(M.features_paper(ch), y, l2=1e-2)
            ii, jj = np.where(~np.eye(N, dtype=bool))
            all_ch = np.stack([ii, jj], axis=1)[None]
            pred = (M.features_paper(all_ch) @ wr) > 0
            p = pp[ii, jj]
            acc["raw_truth"].append(float(np.mean(pred == (p > 0.5))))
            acc["raw_fresh"].append(float(np.mean(np.where(pred, p, 1 - p))))
        rows.append(dict(bits=s, **{k: float(np.mean(v)) for k, v in acc.items()}))
    return dict(rows=rows, noise_ceiling=noise_ceiling(pp))


# ================================================================ entropy
def hmin_ideal(m):
    """E[H_min] per bit for perfectly random bits and m devices (Eq. 15-16)."""
    return sum(math.comb(m, k) / 2 ** m * -math.log2(max(k, m - k) / m) for k in range(m + 1))


def interdevice_kendall(mean_periods_by_device):
    from .characterize import kendall_tau
    P = mean_periods_by_device
    m, N = len(P), len(P[0])
    taus = [kendall_tau(P[a], P[b]) for a in range(m) for b in range(a + 1, m)]
    sd0 = math.sqrt(2 * (2 * N + 5) / (9 * N * (N - 1)))
    return dict(taus=taus, mean=float(np.mean(taus)) if taus else float("nan"),
                mean_abs=float(np.mean(np.abs(taus))) if taus else float("nan"),
                sd_if_independent=sd0)


def transitivity(P_mean, n_chal=200, k=128, seed=0):
    """Leave-one-out: how many bits of a k-bit response are implied by the
    other k-1 bits via transitivity (i>m, m>j => i>j)?"""
    N = len(P_mean)
    ch = M.gen_challenges(n_chal, k, N, seed=seed)
    implied = correct = total = 0
    for c in range(n_chal):
        pairs = ch[c]
        bits = P_mean[pairs[:, 0]] > P_mean[pairs[:, 1]]
        for b in range(k):
            A = np.zeros((N, N), dtype=bool)                 # A[x, y]: x > y known
            for l in range(k):
                if l == b:
                    continue
                x, y = pairs[l]
                if bits[l]:
                    A[x, y] = True
                else:
                    A[y, x] = True
            for z in range(N):                               # Warshall closure
                A |= A[:, [z]] & A[[z], :]
            x, y = pairs[b]
            total += 1
            if A[x, y] or A[y, x]:
                implied += 1
                correct += int(A[x, y] == bits[b])
    return dict(fraction_implied=implied / total,
                accuracy_when_implied=correct / implied if implied else float("nan"),
                n_challenges=n_chal, k=k)


# ================================================================ DNL-COM
def _prng10(nonce, b, rprev, k):
    h = hashlib.sha256(nonce + bytes([b & 0xFF, b >> 8, rprev, k])).digest()
    return ((h[0] << 8) | h[1]) & 0x3FF


def _word_to_pair(word, N):
    i, j = (word >> 5) % N, (word & 31) % N
    if i == j:
        j = (j + 1) % N
    return i, j


def dnl_gen_challenge(n_bits, rng):
    return rng.integers(0, 1024, size=(n_bits, 3))


def dnl_response(P, chal, nonce, xor_only=False):
    """As proposed: C'_b = C_b XOR PRNG(nonce || r_{b-1}); R_b = XOR of 3
    comparisons. Returns (bits, effective pairs [n_bits, 3, 2])."""
    N = len(P)
    rprev, bits, pairs = 0, [], []
    for b in range(len(chal)):
        pb, val = [], 0
        for k in range(3):
            mask = _prng10(nonce, b, 0 if xor_only else rprev, k)
            i, j = _word_to_pair(int(chal[b, k]) ^ mask, N)
            pb.append((i, j))
            val ^= int(P[i] > P[j])
        bits.append(val)
        pairs.append(pb)
        rprev = val
    return np.array(bits), np.array(pairs)


def dnl_reliability(periods, n_bits=128, n_chal=50, reps=50, seed=0):
    """Intra-device bit-error rate vs the noise-free (mean) response for:
    plain comparison bits, 3-XOR without feedback, full DNL-COM."""
    rng = np.random.default_rng(seed)
    R, N = periods.shape
    Pm = np.nanmean(periods, 0)
    out = {"plain": [], "xor3": [], "dnlcom": []}
    for c in range(n_chal):
        chal = dnl_gen_challenge(n_bits, rng)
        nonce = rng.bytes(8)
        ref_x, pairs_x = dnl_response(Pm, chal, nonce, xor_only=True)
        ref_d, _ = dnl_response(Pm, chal, nonce)
        plain_pairs = pairs_x[:, 0, :]
        ref_p = Pm[plain_pairs[:, 0]] > Pm[plain_pairs[:, 1]]
        for _ in range(reps):
            Pr = periods[rng.integers(R)]
            out["plain"].append(np.mean((Pr[plain_pairs[:, 0]] > Pr[plain_pairs[:, 1]]) != ref_p))
            out["xor3"].append(np.mean(dnl_response(Pr, chal, nonce, xor_only=True)[0] != ref_x))
            out["dnlcom"].append(np.mean(dnl_response(Pr, chal, nonce)[0] != ref_d))
    return {k: float(np.mean(v)) for k, v in out.items()}


def _product_model_fit(pairs, y, N, restarts=8, epochs=400, seed=0):
    """Structure-aware model of a 3-XOR of comparisons:
    s = 1 - 2*bit = -prod_k tanh(beta * (w_i - w_j)); logistic loss, Adam."""
    rng = np.random.default_rng(seed)
    t = 1.0 - 2.0 * y
    I, J = pairs[:, :, 0], pairs[:, :, 1]
    best, best_acc = None, -1
    for _ in range(restarts):
        w = rng.standard_normal(N)
        mw, vw = np.zeros(N), np.zeros(N)
        for ep in range(1, epochs + 1):
            z = w[I] - w[J]                                   # [n, 3]
            th = np.tanh(z)
            prod = np.prod(th, axis=1)
            m = -prod
            g_m = -8.0 * t / (1 + np.exp(np.clip(8.0 * t * m, -50, 50)))   # dL/dm
            dz = np.empty_like(z)
            for k in range(3):
                others = np.prod(np.delete(th, k, axis=1), axis=1)
                dz[:, k] = g_m * (-(1 - th[:, k] ** 2) * others)
            g = np.zeros(N)
            for k in range(3):
                np.add.at(g, I[:, k], dz[:, k])
                np.add.at(g, J[:, k], -dz[:, k])
            g /= len(y)
            mw = 0.9 * mw + 0.1 * g
            vw = 0.999 * vw + 0.001 * g * g
            w -= 0.05 * (mw / (1 - 0.9 ** ep)) / (np.sqrt(vw / (1 - 0.999 ** ep)) + 1e-8)
        acc = np.mean((-np.prod(np.tanh(w[I] - w[J]), axis=1) < 0) == (y > 0.5))
        if acc > best_acc:
            best, best_acc = w.copy(), acc
    return best, best_acc


def dnl_attack(periods, n_train_bits=(500, 1000, 2000, 5000), n_test_bits=5000, seed=0):
    """Attacker sees challenge, nonce and response (all transmitted), so it
    knows r_{b-1} and the public PRNG (Kerckhoffs) -> the effective pairs."""
    rng = np.random.default_rng(seed)
    R, N = periods.shape
    Pm = np.nanmean(periods, 0)

    def collect(nbits, noisy=True):
        pairs, ys, words = [], [], []
        while len(ys) < nbits:
            chal = dnl_gen_challenge(128, rng)
            nonce = rng.bytes(8)
            P = periods[rng.integers(R)] if noisy else Pm
            bits, pr = dnl_response(P, chal, nonce)
            pairs.append(pr)
            ys.append(bits)
            words.append(chal)
        return (np.concatenate(pairs)[:nbits], np.concatenate(ys)[:nbits].astype(float),
                np.concatenate(words)[:nbits])

    te_pairs, te_y, te_words = collect(n_test_bits, noisy=False)
    rows = []
    for n in n_train_bits:
        tr_pairs, tr_y, tr_words = collect(n)
        w, _ = _product_model_fit(tr_pairs, tr_y, N, seed=seed)
        acc_struct = float(np.mean((-np.prod(np.tanh(w[te_pairs[..., 0]] - w[te_pairs[..., 1]]), 1) < 0)
                                   == (te_y > 0.5)))
        # generic attacker: LR on the 30 raw challenge bits (what the proposal tests)
        Xtr = ((tr_words[:, :, None] >> np.arange(10)) & 1).reshape(len(tr_y), -1).astype(float)
        Xte = ((te_words[:, :, None] >> np.arange(10)) & 1).reshape(len(te_y), -1).astype(float)
        Xtr = np.column_stack([Xtr, np.ones(len(Xtr))])
        Xte = np.column_stack([Xte, np.ones(len(Xte))])
        wl = M._logreg_fit(Xtr, tr_y, l2=1e-2)
        acc_raw = float(np.mean(((Xte @ wl) > 0) == (te_y > 0.5)))
        rows.append(dict(train_bits=n, acc_structure_aware=acc_struct, acc_raw_lr=acc_raw))
    return rows


# ================================================================ run all
def run(acq, others=(), quick=False):
    periods = acq.periods
    N = acq.n
    Pm = np.nanmean(periods, 0)
    out = dict(N=N, distinct_pairs=N * (N - 1) // 2,
               entropy_bound_bits=M.entropy_upper_bound_bits(N),
               sorting_lower_bound=math.ceil(M.entropy_upper_bound_bits(N)))
    out["noise_ceiling"] = noise_ceiling(pair_probs(periods))
    out["read_all"] = attack_read_all(periods)
    out["merge_sort_1"] = attack_merge_sort(periods, 1)
    out["merge_sort_5"] = attack_merge_sort(periods, 5)
    out["learning_curves"] = learning_curves(periods, reps=5 if quick else 20)
    out["paper_protocol"] = M.ml_attacks(Pm, N, n_chal=2000 if quick else 10000)
    out["hmin_ideal"] = {m: hmin_ideal(m) for m in (2, 3, 5, 10, 20, 50, 100)}
    out["transitivity"] = transitivity(Pm, n_chal=20 if quick else 200)
    out["dnlcom_reliability"] = dnl_reliability(periods, n_chal=10 if quick else 50,
                                                reps=10 if quick else 50)
    out["dnlcom_attack"] = dnl_attack(periods, n_train_bits=(1000, 3000) if quick
                                      else (500, 1000, 2000, 5000))
    if others:
        out["interdevice_kendall"] = interdevice_kendall([Pm] + [np.nanmean(o.periods, 0) for o in others])
    return out
