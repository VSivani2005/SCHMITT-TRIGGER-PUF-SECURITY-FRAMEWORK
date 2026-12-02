"""Applications of the Schmitt-trigger GPIO PUF, evaluated on the twin.

A1  Device identification / anti-counterfeiting over a large fleet
    (genuine vs impostor rank-correlation scores -> FAR, FRR, EER, rank-1 ID)
A2  Key-based mutual authentication + AES-GCM telemetry (the CORRECT use of a
    weak PUF): PUF -> fuzzy extractor -> HKDF -> HMAC challenge-response and
    authenticated encryption. Success rate across conditions, message sizes.
A3  Raw-CRP authentication (how the base paper's PUF would be used directly):
    FRR across conditions and how fast an eavesdropper can forge responses
    after recording q sessions (Bradley-Terry model on observed comparisons).
"""
import hashlib
import hmac
import math
import os
import random

import numpy as np

from pufkit import metrics as M, keygen as K
from .physics import TwinDevice


def _rank(x):
    return np.argsort(np.argsort(x, axis=-1), axis=-1).astype(float)


def _spearman_matrix(Q, E):
    """Q [q, N], E [m, N] -> Spearman correlation matrix [q, m]."""
    rq, re = _rank(Q), _rank(E)
    rq = (rq - rq.mean(1, keepdims=True)) / rq.std(1, keepdims=True)
    re = (re - re.mean(1, keepdims=True)) / re.std(1, keepdims=True)
    return rq @ re.T / Q.shape[1]


def _random_condition(rng):
    return dict(temp_c=float(rng.uniform(5, 65)), vdd=float(rng.uniform(3.0, 3.6)))


# ======================================================================= A1
def a1_identification(p, fleet_sizes=(100, 1000), queries=300, avg=16, enroll_avg=256, seed=0):
    rng = np.random.default_rng(seed)
    out = []
    for m in fleet_sizes:
        devs = [TwinDevice(p, 300000 + k) for k in range(m)]
        E = np.array([np.mean(d.measure(enroll_avg)[1], 0) for d in devs])
        ids = rng.integers(m, size=queries)
        Q = np.array([np.mean(devs[i].measure(avg, **_random_condition(rng))[1], 0) for i in ids])
        S = _spearman_matrix(Q, E)
        genuine = S[np.arange(queries), ids]
        mask = np.ones_like(S, bool)
        mask[np.arange(queries), ids] = False
        impostor = S[mask]
        rank1 = float(np.mean(np.argmax(S, 1) == ids))
        th = np.linspace(-0.2, 1.0, 1201)
        far = np.array([np.mean(impostor >= t) for t in th])
        frr = np.array([np.mean(genuine < t) for t in th])
        k = int(np.argmin(np.abs(far - frr)))
        t0 = th[np.argmax(far <= 1e-6)] if np.any(far <= 1e-6) else float("nan")
        out.append(dict(fleet=m, queries=queries, avg=avg, rank1=rank1,
                        genuine_mean=float(genuine.mean()), genuine_min=float(genuine.min()),
                        impostor_mean=float(impostor.mean()), impostor_max=float(impostor.max()),
                        eer=float((far[k] + frr[k]) / 2), eer_threshold=float(th[k]),
                        frr_at_far0=float(np.mean(genuine < impostor.max())),
                        decidability=float(abs(genuine.mean() - impostor.mean()) /
                                           math.sqrt(0.5 * (genuine.var() + impostor.var())))))
    return out


# ======================================================================= A2
def hkdf(key, info, length=32):
    prk = hmac.new(b"\x00" * 32, key, hashlib.sha256).digest()
    return hmac.new(prk, info + b"\x01", hashlib.sha256).digest()[:length]


