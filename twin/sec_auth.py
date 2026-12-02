"""N6 -- authentication threat evaluation, N8 -- unified modelling-attack
benchmark, CM -- countermeasure evaluation (security AND reliability).

Two separate threat models:
  raw-CRP authentication   the server sends 128 pair challenges, the device
                           returns comparison bits, the server accepts within
                           Hamming distance tau (A3)
  key-based authentication the PUF key (N4) -> HKDF -> HMAC mutual
                           challenge-response + AES-GCM telemetry (A2); CRPs
                           never leave the device
"""
import hashlib
import hmac
import math
import os
import time
import warnings

import numpy as np

from pufkit import audit as AU, keygen as K, metrics as M
from . import experiments as E
from .applications import hkdf
from .physics import TwinDevice
from .uq import clopper_pearson, bootstrap_mean_ci


def _rate(k, n):
    lo, hi = clopper_pearson(k, n)
    return dict(success=k / n if n else float("nan"), k=k, n=n, ci95=[lo, hi])


# ================================================================== N6
class Server:
    def __init__(self, nonce_bytes=16, check_counter=True, revocation=True, rng=None):
        self.nonce_bytes, self.check_counter, self.revocation = nonce_bytes, check_counter, revocation
        self.rng = rng or np.random.default_rng(0)
        self.keys, self.last_ctr, self.revoked = {}, {}, set()

    def register(self, dev_id, key, epoch=0):
        self.keys[dev_id] = (hkdf(key, b"auth"), hkdf(key, b"enc"), epoch)
        self.last_ctr[dev_id] = -1

    def rotate(self, dev_id, new_key):
        old = self.keys[dev_id]
        if self.revocation:
            self.revoked.add(old[0])
        self.register(dev_id, new_key, old[2] + 1)

    def challenge(self):
        return self.rng.bytes(self.nonce_bytes)

    def verify_device(self, dev_id, ns, nd, tag):
        ka = self.keys[dev_id][0]
        return hmac.compare_digest(tag, hmac.new(ka, b"D" + dev_id + ns + nd, hashlib.sha256).digest())

    def server_tag(self, dev_id, ns, nd):
        return hmac.new(self.keys[dev_id][0], b"S" + dev_id + nd + ns, hashlib.sha256).digest()

    def accept_telemetry(self, dev_id, ctr, nonce, ct):
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        try:
            AESGCM(self.keys[dev_id][1]).decrypt(nonce, ct, dev_id + ctr.to_bytes(4, "big"))
        except Exception:
            return False
        if self.check_counter:
            if ctr <= self.last_ctr[dev_id]:
                return False
            self.last_ctr[dev_id] = ctr
        return True


class Device:
    def __init__(self, dev_id, key, gcm_nonce="random", boot_every=0, rng=None):
        self.id, self.key = dev_id, key
        self.ka, self.ke = hkdf(key, b"auth"), hkdf(key, b"enc")
        self.gcm_nonce, self.boot_every = gcm_nonce, boot_every
        self.ctr, self.sessions = 0, 0
        self.rng = rng or np.random.default_rng(1)

    def respond(self, ns):
        nd = self.rng.bytes(16)
        return nd, hmac.new(self.ka, b"D" + self.id + ns + nd, hashlib.sha256).digest()

    def check_server(self, ns, nd, tag):
        return hmac.compare_digest(tag, hmac.new(self.ka, b"S" + self.id + nd + ns, hashlib.sha256).digest())

    def telemetry(self, payload):
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        self.sessions += 1
        if self.boot_every and self.sessions % self.boot_every == 0:
            self.ctr = 0                              # counter lost at reboot (flawed variant)
        if self.gcm_nonce == "random":
            nonce = self.rng.bytes(12)
        else:
            nonce = self.ctr.to_bytes(12, "big")
        ctr = self.ctr
        self.ctr += 1
        return ctr, nonce, AESGCM(self.ke).encrypt(nonce, payload, self.id + ctr.to_bytes(4, "big"))


def _session(srv, dev):
    ns = srv.challenge()
    nd, tag = dev.respond(ns)
    ok_d = srv.verify_device(dev.id, ns, nd, tag)
    ok_s = dev.check_server(ns, nd, srv.server_tag(dev.id, ns, nd))
    payload = np.round(dev.rng.normal(25, 3, 8), 2).astype(np.float32).tobytes()
    ctr, nonce, ct = dev.telemetry(payload)
    ok_t = srv.accept_telemetry(dev.id, ctr, nonce, ct)
    return dict(ns=ns, nd=nd, tag=tag, ctr=ctr, nonce=nonce, ct=ct, payload=payload, ok=ok_d and ok_s and ok_t)


