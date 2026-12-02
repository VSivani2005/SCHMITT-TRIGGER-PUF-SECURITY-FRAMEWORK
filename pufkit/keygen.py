"""N4 -- dual-ordering key generator for the Schmitt-trigger GPIO PUF.

Known building blocks (cite): ordering entropy and masking (Suh & Devadas,
DAC 2007); group-based RO-PUF (Yin & Qu); Lehmer-Gray encoding + BCH
(PUFKY, Maes et al., CHES 2012); code-offset secure sketch / fuzzy
extractor (Dodis et al.); helper-data manipulation attacks (Delvaux &
Verbauwhede, DATE 2014) -> helper data is bound by a tag.
New here: the secret comes from TWO orderings of the same N pins, built from
the separately measured high-time t_H and low-time t_L that the base paper
sums into one period. Naively ordering t_H and t_L gives two nearly
IDENTICAL orderings (both are dominated by the hysteresis width; ~95 % pair
agreement in the physics model), so almost no extra entropy. We therefore
use an ORTHOGONALISED pair (mode 1, default):
    feature A = P = t_H + t_L                       (hysteresis width)
    feature B = D - beta*P,  D = t_H - t_L          (threshold position)
with beta fitted across pins at enrollment (public, in the helper data), so
B carries no linear trace of A. Mode 0 (t_H, t_L) is kept for comparison.

Pipeline
  enrollment means of t_H and t_L per pin -> features A, B
  -> per feature: rank pins, interleave ranks into G groups (pins adjacent
     in value land in different groups => large in-group gaps = reliability)
  -> per group: Lehmer code of the in-group order (members in pin-index
     order), each digit Gray coded => an adjacent swap flips exactly 1 bit
  -> w (L bits) ; code-offset with shortened BCH(2^m-1, k, t): s = c XOR w
  -> key = SHA256("PUFKEY"|w|core), tag = SHA256("PUFTAG"|w|core)[:16]
Reconstruction recomputes w' from fresh measurements, decodes s XOR w',
recovers w, and verifies the tag (detects ECC miscorrection and any
modification of the helper data).

Helper byte layout (identical in firmware/common/pufkey.c):
  [0] version=1  [1] N  [2] G  [3] m  [4] t  [5] mode (0: tH,tL  1: P, D-beta*P)
  [6..7] beta, int16 Q12 (beta*4096), big endian      [8..9] L, big endian
  [10 .. 10+N)    group of each pin for feature A (0xFF = unused)
  [10+N .. 10+2N) group of each pin for feature B
  then ceil(L/8) bytes s (bit i -> byte i//8, bit i%8), then 16-byte tag.
  core = everything except the tag.
"""
import hashlib
import math
import secrets

import numpy as np

from .bch import BCH

VERSION = 1
BCH_MAX_T = 16                                  # as embedded/common/pufkey.c


# ------------------------------------------------------------------ encoding
def interleaved_groups(values, G):
    """Group index per pin: rank r -> group r % G."""
    order = np.argsort(values, kind="stable")
    grp = np.empty(len(values), dtype=int)
    for r, pin in enumerate(order):
        grp[pin] = r % G
    return grp


def robust_groups(nominal, conditions, G, noise_sd=None, margin=3.0):
    """Temperature/supply-aware grouping (known idea: reliability-aware
    selection / temperature-aware cooperation in RO PUFs -- cite).
    Two pins CONFLICT if their order differs between the nominal and any
    stress condition, or if their smallest gap is < margin * combined noise
    of the averaged feature. Pins are placed rank by rank (interleaving) into
    the smallest group holding no conflicting pin; if none exists the pin is
    dropped (0xFF). Returns (group array, n_dropped)."""
    v = [np.asarray(nominal, float)] + [np.asarray(c, float) for c in conditions]
    N = len(v[0])
    conflict = np.zeros((N, N), bool)
    for i in range(N):
        for j in range(i + 1, N):
            s = [np.sign(x[i] - x[j]) for x in v]
            bad = len(set(s)) > 1
            if noise_sd is not None and not bad:
                gap = min(abs(x[i] - x[j]) for x in v)
                bad = gap < margin * math.hypot(noise_sd[i], noise_sd[j])
            conflict[i, j] = conflict[j, i] = bad
    groups = [[] for _ in range(G)]
    grp = np.full(N, 0xFF, dtype=int)
    for pin in np.argsort(v[0], kind="stable"):
        ok = [g for g in range(G) if not any(conflict[pin, m] for m in groups[g])]
        if ok:
            g = min(ok, key=lambda q: (len(groups[q]), q))
            groups[g].append(pin)
            grp[pin] = g
    return grp, int(np.sum(grp == 0xFF))


def digit_widths(g):
    return [max(0, math.ceil(math.log2(g - k))) if g - k > 1 else 0 for k in range(g)]