def a2_protocol(p, config, m=10, sessions=200, avg=64, seed=0):
    """Server: (ID, helper, K_auth, K_enc). Session:
         S->D  Ns (16 B)
         D     measure, reconstruct K, derive K_auth/K_enc
         D->S  Nd (16 B), tag_D = HMAC(K_auth, "D"|ID|Ns|Nd) (32 B)
         S->D  tag_S = HMAC(K_auth, "S"|ID|Nd|Ns)           (32 B)
         D->S  AES-GCM(K_enc, nonce, telemetry, aad = ID|counter)
    Conditions are random over 5-65 degC and 3.0-3.6 V for every session."""
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    rng = np.random.default_rng(seed)
    succ, fails_by_cause = 0, {"reconstruct": 0, "mac": 0, "decrypt": 0}
    total = 0
    sizes = None
    for k in range(m):
        d = TwinDevice(p, 400000 + k)
        eh, el = d.sums(256)
        from .experiments import STRESS_CORNERS
        stress = [d.sums(256, **c) for c in STRESS_CORNERS]
        sd = math.sqrt(avg * d.sigma_w ** 2 / 2 + (avg * d.sigma_d) ** 2 / 2)
        e = K.enroll(eh / 256 * avg, el / 256 * avg, G=config["G"], t=config["t"], mode=config["mode"],
                     rng=random.Random(k), stress=[(h / 256 * avg, l / 256 * avg) for h, l in stress],
                     noise=(np.full(p.n_pins, sd),) * 2, margin=config["margin"])
        dev_id = f"dev{k:04d}".encode()
        srv_auth, srv_enc = hkdf(e["key"], b"auth"), hkdf(e["key"], b"enc")
        for s in range(sessions):
            total += 1
            Ns = os.urandom(16)
            sh, sl = d.sums(avg, **_random_condition(rng))
            st, key, _ = K.reconstruct(e["helper"], sh, sl)
            if st != 0:
                fails_by_cause["reconstruct"] += 1
                continue
            k_auth, k_enc = hkdf(key, b"auth"), hkdf(key, b"enc")
            Nd = os.urandom(16)
            tag_d = hmac.new(k_auth, b"D" + dev_id + Ns + Nd, hashlib.sha256).digest()
            if not hmac.compare_digest(tag_d, hmac.new(srv_auth, b"D" + dev_id + Ns + Nd, hashlib.sha256).digest()):
                fails_by_cause["mac"] += 1
                continue
            payload = np.round(rng.normal(25, 3, 8), 2).astype(np.float32).tobytes()   # 8 sensor values
            nonce = os.urandom(12)
            aad = dev_id + s.to_bytes(4, "big")
            ct = AESGCM(k_enc).encrypt(nonce, payload, aad)
            try:
                pt = AESGCM(srv_enc).decrypt(nonce, ct, aad)
                ok = pt == payload
            except Exception:
                ok = False
            if not ok:
                fails_by_cause["decrypt"] += 1
                continue
            succ += 1
            sizes = dict(challenge_B=16, device_reply_B=16 + 32, server_reply_B=32,
                         telemetry_B=12 + len(ct), helper_B=len(e["helper"]))
    return dict(devices=m, sessions=total, success_rate=succ / total, failures=fails_by_cause,
                sizes=sizes, config=config)


# ======================================================================= A3
def a3_raw_crp(p, q_list=(0, 1, 2, 3, 5, 10, 20), m=10, trials=50, avg=16, frr_target=0.01, seed=0):
    """Raw-CRP authentication: server stores enrolled 128-bit responses,
    device returns its raw response, accept if HD <= tau (tau set for FRR
    <= frr_target across conditions). Eavesdropper records q sessions,
    fits a Bradley-Terry ranking model, forges answers to fresh challenges."""
    rng = np.random.default_rng(seed)
    N = p.n_pins
    rows = []
    hd_genuine, forge = [], {q: [] for q in q_list}
    for k in range(m):
        d = TwinDevice(p, 500000 + k)
        Pe = np.mean(d.measure(256)[1], 0)
        for _ in range(trials):
            ch = M.gen_challenges(1, 128, N, seed=int(rng.integers(1e9)))
            ref = M.responses(Pe, ch)[0]
            Pd = np.mean(d.measure(avg, **_random_condition(rng))[1], 0)
            hd_genuine.append(int(np.sum(M.responses(Pd, ch)[0] != ref)))
        for q in q_list:
            for _ in range(trials // 5):
                obs = M.gen_challenges(max(q, 1), 128, N, seed=int(rng.integers(1e9)))[:q]
                fresh = M.gen_challenges(1, 128, N, seed=int(rng.integers(1e9)))
                ref = M.responses(Pe, fresh)[0]
                if q == 0:
                    guess = rng.random(128) < 0.5
                else:
                    Pobs = np.mean(d.measure(avg)[1], 0)
                    y = M.responses(Pobs, obs).reshape(-1).astype(float)
                    w = M._logreg_fit(M.features_ranking(obs, N), y, l2=1e-2)
                    guess = M.responses(w, fresh)[0]
                forge[q].append(int(np.sum(guess != ref)))
    hd_genuine = np.array(hd_genuine)
    tau = int(np.percentile(hd_genuine, 100 * (1 - frr_target)))
    for q in q_list:
        f = np.array(forge[q])
        rows.append(dict(observed_sessions=q, observed_comparisons=128 * q, forge_success=float(np.mean(f <= tau)),
                         forge_hd_median=float(np.median(f))))
    return dict(tau=tau, frr=float(np.mean(hd_genuine > tau)), genuine_hd_median=float(np.median(hd_genuine)),
                genuine_hd_p99=float(np.percentile(hd_genuine, 99)), attack=rows,
                distinct_pairs=N * (N - 1) // 2)