def n6_key_based(trials=400, seed=0):
    rng = np.random.default_rng(seed)
    key = rng.bytes(32)
    out = {}
    t0 = time.perf_counter()
    # 1. replay versus nonce size and generation: see n6_nonce_study()
    # 2. telemetry replay: naive server vs monotonic counter
    for chk in (False, True):
        k = 0
        for _ in range(trials // 4):
            srv = Server(check_counter=chk, rng=np.random.default_rng(rng.integers(1 << 31)))
            dev = Device(b"dev0", key, rng=np.random.default_rng(rng.integers(1 << 31)))
            srv.register(b"dev0", key)
            r = _session(srv, dev)
            _session(srv, dev)
            k += srv.accept_telemetry(b"dev0", r["ctr"], r["nonce"], r["ct"])
        out[f"replay telemetry, server {'checks' if chk else 'ignores'} counter"] = _rate(k, trials // 4)
    # 3. GCM nonce reuse: counter nonces reset at reboot vs random nonces
    for mode, boot in (("counter", 10), ("random", 10)):
        reuse = rec_pt = n = 0
        for _ in range(trials // 8):
            srv = Server(check_counter=False, rng=np.random.default_rng(rng.integers(1 << 31)))
            dev = Device(b"dev0", key, gcm_nonce=mode, boot_every=boot, rng=np.random.default_rng(rng.integers(1 << 31)))
            srv.register(b"dev0", key)
            seen = {}
            for _ in range(30):
                r = _session(srv, dev)
                n += 1
                if r["nonce"] in seen:
                    reuse += 1
                    a = seen[r["nonce"]]                           # attacker knows a's plaintext (known format)
                    ks = bytes(x ^ y for x, y in zip(a["ct"][:len(a["payload"])], a["payload"]))
                    guess = bytes(x ^ y for x, y in zip(r["ct"][:len(ks)], ks))
                    rec_pt += guess == r["payload"]
                else:
                    seen[r["nonce"]] = r
        out[f"GCM nonce reuse, {mode} nonces, reboot every 10 sessions"] = dict(
            reuse_per_session=reuse / n, plaintext_recovered=_rate(rec_pt, max(reuse, 1)) if reuse else _rate(0, n), sessions=n)
    # 4. challenge prediction / 5. impersonation without the key
    srv = Server(rng=np.random.default_rng(3))
    dev = Device(b"dev0", key, rng=np.random.default_rng(4))
    srv.register(b"dev0", key)
    obs = [_session(srv, dev) for _ in range(200)]
    k = 0
    for _ in range(trials):
        ns = srv.challenge()
        nd = rng.bytes(16)
        guess = max(obs, key=lambda r: sum(a == b for a, b in zip(r["ns"], ns)))["tag"]   # best-matching observed tag
        k += srv.verify_device(b"dev0", ns, nd, guess)
    out["predict device tag from 200 observed exchanges"] = _rate(k, trials)
    k = sum(srv.verify_device(b"dev0", srv.challenge(), rng.bytes(16), rng.bytes(32)) for _ in range(trials))
    out["impersonation with random tag"] = _rate(k, trials)
    # 6. desynchronisation: drop / duplicate / reorder messages; safety and liveness
    for pfault in (0.05, 0.2):
        srv = Server(rng=np.random.default_rng(5))
        dev = Device(b"dev0", key, rng=np.random.default_rng(6))
        srv.register(b"dev0", key)
        false_accept = lockout = 0
        next_ok = []
        pending = []
        for s in range(trials):
            fault = rng.random() < pfault
            r = _session(srv, dev) if not fault else None
            if fault:
                kind = rng.integers(3)
                ns = srv.challenge()
                nd, tag = dev.respond(ns)
                ctr, nonce, ct = dev.telemetry(b"x" * 32)
                if kind == 0:                    # telemetry dropped
                    pass
                elif kind == 1:                  # telemetry duplicated
                    srv.accept_telemetry(b"dev0", ctr, nonce, ct)
                    false_accept += srv.accept_telemetry(b"dev0", ctr, nonce, ct)
                else:                            # delivered late, after a newer message
                    pending.append((ctr, nonce, ct))
                r2 = _session(srv, dev)
                next_ok.append(r2["ok"])
                for c in pending:
                    false_accept += srv.accept_telemetry(b"dev0", *c)
                pending = []
        out[f"desynchronisation, fault prob {pfault}"] = dict(
            duplicate_or_stale_accepted=false_accept, next_session_success=_rate(int(sum(next_ok)), len(next_ok)))
    out["seconds"] = time.perf_counter() - t0
    return out


def n6_nonce_study(trials=2_000_000, seed=11, quick=False):
    """Server-nonce size and nonce generation. Analytic probability next to a
    Monte-Carlo estimate with a Clopper-Pearson interval; a zero count only
    bounds the rate by the number of trials, so the analytic value is the
    claim and the simulation checks it where hits are observable.
      replay      : attacker recorded R sessions; the server's fresh nonce
                    matches one of them (hits confirmed through HMAC verify)
      collision   : the server repeats one of its own nonces within S sessions
      predictable : counter nonce; attacker pre-queries the device with the
                    next nonce and plays the answer to the server
      reused      : server RNG re-seeded identically at every reboot"""
    rng = np.random.default_rng(seed)
    key = rng.bytes(32)
    out = dict(replay={}, collision={}, predictable={}, reused={})
    n_tr = 200_000 if quick else trials
    for b in (8, 12, 16, 20, 24, 32, 64, 128):
        for R in (20, 1000):
            pa = -math.expm1(R * math.log1p(-2.0 ** -b)) if b < 1000 else 0.0   # P(fresh in R independent draws)
            hits = done = confirmed = 0
            if b <= 62:
                blk = 20000
                while done < n_tr:
                    rec = rng.integers(0, 1 << b, R, dtype=np.int64)
                    fresh = rng.integers(0, 1 << b, blk, dtype=np.int64)
                    hit = np.isin(fresh, rec)
                    hits += int(hit.sum())
                    done += blk
                # confirm a sample of hits end-to-end: a replayed (nd, tag) for the same ns verifies
                srv = Server(nonce_bytes=16, rng=np.random.default_rng(1))
                dev = Device(b"dev0", key, rng=np.random.default_rng(2))
                srv.register(b"dev0", key)
                for _ in range(min(hits, 20)):
                    ns = rng.bytes(16)
                    nd, tag = dev.respond(ns)
                    confirmed += srv.verify_device(b"dev0", ns, nd, tag)
            else:
                done = n_tr                          # 2^-b far below 1/trials: the simulation can only bound it
                hits = 0
            lo, hi = clopper_pearson(hits, done)
            out["replay"][f"{b}-bit, {R} recorded"] = dict(
                analytic=pa, simulated=hits / done, ci95=[lo, hi], trials=done, hits=hits,
                hits_confirmed_by_protocol=confirmed,
                expected_attempts=(1 / pa) if pa > 0 else float("inf"))
    for b in (16, 24, 32, 48, 64, 96, 128):
        for S in (10_000, 1_000_000):
            pa = -math.expm1(-S * (S - 1) / 2 / 2.0 ** b)
            sim = None
            if b <= 32 and S <= 10_000:
                L = 400 if quick else 2000
                rep = sum(len(np.unique(rng.integers(0, 1 << b, S, dtype=np.int64))) < S for _ in range(L))
                sim = dict(rate=rep / L, ci95=clopper_pearson(rep, L), lifetimes=L)
            out["collision"][f"{b}-bit, {S} sessions"] = dict(analytic=pa, simulated=sim)
    # predictable (counter) nonces: pre-play attack through the real protocol
    n = 200 if quick else 2000
    k = 0
    for t in range(n):
        srv = Server(rng=np.random.default_rng(t))
        srv.challenge = (lambda c=[t * 1000]: (c.__setitem__(0, c[0] + 1) or c[0].to_bytes(16, "big")))
        dev = Device(b"dev0", key, rng=np.random.default_rng(10 ** 6 + t))
        srv.register(b"dev0", key)
        for _ in range(5):
            _session(srv, dev)
        nxt = (t * 1000 + 6).to_bytes(16, "big")            # attacker predicts the next counter value
        nd, tag = dev.respond(nxt)                           # ... and asks the device (it answers any challenge)
        ns = srv.challenge()
        k += srv.verify_device(b"dev0", ns, nd, tag) and ns == nxt
    out["predictable"]["counter nonce, pre-play via the device"] = _rate(k, n)
    k = 0
    for t in range(n):
        srv = Server(rng=np.random.default_rng(t))
        dev = Device(b"dev0", key, rng=np.random.default_rng(10 ** 6 + t))
        srv.register(b"dev0", key)
        ns0 = srv.challenge()
        nd0, tag0 = dev.respond(ns0)                         # attacker records the first session
        srv.rng = np.random.default_rng(t)                   # reboot with the same seed: nonce stream repeats
        k += srv.verify_device(b"dev0", srv.challenge(), nd0, tag0)
    out["reused"]["server RNG re-seeded identically at reboot, replay first session"] = _rate(k, n)
    k = 0
    for t in range(n):
        srv = Server(rng=np.random.default_rng(t))
        dev = Device(b"dev0", key, rng=np.random.default_rng(10 ** 6 + t))
        srv.register(b"dev0", key)
        ns0 = srv.challenge()
        nd0, tag0 = dev.respond(ns0)
        srv.rng = np.random.default_rng(rng.integers(1 << 62))   # reboot, fresh seed (correct)
        k += srv.verify_device(b"dev0", srv.challenge(), nd0, tag0)
    out["reused"]["server RNG freshly seeded at reboot, replay first session"] = _rate(k, n)
    return out


def n6_protocol_extended(quick=False, seed=21):
    """More protocol attacks, each through the real HMAC/AES-GCM code.
    Random forgeries are only checked against their analytic rate (2^-256 for a
    32-byte HMAC tag); the simulation can do no more than confirm zero."""
    rng = np.random.default_rng(seed)
    key_a, key_b = rng.bytes(32), rng.bytes(32)
    out = {}
    nf = 5_000 if quick else 100_000
    srv = Server(rng=np.random.default_rng(1))
    srv.register(b"devA", key_a)
    srv.register(b"devB", key_b)
    dA = Device(b"devA", key_a, rng=np.random.default_rng(2))
    dB = Device(b"devB", key_b, rng=np.random.default_rng(3))
    k = sum(srv.verify_device(b"devA", srv.challenge(), rng.bytes(16), rng.bytes(32)) for _ in range(nf))
    out["device impersonation, random tag"] = dict(_rate(k, nf), analytic=2.0 ** -256)
    k = sum(dA.check_server(rng.bytes(16), rng.bytes(16), rng.bytes(32)) for _ in range(nf))
    out["server impersonation, random tag"] = dict(_rate(k, nf), analytic=2.0 ** -256)
    n = 1000 if quick else 20000
    k = 0
    for _ in range(n):                                   # A's answer presented as B (identity bound in the MAC)
        ns = srv.challenge()
        nd, tag = dA.respond(ns)
        k += srv.verify_device(b"devB", ns, nd, tag)
    out["cross-device replay (A's answer as B)"] = _rate(k, n)
    k = 0
    for _ in range(n):                                   # device's own tag reflected back as the server's
        ns = srv.challenge()
        nd, tag = dA.respond(ns)
        k += dA.check_server(ns, nd, tag)
    out["reflection (device tag returned as server tag)"] = _rate(k, n)
    k = 0
    for _ in range(n):                                   # attacker forwards both directions in real time
        ns = srv.challenge()
        nd, tag = dA.respond(ns)
        k += srv.verify_device(b"devA", ns, nd, tag)
    out["relay / man-in-the-middle forwarding (no distance bounding)"] = dict(
        _rate(k, n), note="expected 100%: authentication proves possession of the key, not proximity; "
                          "use distance bounding or bind the session to the physical channel if relays matter")
    # desynchronisation: telemetry lost or delivered late, strict monotonic counter
    S = 2000 if quick else 20000
    desync = {}
    for loss, reorder in ((0.0, 0.0), (0.01, 0.0), (0.1, 0.0), (0.3, 0.0), (0.1, 0.1), (0.3, 0.3)):
        s2 = Server(rng=np.random.default_rng(5))
        dv = Device(b"devA", key_a, rng=np.random.default_rng(6))
        s2.register(b"devA", key_a)
        late, acc_on_time, sent_on_time, rej_genuine, run, worst_run = [], 0, 0, 0, 0, 0
        for i in range(S):
            msg = dv.telemetry(b"x" * 16)
            r = rng.random()
            if r < loss:
                continue
            if r < loss + reorder:
                late.append(msg)                          # delivered after the next on-time message
                continue
            sent_on_time += 1
            ok = s2.accept_telemetry(b"devA", *msg)
            acc_on_time += ok
            run = 0 if ok else run + 1
            worst_run = max(worst_run, run)
            rej_genuine += not ok
            while late:
                m = late.pop()
                rej_genuine += not s2.accept_telemetry(b"devA", *m)
        auth_ok = sum(_session(s2, dv)["ok"] for _ in range(20))
        desync[f"loss {loss:.2f}, reorder {reorder:.2f}"] = dict(
            on_time_accepted=acc_on_time / max(sent_on_time, 1), genuine_rejected=rej_genuine,
            longest_rejection_run=worst_run, authentication_after=auth_ok / 20)
    out["desynchronisation"] = desync
    # device counter rollback (NVM wiped): server rejects until the counter passes its old value
    s3 = Server(rng=np.random.default_rng(7))
    s3.register(b"devA", key_a)
    dv = Device(b"devA", key_a, rng=np.random.default_rng(8))
    for _ in range(500):
        s3.accept_telemetry(b"devA", *dv.telemetry(b"y" * 16))
    dv.ctr = 0
    rej = 0
    for _ in range(600):
        rej += not s3.accept_telemetry(b"devA", *dv.telemetry(b"y" * 16))
    out["device counter rollback after NVM wipe"] = dict(
        messages_rejected=rej, before_reset=500,
        note="availability loss, not a security loss: the server rejects until the counter exceeds its old value; "
             "re-key (new epoch) on reset instead")
    out["key separation (HKDF auth vs enc)"] = dict(distinct=hkdf(key_a, b"auth") != hkdf(key_a, b"enc"))
    return out


def n6_key_based_cloning(p, cfg, m=6):
    """Physical clone attempts: another genuine board of the same model given
    the victim's helper (substitution) cannot reproduce the key."""
    from .sec_helper import enrolled_devices
    devs = enrolled_devices(p, cfg, m)
    k = n = 0
    for a, (da, ea) in enumerate(devs):
        for b, (db, eb) in enumerate(devs):
            if a != b:
                st, key, _ = K.reconstruct(ea["helper"], *db.sums(64))
                k += st == 0 and key == ea["key"]
                n += 1
    return _rate(k, n)


def n6_raw_crp(p, m=6, sessions=(1, 2, 3, 5, 10), trials=40, k_bits=128, frr=0.01, seed=0):
    """Raw-CRP scheme: tau for FRR 1 % at random operating points; attacks:
    lookup replay (answer only bits already seen) and Bradley-Terry cloning."""
    rng = np.random.default_rng(seed)
    N = p.n_pins
    i_all, j_all = np.triu_indices(N, 1)
    res = {"lookup replay": {}, "Bradley-Terry clone": {}}
    taus = []
    t0 = time.perf_counter()
    devs = [TwinDevice(p, 120000 + k) for k in range(m)]
    for d in devs:
        ref = np.mean(d.measure(64)[1], 0)
        gen = []
        for _ in range(trials):
            idx = rng.choice(len(i_all), k_bits, replace=False)
            P = np.mean(d.measure(16, temp_c=float(rng.uniform(5, 65)), vdd=float(rng.uniform(3.0, 3.6)))[1], 0)
            gen.append(int(np.sum((ref[i_all[idx]] > ref[j_all[idx]]) != (P[i_all[idx]] > P[j_all[idx]]))))
        taus.append(int(np.quantile(gen, 1 - frr)))
    tau = int(np.max(taus))
    for q in sessions:
        k_l = k_b = n = 0
        for d in devs:
            ref = np.mean(d.measure(64)[1], 0)
            for _ in range(trials // 4 or 1):
                seen = {}
                X, y = [], []
                for _s in range(q):
                    idx = rng.choice(len(i_all), k_bits, replace=False)
                    P = np.mean(d.measure(16)[1], 0)
                    for c in idx:
                        b = int(P[i_all[c]] > P[j_all[c]])
                        seen[c] = b
                        x = np.zeros(N); x[i_all[c]] = 1; x[j_all[c]] = -1
                        X.append(x); y.append(b)
                idx = rng.choice(len(i_all), k_bits, replace=False)
                truth = ref[i_all[idx]] > ref[j_all[idx]]
                look = np.array([seen.get(c, rng.integers(2)) for c in idx], bool)
                w = M._logreg_fit(np.array(X), np.array(y, float), l2=1e-3)
                xs = np.zeros((k_bits, N)); xs[np.arange(k_bits), i_all[idx]] = 1; xs[np.arange(k_bits), j_all[idx]] = -1
                bt = (xs @ w) > 0
                k_l += int(np.sum(look != truth)) <= tau
                k_b += int(np.sum(bt != truth)) <= tau
                n += 1
        res["lookup replay"][q] = _rate(k_l, n)
        res["Bradley-Terry clone"][q] = _rate(k_b, n)
    return dict(tau=tau, frr_target=frr, results=res, seconds=time.perf_counter() - t0)


def n6_threats(p, cfg, quick=False):
    return dict(key_based=n6_key_based(trials=80 if quick else 2000),
                nonces=n6_nonce_study(quick=quick),
                protocol=n6_protocol_extended(quick=quick),
                key_based_physical_clone=n6_key_based_cloning(p, cfg, m=4 if quick else 8),
                raw_crp=n6_raw_crp(p, m=3 if quick else 8, trials=12 if quick else 40,
                                   sessions=(1, 2, 5) if quick else (1, 2, 3, 5, 10)))


# ================================================================== N8
def _pairs(N):
    i, j = np.triu_indices(N, 1)
    return np.column_stack([i, j])


def _feats(ch, N):
    n = len(ch)
    raw = M.features_paper(ch)
    onehot = np.zeros((n, 2 * N))
    onehot[np.arange(n), ch[:, 0]] = 1
    onehot[np.arange(n), N + ch[:, 1]] = 1
    diff = np.zeros((n, N))
    diff[np.arange(n), ch[:, 0]] = 1
    diff[np.arange(n), ch[:, 1]] = -1
    return dict(raw=raw, onehot=onehot, diff=diff)


def _models(quick):
    warnings.filterwarnings("ignore", category=FutureWarning, module="sklearn")
    from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
    from sklearn.linear_model import LogisticRegression, LogisticRegressionCV
    from sklearn.neural_network import MLPClassifier
    return {
        "LR on raw challenge word (paper)": ("raw", lambda: LogisticRegression(C=1e4, max_iter=2000)),
        "Bradley-Terry (LR on e_i - e_j)": ("diff", lambda: LogisticRegression(C=1e3, fit_intercept=False, max_iter=2000)),
        "regularised ranking (BT, CV-tuned L2)": ("diff", lambda: LogisticRegressionCV(Cs=[0.01, 0.1, 1, 10, 100], cv=3,
                                                                                         fit_intercept=False, max_iter=2000)),
        "random forest (one-hot i, j)": ("onehot", lambda: RandomForestClassifier(n_estimators=100 if quick else 300,
                                                                                 random_state=0, n_jobs=1)),
        "gradient boosting (one-hot i, j)": ("onehot", lambda: HistGradientBoostingClassifier(max_iter=200, min_samples_leaf=5,
                                                                                                     random_state=0)),
        "MLP (one-hot i, j)": ("onehot", lambda: MLPClassifier(hidden_layer_sizes=(64,), max_iter=800, random_state=0)),
    }


def n8_benchmark(p, n_dev=10, sizes=(25, 50, 100, 200, 400, 800, 1600), test_frac=0.3, noise_A=(1, 16),
                 seed=0, quick=False):
    from sklearn.metrics import balanced_accuracy_score, roc_auc_score
    rng = np.random.default_rng(seed)
    N = p.n_pins
    pairs = _pairs(N)
    models = _models(quick)
    rows = []
    adaptive = []
    for dv in range(n_dev):
        d = TwinDevice(p, 130000 + dv)
        P0 = sum(d.phases_ns())
        Penv = sum(d.phases_ns(temp_c=65.0, vdd=3.0))
        per = d.measure(4000)[1]
        perm = rng.permutation(len(pairs))
        nt = int(test_frac * len(pairs))
        te, tr = pairs[perm[:nt]], pairs[perm[nt:]]
        te = np.concatenate([te, te[:, ::-1]])                   # both orientations
        Fte = _feats(te, N)
        y_true = (P0[te[:, 0]] > P0[te[:, 1]]).astype(int)
        y_env = (Penv[te[:, 0]] > Penv[te[:, 1]]).astype(int)
        for A in noise_A:
            for n in sizes:
                sel = tr[rng.integers(len(tr), size=n)]
                flip = rng.random(n) < 0.5
                ch = np.where(flip[:, None], sel[:, ::-1], sel)
                rows_idx = rng.integers(0, per.shape[0] - A, size=n)
                Pm = np.array([per[r:r + A].mean(0) for r in rows_idx])
                y = (Pm[np.arange(n), ch[:, 0]] > Pm[np.arange(n), ch[:, 1]]).astype(int)
                if len(set(y)) < 2:
                    continue
                Ftr = _feats(ch, N)
                for name, (fk, mk) in models.items():
                    mdl = mk()
                    t0 = time.perf_counter()
                    mdl.fit(Ftr[fk], y)
                    t_fit = time.perf_counter() - t0
                    t0 = time.perf_counter()
                    pr = mdl.predict_proba(Fte[fk])[:, 1]
                    t_pred = time.perf_counter() - t0
                    yh = (pr > 0.5).astype(int)
                    rows.append(dict(device=dv, A=A, n=n, model=name, acc=float(np.mean(yh == y_true)),
                                     bal_acc=float(balanced_accuracy_score(y_true, yh)),
                                     auc=float(roc_auc_score(y_true, pr)), acc_env=float(np.mean(yh == y_env)),
                                     fit_s=t_fit, predict_s=t_pred))
        # adaptive comparison attack (chooses its own challenges)
        for reps in (1, 3):
            count = [0]

            def less(a, b):
                v = 0
                for _ in range(reps):
                    count[0] += 1
                    row = per[rng.integers(per.shape[0])]
                    v += row[a] < row[b]
                return v * 2 > reps

            def ms(a):
                if len(a) <= 1:
                    return a
                mid = len(a) // 2
                x, y_ = ms(a[:mid]), ms(a[mid:])
                o = []
                while x and y_:
                    o.append(x.pop(0) if less(x[0], y_[0]) else y_.pop(0))
                return o + x + y_
            order = ms(list(range(N)))
            rank = np.empty(N); rank[order] = np.arange(N)
            yh = (rank[te[:, 0]] > rank[te[:, 1]]).astype(int)
            adaptive.append(dict(device=dv, reps=reps, queries=count[0], acc=float(np.mean(yh == y_true)),
                                 acc_env=float(np.mean(yh == y_env))))
    # aggregate
    agg = {}
    for name in models:
        for A in noise_A:
            for n in sizes:
                r = [x for x in rows if x["model"] == name and x["A"] == A and x["n"] == n]
                if not r:
                    continue
                agg.setdefault(name, {}).setdefault(str(A), {})[str(n)] = {
                    k: dict(mean=float(np.mean([x[k] for x in r])), ci95=bootstrap_mean_ci([x[k] for x in r]))
                    for k in ("acc", "bal_acc", "auc", "acc_env", "fit_s", "predict_s")}
    need = {}
    for name in models:
        for A in noise_A:
            for target in (0.90, 0.95):
                curve = agg.get(name, {}).get(str(A), {})
                hit = [int(n) for n in curve if curve[n]["acc"]["mean"] >= target]
                need.setdefault(name, {}).setdefault(str(A), {})[str(target)] = min(hit) if hit else None
    ad = {str(r): dict(queries=float(np.mean([x["queries"] for x in adaptive if x["reps"] == r])),
                       acc=float(np.mean([x["acc"] for x in adaptive if x["reps"] == r])),
                       acc_env=float(np.mean([x["acc_env"] for x in adaptive if x["reps"] == r])))
          for r in (1, 3)}
    return dict(devices=n_dev, sizes=list(sizes), noise_A=list(noise_A), test_pairs_fraction=test_frac,
                aggregate=agg, crps_needed=need, adaptive=ad, rows=rows)


# ================================================================== CM
def _xor_fit(pairs, y, N, k, restarts=6, epochs=500, seed=0):
    """Structure-aware model of a k-XOR of comparisons (generalises the 3-XOR
    product model): s = -(-1)^k prod tanh(w_i - w_j)."""
    rng = np.random.default_rng(seed)
    t = 1.0 - 2.0 * y
    I, J = pairs[:, :, 0], pairs[:, :, 1]
    sign = -1.0 if k % 2 else 1.0
    best, best_acc = None, -1
    for _ in range(restarts):
        w = rng.standard_normal(N)
        mw, vw = np.zeros(N), np.zeros(N)
        for ep in range(1, epochs + 1):
            th = np.tanh(w[I] - w[J])
            prod = np.prod(th, 1)
            mval = sign * prod
            g_m = -8.0 * t / (1 + np.exp(np.clip(8.0 * t * mval, -50, 50)))
            g = np.zeros(N)
            for q in range(k):
                others = np.prod(np.delete(th, q, 1), 1)
                dz = g_m * sign * (1 - th[:, q] ** 2) * others
                np.add.at(g, I[:, q], dz)
                np.add.at(g, J[:, q], -dz)
            g /= len(y)
            mw = 0.9 * mw + 0.1 * g
            vw = 0.999 * vw + 0.001 * g * g
            w -= 0.05 * (mw / (1 - 0.9 ** ep)) / (np.sqrt(vw / (1 - 0.999 ** ep)) + 1e-8)
        acc = np.mean(((sign * np.prod(np.tanh(w[I] - w[J]), 1)) < 0) == (y > 0.5))
        if acc > best_acc:
            best, best_acc = w.copy(), acc
    return best


def _xor_resp(P, pairs):
    return (np.sum(P[pairs[..., 0]] > P[pairs[..., 1]], -1) % 2).astype(int)


def cm_evaluate(p, n_dev=6, q_bits=(500, 2000), k_bits=128, frr=0.01, seed=0, quick=False):
    """Security (best attack) and reliability for each countermeasure."""
    rng = np.random.default_rng(seed)
    N = p.n_pins
    pairs_all = _pairs(N)
    out = {}
    devs = [TwinDevice(p, 140000 + k) for k in range(n_dev)]
    ref = [np.mean(d.measure(256)[1], 0) for d in devs]
    env = [np.mean(d.measure(64, temp_c=65.0, vdd=3.0)[1], 0) for d in devs]
    noisy = [d.measure(2000)[1] for d in devs]

    def ber(resp_fn):
        b_n, b_e = [], []
        for dv in range(n_dev):
            ch = resp_fn("gen", 2000)
            r0 = resp_fn("eval", ref[dv], ch)
            rn = resp_fn("eval", noisy[dv][rng.integers(2000, size=1)].mean(0), ch)   # single measurement
            r16 = resp_fn("eval", noisy[dv][rng.integers(2000, size=16)].mean(0), ch)
            re = resp_fn("eval", env[dv], ch)
            b_n.append(np.mean(r0 != r16))
            b_e.append(np.mean(r0 != re))
        return float(np.mean(b_n)), float(np.mean(b_e))

    def auth(ber_env, acc):
        """tau for FRR 1 % with binomial errors at the environmental BER; forgery
        if the model's 128 predictions are within tau."""
        from scipy.stats import binom
        tau = int(binom.ppf(1 - frr, k_bits, ber_env))
        p_forge = float(binom.cdf(tau, k_bits, 1 - acc))
        return tau, p_forge

    # ---- 1. original raw comparison bits; 3b. secret pin relabelling
    for label, relabel in (("original raw CRPs", False), ("secret pin relabelling", True)):
        perms = [rng.permutation(N) for _ in range(n_dev)]

        def fn(kind, a=None, b=None, dv=0, perms=perms, relabel=relabel):
            if kind == "gen":
                return pairs_all[rng.integers(len(pairs_all), size=a)]
            P = a[perms[dv]] if relabel else a
            return (P[b[:, 0]] > P[b[:, 1]]).astype(int)
        accs = {q: [] for q in q_bits}
        for dv in range(n_dev):
            for q in q_bits:
                ch = fn("gen", q)
                R = noisy[dv][rng.integers(2000, size=q)]               # one single measurement per CRP
                P = R[:, perms[dv]] if relabel else R
                y = (P[np.arange(q), ch[:, 0]] > P[np.arange(q), ch[:, 1]]).astype(int)
                X = _feats(ch, N)["diff"]
                w = M._logreg_fit(X, y.astype(float), l2=1e-3)
                tch = fn("gen", 2000)
                yt = fn("eval", ref[dv], tch, dv)
                accs[q].append(float(np.mean(((_feats(tch, N)["diff"] @ w) > 0) == yt)))
        bn, be = ber(lambda kind, a=None, b=None, fn=fn: fn(kind, a, b))
        out[label] = dict(attack="Bradley-Terry", attack_acc={str(q): float(np.mean(v)) for q, v in accs.items()},
                          ber_noise=bn, ber_env=be)
    # ---- 3a. XOR-k transformations
    for k in (2, 4):
        def gen(n, k=k):
            return np.stack([pairs_all[rng.integers(len(pairs_all), size=n)] for _ in range(k)], 1)
        accs = {q: [] for q in q_bits}
        for dv in range(n_dev):
            for q in q_bits:
                ch = gen(q)
                y = np.array([_xor_resp(noisy[dv][rng.integers(2000)], c[None])[0] for c in ch])
                w = _xor_fit(ch, y.astype(float), N, k, restarts=3 if quick else 6, epochs=300 if quick else 500)
                tch = gen(2000)
                yt = _xor_resp(ref[dv], tch)
                pred = ((-1.0 if k % 2 else 1.0) * np.prod(np.tanh(w[tch[..., 0]] - w[tch[..., 1]]), 1) < 0).astype(int)
                accs[q].append(float(np.mean(pred == yt)))
        bn, be = [], []
        for dv in range(n_dev):
            ch = gen(2000)
            r0 = _xor_resp(ref[dv], ch)
            bn.append(np.mean(r0 != _xor_resp(noisy[dv][rng.integers(2000, size=16)].mean(0), ch)))
            be.append(np.mean(r0 != _xor_resp(env[dv], ch)))
        out[f"XOR of {k} comparisons"] = dict(attack=f"structure-aware {k}-XOR model",
                                               attack_acc={str(q): float(np.mean(v)) for q, v in accs.items()},
                                               ber_noise=float(np.mean(bn)), ber_env=float(np.mean(be)))
    # ---- 2. DNL-COM (existing implementation and attack)
    acc_d, bn_d = [], []
    for dv in range(min(n_dev, 3)):
        rel = AU.dnl_reliability(noisy[dv][:600], n_chal=10 if quick else 30, reps=20 if quick else 40, seed=dv)
        att = AU.dnl_attack(noisy[dv][:600], n_train_bits=tuple(q_bits), n_test_bits=2000, seed=dv)
        acc_d.append({str(r["train_bits"]): r["acc_structure_aware"] for r in att})
        bn_d.append(rel["dnlcom"])
    out["DNL-COM (feedback + 3-XOR)"] = dict(attack="structure-aware 3-XOR model",
                                            attack_acc={str(q): float(np.mean([a[str(q)] for a in acc_d])) for q in q_bits},
                                            ber_noise=float(np.mean(bn_d)), ber_env=None,
                                            note="BER from single measurements (as in N3); environment not evaluated")
    for v in out.values():
        be = v["ber_env"] if v["ber_env"] is not None else v["ber_noise"]
        tau, pf = auth(max(be, 1e-4), v["attack_acc"][str(q_bits[-1])])
        v["tau"], v["forgery_after_q_bits"] = tau, pf
        v["usable"] = bool(pf < 1e-3 and be < 0.25)
    # ---- 4. stateful authentication: every pair used once (lockdown-style)
    lifetime = len(pairs_all) // k_bits
    forg = []
    for dv in range(n_dev):
        perm = rng.permutation(len(pairs_all))
        X, y = [], []
        for s in range(lifetime):
            idx = perm[s * k_bits:(s + 1) * k_bits]
            ch = pairs_all[idx]
            X.append(_feats(ch, N)["diff"])
            R = noisy[dv][rng.integers(2000, size=len(ch))]
            y.append((R[np.arange(len(ch)), ch[:, 0]] > R[np.arange(len(ch)), ch[:, 1]]).astype(float))
        rest = perm[lifetime * k_bits:]
        w = M._logreg_fit(np.concatenate(X[:-1]), np.concatenate(y[:-1]), l2=1e-3)
        ch = pairs_all[perm[(lifetime - 1) * k_bits: lifetime * k_bits]]
        forg.append(float(np.mean(((_feats(ch, N)["diff"] @ w) > 0) == (ref[dv][ch[:, 0]] > ref[dv][ch[:, 1]]))))
    out["stateful (each pair used once)"] = dict(attack="Bradley-Terry on earlier sessions",
                                                 lifetime_sessions=lifetime, attack_acc_last_session=float(np.mean(forg)),
                                                 ber_noise=out["original raw CRPs"]["ber_noise"],
                                                 ber_env=out["original raw CRPs"]["ber_env"])
    tau, pf = auth(out["original raw CRPs"]["ber_env"], float(np.mean(forg)))
    out["stateful (each pair used once)"].update(tau=tau, forgery_after_q_bits=pf, usable=bool(pf < 1e-3))
    # ---- 5. key-based authentication (no CRP exposure); reliability from N4/keyfinal
    out["key-based (HKDF/HMAC, anchored helper)"] = dict(
        attack="no CRPs exposed; HMAC forgery", attack_acc=None, forgery_after_q_bits=0.0,
        ber_noise=None, ber_env=None, usable=True,
        note="reliability = key failure from the keyfinal stage; security = N5 with helper anchor + N6")
    return out