def lehmer_gray_bits(values, members):
    """members: pin indices of one group in increasing pin order."""
    v = [values[p] for p in members]
    g = len(v)
    bits = []
    for k, w in zip(range(g), digit_widths(g)):
        d = sum(1 for l in range(k + 1, g) if v[l] < v[k])
        gc = d ^ (d >> 1)
        bits.extend((gc >> (w - 1 - b)) & 1 for b in range(w))
    return bits


def features(vals_h, vals_l, mode, beta_q):
    """Per-pin features from t_H and t_L (means or sums: only order matters,
    and every feature is linear-homogeneous, so sums give the same order).
    Mode 1 uses integer-style arithmetic D*4096 - beta_q*P exactly like C."""
    h = np.asarray(vals_h, float)
    l = np.asarray(vals_l, float)
    if mode == 0:
        return h, l
    P, D = h + l, h - l
    return P, D * 4096.0 - beta_q * P


def fit_beta_q(vals_h, vals_l):
    h, l = np.asarray(vals_h, float), np.asarray(vals_l, float)
    beta = np.polyfit(h + l, h - l, 1)[0]
    return int(np.clip(round(beta * 4096), -32768, 32767))


def build_w(vals_a, vals_b, grp_h, grp_l, G):
    bits = []
    for vals, grp in ((vals_a, grp_h), (vals_b, grp_l)):
        for gi in range(G):
            members = [p for p in range(len(grp)) if grp[p] == gi]
            bits.extend(lehmer_gray_bits(vals, members))
    return bits


def ordering_entropy(grp_h, grp_l, G, per_feature=False):
    """Entropy of w if in-group orderings are uniform: sum log2(g!)."""
    hs = []
    for grp in (grp_h, grp_l):
        h = 0.0
        for gi in range(G):
            g = int(np.sum(np.asarray(grp) == gi))
            h += math.lgamma(g + 1) / math.log(2)
        hs.append(h)
    return hs if per_feature else sum(hs)


def _h2(q):
    q = min(max(q, 1e-12), 1 - 1e-12)
    return -(q * math.log2(q) + (1 - q) * math.log2(1 - q))


def _bits_to_int(bits):
    return sum(b << i for i, b in enumerate(bits))


def _int_to_bytes(x, L):
    return bytes(((x >> (8 * i)) & 0xFF) for i in range((L + 7) // 8))


def _bytes_to_int(b):
    return sum(v << (8 * i) for i, v in enumerate(b))


# ------------------------------------------------------------------ helper data
def pack_helper(N, G, m, t, L, grp_h, grp_l, s_int, tag=b"", mode=1, beta_q=0):
    bq = beta_q & 0xFFFF
    core = bytes([VERSION, N, G, m, t, mode, bq >> 8, bq & 0xFF, (L >> 8) & 0xFF, L & 0xFF])
    core += bytes(int(x) & 0xFF for x in grp_h) + bytes(int(x) & 0xFF for x in grp_l)
    core += _int_to_bytes(s_int, L)
    return core + tag


def unpack_helper(blob):
    if len(blob) < 1 or blob[0] != VERSION:
        raise ValueError("bad helper version")
    if len(blob) < 10:
        raise ValueError("helper truncated")
    N, G, m, t, mode = blob[1], blob[2], blob[3], blob[4], blob[5]
    bq = (blob[6] << 8) | blob[7]
    beta_q = bq - 65536 if bq & 0x8000 else bq
    L = (blob[8] << 8) | blob[9]
    o = 10
    grp_h = list(blob[o:o + N]); o += N
    grp_l = list(blob[o:o + N]); o += N
    nb = (L + 7) // 8
    s_int = _bytes_to_int(blob[o:o + nb]); o += nb
    tag = bytes(blob[o:o + 16])
    if len(tag) != 16:
        raise ValueError("helper truncated")
    if len(blob) != o + 16:                     # canonical encoding only (found by tests/test_adversarial.py:
        raise ValueError("trailing bytes")      # trailing bytes were accepted with the same key)
    return dict(N=N, G=G, m=m, t=t, mode=mode, beta_q=beta_q, L=L, grp_h=grp_h,
                grp_l=grp_l, s=s_int, tag=tag, core=bytes(blob[:o]))


def _w_bytes(w_int, L):
    return _int_to_bytes(w_int, L)


def derive_key(w_int, L, core):
    return hashlib.sha256(b"PUFKEY" + _w_bytes(w_int, L) + core).digest()


def derive_tag(w_int, L, core):
    return hashlib.sha256(b"PUFTAG" + _w_bytes(w_int, L) + core).digest()[:16]


def fingerprint(key):
    return hashlib.sha256(b"PUFFP" + key).digest()[:8]


# ------------------------------------------------------------------ enroll / reconstruct
def choose_m(L):
    for m in (5, 6, 7, 8):
        if (1 << m) - 1 >= L:
            return m
    raise ValueError(f"L={L} too long for m<=8")


def enroll(mean_h, mean_l, G=5, t=4, m=None, rng=None, mode=1, stress=(), noise=None,
           margin=3.0):
    """Returns dict(helper=bytes, key=bytes, w=int, L, budget...).
    stress: [(mean_h, mean_l), ...] at other temperatures / supplies measured
            during enrollment -> temperature-aware grouping.
    noise:  (sd_h, sd_l) per pin of the AVERAGED features (sd / sqrt(avg))."""
    N = len(mean_h)
    beta_q = fit_beta_q(mean_h, mean_l) if mode == 1 else 0
    fa, fb = features(mean_h, mean_l, mode, beta_q)
    dropped = 0
    if stress or noise is not None:
        sa = [features(h, l, mode, beta_q)[0] for h, l in stress]
        sb = [features(h, l, mode, beta_q)[1] for h, l in stress]
        na = nb = None
        if noise is not None:
            sh, sl = np.asarray(noise[0], float), np.asarray(noise[1], float)
            if mode == 0:
                na, nb = sh, sl
            else:
                na = np.hypot(sh, sl)
                nb = np.hypot(4096 * np.hypot(sh, sl), abs(beta_q) * np.hypot(sh, sl))
        grp_h, d1 = robust_groups(fa, sa, G, na, margin)
        grp_l, d2 = robust_groups(fb, sb, G, nb, margin)
        dropped = d1 + d2
    else:
        grp_h = interleaved_groups(fa, G)
        grp_l = interleaved_groups(fb, G)
    bits = build_w(fa, fb, grp_h, grp_l, G)
    L = len(bits)
    m = m or choose_m(L)
    code = BCH(m, t)
    k_short = L - code.nk
    if k_short <= 0:
        raise ValueError(f"L={L} bits cannot carry BCH(m={m},t={t}) parity {code.nk}")
    rand = (rng.getrandbits(k_short) if rng is not None else secrets.randbits(k_short))
    c = code.encode(rand)
    assert c >> L == 0
    w = _bits_to_int(bits)
    s = c ^ w
    core = pack_helper(N, G, m, t, L, grp_h, grp_l, s, mode=mode, beta_q=beta_q)
    tag = derive_tag(w, L, core)
    H = ordering_entropy(grp_h, grp_l, G)
    HA, HB = ordering_entropy(grp_h, grp_l, G, per_feature=True)
    i, j = np.triu_indices(N, 1)
    agree = float(np.mean(np.sign(fa[i] - fa[j]) == np.sign(fb[i] - fb[j])))
    # ESTIMATE: feature B adds ~h2(agreement) of its bits given feature A
    # (independent orderings -> agreement 0.5 -> h2 = 1; identical -> 0)
    H_adj = HA + HB * _h2(agree)
    return dict(helper=core + tag, key=derive_key(w, L, core), w=w, L=L, m=m, t=t, G=G,
                mode=mode, beta_q=beta_q, feature_pair_agreement=agree, dropped_pins=dropped,
                entropy_bits_naive=H, entropy_bits=H_adj, leakage_bits=code.nk,
                residual_bits=H_adj - code.nk, k_short=k_short)


def helper_anchor(helper):
    """16-byte digest of a helper blob, stored on-device (OTP/NVM) at enrolment."""
    return hashlib.sha256(b"PUFANCHOR" + bytes(helper)).digest()[:16]


def reconstruct(helper, vals_h, vals_l, uniform=False, anchor=None, policy=None):
    """vals_*: per-pin means or sums (only the order matters).
    Returns (status, key or None, n_errors). status 0 ok, 1 ECC fail,
    2 tag mismatch, 3 bad helper.
    Hardening options (defaults reproduce the original behaviour):
      uniform -- every secret-dependent failure returns status 1
      anchor  -- reject any helper whose helper_anchor() differs (status 3)
      policy  -- dict of header fields the helper must match (N, G, m, t,
                 mode, beta_q, L); reject otherwise (status 3)"""
    if anchor is not None and helper_anchor(helper) != anchor:
        return 3, None, -1
    st, key, ne = _reconstruct(helper, vals_h, vals_l, policy)
    if uniform and st in (1, 2):
        return 1, None, -1
    return st, key, ne


def _reconstruct(helper, vals_h, vals_l, policy=None):
    try:
        h = unpack_helper(helper)
    except ValueError:
        return 3, None, -1
    if policy is not None and any(h[k] != v for k, v in policy.items()):
        return 3, None, -1
    # same header validation as the C firmware (found by the N5 fuzzer: the
    # reference raised on m outside 5..8 instead of rejecting the helper)
    if (h["N"] != len(vals_h) or h["G"] < 1 or not 5 <= h["m"] <= 8 or h["mode"] > 1
            or h["L"] > (1 << h["m"]) - 1):
        return 3, None, -1
    if not 1 <= h["t"] <= BCH_MAX_T:
        return 1, None, -1                      # C: bch_decode() rejects -> ECC fail
    fa, fb = features(vals_h, vals_l, h["mode"], h["beta_q"])
    bits = build_w(fa, fb, h["grp_h"], h["grp_l"], h["G"])
    if len(bits) != h["L"]:
        return 3, None, -1
    try:
        code = BCH(h["m"], h["t"])
    except ValueError:                          # t too large for m: nothing decodable
        return 1, None, -1
    w_noisy = _bits_to_int(bits)
    c, nerr = code.decode(h["s"] ^ w_noisy, length=h["L"])
    if c is None:
        return 1, None, -1
    w = h["s"] ^ c
    if derive_tag(w, h["L"], h["core"]) != h["tag"]:
        return 2, None, nerr
    return 0, derive_key(w, h["L"], h["core"]), nerr


# ------------------------------------------------------------------ evaluation
def evaluate(helper, acqs, ref_fp, avg=64, trials=200, seed=0):
    """Key-failure rate per acquisition (condition). Each trial averages
    `avg` random rounds of t_H and t_L, reconstructs, and compares the key
    fingerprint with the enrolled one (the key itself is never stored)."""
    rng = np.random.default_rng(seed)
    out = []
    for a in acqs:
        th, tl = a.t_high, a.t_low
        R = th.shape[0]
        fails, errs = 0, []
        for _ in range(trials):
            idx = rng.choice(R, size=min(avg, R), replace=False)
            st, key, nerr = reconstruct(helper, np.nanmean(th[idx], 0), np.nanmean(tl[idx], 0))
            if st == 0 and fingerprint(key) == ref_fp:
                errs.append(nerr)
            else:
                fails += 1
        out.append(dict(file=a.path, vdd=a.get("vdd"), temp_c=a.get("temp_c"),
                        failure_rate=fails / trials,
                        mean_errors=float(np.mean(errs)) if errs else float("nan"),
                        max_errors=int(max(errs)) if errs else -1, trials=trials))
    return out


def bit_error_rate(enroll_info, acq, avg=64, trials=100, seed=0):
    """Raw BER of w' vs enrolled w (needs the enrollment w -- lab use only)."""
    rng = np.random.default_rng(seed)
    h = unpack_helper(enroll_info["helper"])
    L, w = enroll_info["L"], enroll_info["w"]
    R = acq.t_high.shape[0]
    tot = 0
    for _ in range(trials):
        idx = rng.choice(R, size=min(avg, R), replace=False)
        fa, fb = features(np.nanmean(acq.t_high[idx], 0), np.nanmean(acq.t_low[idx], 0),
                          h["mode"], h["beta_q"])
        bits = _bits_to_int(build_w(fa, fb, h["grp_h"], h["grp_l"], h["G"]))
        tot += bin(bits ^ w).count("1")
    return tot / (trials * L)


def design_space(enroll_acq, test_acqs, G_list=(3, 4, 5, 6), t_list=(1, 2, 3, 4, 5, 6, 7),
                 avg=64, trials=100, seed=0, mode=1, stress_acqs=(), margin=3.0):
    """Trade-off table: residual entropy bits vs worst-case failure rate."""
    import random
    rows = []
    mh, ml = enroll_acq.mean("tH"), enroll_acq.mean("tL")
    stress = [(x.mean("tH"), x.mean("tL")) for x in stress_acqs]
    noise = noise_of(enroll_acq, avg) if stress_acqs else None
    for G in G_list:
        for t in t_list:
            try:
                e = enroll(mh, ml, G=G, t=t, rng=random.Random(seed), mode=mode,
                           stress=stress, noise=noise, margin=margin)
            except ValueError:
                continue
            ev = evaluate(e["helper"], test_acqs, fingerprint(e["key"]), avg=avg, trials=trials, seed=seed)
            rows.append(dict(mode=mode, robust=bool(stress_acqs), dropped=e["dropped_pins"],
                             G=G, t=t, L=e["L"], m=e["m"], entropy=e["entropy_bits"],
                             leakage=e["leakage_bits"], residual=e["residual_bits"],
                             worst_failure=max(r["failure_rate"] for r in ev),
                             mean_failure=float(np.mean([r["failure_rate"] for r in ev]))))
    return rows


def noise_of(acq, avg):
    """Per-pin sd of the averaged t_H and t_L (single-shot sd / sqrt(avg))."""
    return (np.nanstd(acq.t_high, 0) / math.sqrt(avg), np.nanstd(acq.t_low, 0) / math.sqrt(avg))
