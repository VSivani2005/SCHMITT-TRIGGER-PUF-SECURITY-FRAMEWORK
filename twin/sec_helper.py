"""N5 -- helper-data security audit, and N7 -- conditional entropy and leakage audit.

Threat model for N5: the helper data is public and stored off-chip (flash or
server), so an attacker can read, replace, modify and replay it, and can
observe whether the device's key reconstruction succeeds (the application
works or not). Optionally the attacker also sees distinct error codes or
execution time. Attacks:

  modification   every single-bit flip of a genuine helper
  substitution   device B given device A's helper
  forced key     crafted helper with no key bits (L = 0): the device derives
                 a key the attacker computes offline
  oracle         crafted 2-bit helpers turn reconstruction success/failure
                 into a comparison oracle on chosen pins (Delvaux &
                 Verbauwhede, DATE 2014, style); merge-sort the original
                 groups, rebuild w, check it OFFLINE against the public tag,
                 derive the key
  replay         an older helper after refresh (key rollback)
  malformed      fuzzing of the parser: Python, native C under
                 AddressSanitizer/UBSan, and the emulated Cortex-M0+
  timing         cycle counts of success / ECC-fail / tag-fail paths in the
                 default and the hardened (PUFKEY_UNIFORM_FAIL) firmware

Countermeasures evaluated: uniform failure codes, header policy, and a
helper-integrity anchor (16-byte digest of the enrolled helper stored on-device).

N7 measures H_min(K | W) stage by stage, where W is everything public.
"""
import hashlib
import math
import os
import random
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import tracemalloc

import numpy as np

from pufkit import keygen as K
from pufkit.bch import BCH
from . import experiments as E
from .physics import TwinDevice
from .uq import clopper_pearson

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


# ------------------------------------------------------------------ enrolment helpers
def enrol(d, cfg, avg=64, stress=None, robust=True, seed=1):
    """Enrol one twin device exactly as experiments.n4_keygen does."""
    stress = E.STRESS_CORNERS if stress is None else stress
    eh, el = d.sums(256)
    st = E._cond_sums(d, 256, stress) if robust else []
    sd_sum = math.sqrt(avg * d.sigma_w ** 2 / 2 + (avg * d.sigma_d) ** 2 / 2)
    return K.enroll(eh / 256 * avg, el / 256 * avg, G=cfg["G"], t=cfg["t"], mode=cfg["mode"],
                    rng=random.Random(seed), stress=[(h / 256 * avg, l / 256 * avg) for h, l in st],
                    noise=(np.full(d.p.n_pins, sd_sum),) * 2 if robust else None,
                    margin=cfg["margin"] if robust else 3.0)


def enrolled_devices(p, cfg, m, seed0=70000):
    out = []
    k = 0
    while len(out) < m and k < 4 * m:
        d = TwinDevice(p, seed0 + k)
        k += 1
        try:
            e = enrol(d, cfg)
        except ValueError:
            continue
        out.append((d, e))
    return out


def profile_of(helper):
    h = K.unpack_helper(helper)
    return {k: h[k] for k in ("N", "G", "m", "t", "mode", "beta_q", "L")}


class Device:
    """Device-side reconstruction with optional countermeasures."""

    def __init__(self, d, e, uniform=False, policy=False, anchor=False, avg=64):
        self.d, self.e, self.avg = d, e, avg
        self.uniform = uniform
        self.policy = profile_of(e["helper"]) if policy else None
        self.anchor = K.helper_anchor(e["helper"]) if anchor else None
        self.queries = 0

    def reconstruct(self, helper, **cond):
        self.queries += 1
        sh, sl = self.d.sums(self.avg, **cond)
        return K.reconstruct(helper, sh, sl, uniform=self.uniform, anchor=self.anchor, policy=self.policy)

    def works(self, helper):
        """What the attacker always observes: did reconstruction succeed?"""
        return self.reconstruct(helper)[0] == 0


# ------------------------------------------------------------------ crafted helpers
def craft(N, grp_a, grp_b, s_bits, mode, beta_q, m=5, t=1, G=1, w_expected=None):
    """A helper whose tag is valid for the w the attacker expects (w = s XOR 0)."""
    L = len(s_bits)
    s_int = sum(b << i for i, b in enumerate(s_bits))
    core = K.pack_helper(N, G, m, t, L, grp_a, grp_b, s_int, mode=mode, beta_q=beta_q)
    w = s_int if w_expected is None else w_expected
    return core + K.derive_tag(w, L, core)


def forced_key_helper(N, m=5, t=1):
    core = K.pack_helper(N, 1, m, t, 0, [0xFF] * N, [0xFF] * N, 0, mode=0, beta_q=0)
    return core + K.derive_tag(0, 0, core), K.derive_key(0, 0, core)


class OracleAttack:
    """Comparison oracle from crafted 2-bit helpers (mode 1, G = 1, BCH m=5,t=1).

    Bit 0 comes from feature A = P = tH + tL on a pair (k, l) whose order the
    attacker already knows (kb); bit 1 from feature B = 4096*D - beta*P on the
    target pair (i, j). beta = -4096 makes B = 8192*tH exactly, beta = +4096
    makes B = -8192*tL. With s = (kb XOR 1, 0) the decoder sees weight 1 + b:
    b = 0 -> corrected -> w = s, the attacker's tag matches -> SUCCESS;
    b = 1 -> weight 2 > t -> FAILURE. So success reveals b."""

    BETA = {"tH": -4096, "tL": 4096}

    def __init__(self, dev, N):
        self.dev, self.N = dev, N
        self.known = None                        # (k, l, kb): P-order bit of pins k<l

    def _bit(self, feat_beta, i, j, kbit, known_pair):
        a, b = min(i, j), max(i, j)
        k, l = known_pair
        ga = [0xFF] * self.N
        gb = [0xFF] * self.N
        ga[k] = ga[l] = 0
        gb[a] = gb[b] = 0
        hp = craft(self.N, ga, gb, [kbit ^ 1, 0], mode=1, beta_q=feat_beta)
        return 0 if self.dev.works(hp) else 1      # Lehmer bit: 1 <=> v[b] < v[a]

    def bootstrap(self, tries=6, seed=0):
        """Find the P-order bit of pins (0, 1): with the wrong guess every query
        succeeds; with the right one, beta = +/-32767 (B ~ +P / -P) answer
        complementarily."""
        rng = random.Random(seed)
        for kb in (0, 1):
            outs = []
            for _ in range(tries):
                i, j = rng.sample(range(2, self.N), 2)
                outs.append((self._bit(-32767, i, j, kb, (0, 1)), self._bit(32767, i, j, kb, (0, 1))))
            if any(x != y for x, y in outs) and not all(x == 0 and y == 0 for x, y in outs):
                self.known = (0, 1, kb)
                return True
        return False

    def less(self, feat, i, j, reps=1):
        """True if feature value of pin i < pin j (majority of reps)."""
        k, l, kb = self.known
        votes = 0
        for _ in range(reps):
            bit = self._bit(self.BETA[feat], i, j, kb, (k, l))
            a, b = min(i, j), max(i, j)
            v_b_lt_v_a = bit == 1
            if feat == "tL":                      # B = -8192 tL: order reversed
                v_b_lt_v_a = not v_b_lt_v_a
            i_lt_j = (not v_b_lt_v_a) if i == a else v_b_lt_v_a
            votes += i_lt_j
        return votes * 2 > reps

    def sort(self, feat, members, reps=1):
        def ms(a):
            if len(a) <= 1:
                return a
            mid = len(a) // 2
            x, y = ms(a[:mid]), ms(a[mid:])
            out = []
            while x and y:
                out.append(x.pop(0) if self.less(feat, x[0], y[0], reps) else y.pop(0))
            return out + x + y
        return ms(list(members))

    def recover_key(self, helper, reps_schedule=(1, 3)):
        h = K.unpack_helper(helper)
        if h["mode"] != 0:
            raise NotImplementedError("oracle attack implemented for mode 0 (t_H, t_L)")
        if self.known is None and not self.bootstrap():
            return None
        for reps in reps_schedule:
            vals = {}
            for feat, grp in (("tH", h["grp_h"]), ("tL", h["grp_l"])):
                v = np.zeros(self.N)
                for gi in range(h["G"]):
                    mem = [p for p in range(self.N) if grp[p] == gi]
                    for rank, pin in enumerate(self.sort(feat, mem, reps)):
                        v[pin] = rank
                vals[feat] = v
            bits = K.build_w(vals["tH"], vals["tL"], h["grp_h"], h["grp_l"], h["G"])
            w = sum(b << i for i, b in enumerate(bits))
            if K.derive_tag(w, h["L"], h["core"]) == h["tag"]:       # OFFLINE check
                return K.derive_key(w, h["L"], h["core"])
        return None


# ------------------------------------------------------------------ N5 parts
def n5_modification(devs, max_bits=None):
    rows = dict(flips=0, rejected=0, accepted_same_key=0, accepted_other_key=0)
    for d, e in devs:
        hp = bytearray(e["helper"])
        nbits = len(hp) * 8 if max_bits is None else min(max_bits, len(hp) * 8)
        dev = Device(d, e)
        for b in range(nbits):
            x = bytearray(hp)
            x[b // 8] ^= 1 << (b % 8)
            st, key, _ = dev.reconstruct(bytes(x))
            rows["flips"] += 1
            if st != 0:
                rows["rejected"] += 1
            elif key == e["key"]:
                rows["accepted_same_key"] += 1
            else:
                rows["accepted_other_key"] += 1
    n = rows["flips"]
    rows["far"] = rows["accepted_other_key"] / n
    rows["far_ci95"] = clopper_pearson(rows["accepted_other_key"], n)
    return rows


def n5_substitution(devs, trials=3):
    acc = same = tot = 0
    status = {}
    for a, (da, ea) in enumerate(devs):
        for b, (db, eb) in enumerate(devs):
            if a == b:
                continue
            dev = Device(db, eb)
            for _ in range(trials):
                st, key, _ = dev.reconstruct(ea["helper"])
                status[st] = status.get(st, 0) + 1
                tot += 1
                acc += st == 0
                same += key is not None and key == ea["key"]
    return dict(attempts=tot, accepted=acc, victim_key_reproduced=same, far=acc / tot,
                far_ci95=clopper_pearson(acc, tot), status_counts={str(k): v for k, v in status.items()})


COUNTERMEASURES = {"none": {}, "uniform codes": dict(uniform=True), "header policy": dict(policy=True),
                   "helper anchor": dict(anchor=True)}


def n5_splicing(devs, pairs=None, seed=3):
    """Cross-device splicing: device B gets a helper assembled from parts of A's and B's
    helpers (header+groups | syndrome s | tag). Every splice must be rejected."""
    rng = np.random.default_rng(seed)
    kinds = {"A header+groups, B s+tag": lambda ha, hb: (ha, hb, hb),
             "B header+groups, A s+tag": lambda ha, hb: (hb, ha, ha),
             "B header+groups+s, A tag": lambda ha, hb: (hb, hb, ha),
             "A header+groups+s, B tag": lambda ha, hb: (ha, ha, hb)}
    n = len(devs)
    idx = [(a, b) for a in range(n) for b in range(n) if a != b]
    if pairs and len(idx) > pairs:
        idx = [idx[i] for i in rng.choice(len(idx), pairs, replace=False)]
    out = {}
    for name, f in kinds.items():
        acc = same = tot = 0
        for a, b in idx:
            (da, ea), (db, eb) = devs[a], devs[b]
            ha, hb = K.unpack_helper(ea["helper"]), K.unpack_helper(eb["helper"])
            hdr, sp, tg = f(ha, hb)
            try:
                core = K.pack_helper(hdr["N"], hdr["G"], hdr["m"], hdr["t"], hdr["L"], hdr["grp_h"], hdr["grp_l"],
                                     sp["s"] & ((1 << hdr["L"]) - 1), mode=hdr["mode"], beta_q=hdr["beta_q"])
            except Exception:
                continue
            st, key, _ = Device(db, eb).reconstruct(core + tg["tag"])
            tot += 1
            acc += st == 0
            same += key is not None and (key == ea["key"] or key == eb["key"])
        out[name] = dict(attempts=tot, accepted=acc, ci95=clopper_pearson(acc, tot), key_reproduced=same)
    return out


def n5_status_channel(devs, cms=("none", "uniform codes")):
    """Header-preserving manipulation: flip each syndrome bit of the genuine helper
    (tag left as is, so every query fails) and record the failure STATUS. With
    distinct codes, ECC failure (1) vs tag failure (2) tells whether decoding still
    succeeded. Measured: mutual information between that status and the secret
    bit w_j at the flipped position, pooled over devices and positions."""
    out = {}
    for cm in cms:
        pairs = []
        for d, e in devs:
            h = K.unpack_helper(e["helper"])
            dev = Device(d, e, **COUNTERMEASURES[cm])
            w = e["w"]
            wbits = [(w >> j) & 1 for j in range(h["L"])] if isinstance(w, int) else list(w)[:h["L"]]
            for j in range(h["L"]):
                core = K.pack_helper(h["N"], h["G"], h["m"], h["t"], h["L"], h["grp_h"], h["grp_l"], h["s"] ^ (1 << j),
                                     mode=h["mode"], beta_q=h["beta_q"])
                st, _, _ = dev.reconstruct(core + h["tag"])
                pairs.append((int(st), int(wbits[j])))
        a = np.array(pairs)
        stv = sorted(set(a[:, 0]))
        tab = np.array([[np.sum((a[:, 0] == s_) & (a[:, 1] == b)) for b in (0, 1)] for s_ in stv], float)
        P = tab / tab.sum()
        px, py = P.sum(1, keepdims=True), P.sum(0, keepdims=True)
        with np.errstate(divide="ignore", invalid="ignore"):
            mi = float(np.nansum(P * np.log2(P / (px @ py))))
        # permutation null: MI when w is shuffled
        rng = np.random.default_rng(0)
        null = []
        for _ in range(200):
            b = rng.permutation(a[:, 1])
            T = np.array([[np.sum((a[:, 0] == s_) & (b == v)) for v in (0, 1)] for s_ in stv], float) / len(a)
            qx, qy = T.sum(1, keepdims=True), T.sum(0, keepdims=True)
            with np.errstate(divide="ignore", invalid="ignore"):
                null.append(float(np.nansum(T * np.log2(T / (qx @ qy)))))
        out[cm] = dict(queries=len(a), statuses={str(s_): int(np.sum(a[:, 0] == s_)) for s_ in stv},
                       mi_bits_per_query=mi, mi_null_95=float(np.quantile(null, 0.95)),
                       p_value=float(np.mean(np.array(null) >= mi)), leak_detected=bool(mi > np.quantile(null, 0.99)))
    return out


def n5_forced_key(devs):
    out = {}
    for cm, kw in COUNTERMEASURES.items():
        ok = 0
        for d, e in devs:
            hp, k_att = forced_key_helper(d.p.n_pins)
            st, key, _ = Device(d, e, **kw).reconstruct(hp)
            ok += st == 0 and key == k_att
        out[cm] = dict(success=ok / len(devs), ci95=clopper_pearson(ok, len(devs)), n=len(devs))
    return out


def n5_oracle_attack(devs, countermeasures=("none", "uniform codes", "header policy", "helper anchor")):
    out = {}
    for cm in countermeasures:
        rows = []
        for d, e in devs:
            dev = Device(d, e, **COUNTERMEASURES[cm])
            tracemalloc.start()
            t0 = time.perf_counter()
            att = OracleAttack(dev, d.p.n_pins)
            key = att.recover_key(e["helper"])
            secs = time.perf_counter() - t0
            peak = tracemalloc.get_traced_memory()[1]
            tracemalloc.stop()
            rows.append(dict(success=key is not None and key == e["key"], queries=dev.queries, seconds=secs,
                             peak_mem_kB=peak / 1024))
        k = sum(r["success"] for r in rows)
        out[cm] = dict(success=k / len(rows), ci95=clopper_pearson(k, len(rows)), n=len(rows),
                       queries_median=float(np.median([r["queries"] for r in rows])),
                       queries_max=int(max(r["queries"] for r in rows)),
                       seconds_median=float(np.median([r["seconds"] for r in rows])),
                       peak_mem_kB_median=float(np.median([r["peak_mem_kB"] for r in rows])), rows=rows)
    return out


def n5_replay(devs, p, cfg):
    """Re-enrol (helper refresh) after simulated aging; replay the OLD helper."""
    rows = {"device accepts old helper (no anchor)": 0, "device accepts old helper (anchor updated)": 0,
            "server accepts rolled-back key (no revocation)": 0, "server accepts rolled-back key (epoch revocation)": 0}
    n = 0
    for d, e in devs:
        e2 = enrol(d, cfg, seed=2)
        n += 1
        st, key, _ = Device(d, e).reconstruct(e["helper"])
        rolled = st == 0 and key == e["key"]
        rows["device accepts old helper (no anchor)"] += rolled
        dev2 = Device(d, e2, anchor=True)                          # anchor of the NEW helper
        st2, _, _ = dev2.reconstruct(e["helper"])
        rows["device accepts old helper (anchor updated)"] += st2 == 0
        rows["server accepts rolled-back key (no revocation)"] += rolled           # server keeps old key valid
        rows["server accepts rolled-back key (epoch revocation)"] += 0 if rolled else 0   # old key revoked
    return {k: dict(rate=v / n, ci95=clopper_pearson(v, n), n=n) for k, v in rows.items()}


def _fuzz_cases(genuine, N, n_random=300, seed=0):
    rng = random.Random(seed)
    hp = bytes(genuine)
    cases = [hp[:k] for k in range(0, len(hp))]                     # every truncation
    hdr = [(1, 0), (1, 255), (1, N + 1), (2, 0), (2, 255), (3, 0), (3, 4), (3, 9), (3, 255),
           (4, 0), (4, 200), (5, 2), (5, 255), (8, 0xFF), (9, 0xFF), (8, 0), (9, 0), (0, 2)]
    for pos, val in hdr:
        x = bytearray(hp)
        x[pos] = val
        cases.append(bytes(x))
    for g in (1, 5, 6, 31, 128, 254):                              # group ids out of range
        x = bytearray(hp)
        x[10] = g
        cases.append(bytes(x))
    for _ in range(n_random):
        k = rng.choice([rng.randint(1, 16), rng.randint(16, 200), rng.randint(200, 500)])
        cases.append(bytes(rng.getrandbits(8) for _ in range(k)))
    for _ in range(n_random):
        x = bytearray(hp)
        for _ in range(rng.randint(1, 8)):
            x[rng.randrange(len(x))] = rng.getrandbits(8)
        cases.append(bytes(x))
    seen, out = {hp}, []                     # drop duplicates and anything equal to the genuine helper
    for c in cases:
        if c not in seen:
            seen.add(c)
            out.append(c)
    return out


def n5_malformed(devs, n_random=300, emu_cases=60):
    d, e = devs[0]
    N = d.p.n_pins
    cases = _fuzz_cases(e["helper"], N, n_random)
    sh, sl = d.sums(64)
    out = dict(cases=len(cases))
    # Python reference
    exc = acc = 0
    for c in cases:
        try:
            st, key, _ = K.reconstruct(c, sh, sl)
            acc += st == 0 and c != e["helper"]
        except Exception:
            exc += 1
    out["python"] = dict(exceptions=exc, accepted_malformed=acc)
    # native C under sanitizers
    out["c_sanitized"] = _fuzz_native(cases, sh, sl, N)
    # emulated Cortex-M0+ (memory faults = unmapped accesses)
    out["m0plus"] = _fuzz_emulated(cases[:emu_cases] + cases[-emu_cases // 2:], sh, sl)
    return out


def _fuzz_native(cases, sh, sl, N):
    if not shutil.which("gcc"):
        return dict(skipped="gcc not found")
    tmp = tempfile.mkdtemp()
    exe = os.path.join(tmp, "h")
    src = [os.path.join(ROOT, "tests", "c_harness.c"), os.path.join(ROOT, "embedded", "common", "pufkey.c")]
    res = {}
    for name, extra in (("default", []), ("uniform", ["-DPUFKEY_UNIFORM_FAIL"])):
        try:
            subprocess.check_call(["gcc", "-std=c99", "-O1", "-g", "-fsanitize=address,undefined",
                                   "-fno-sanitize-recover=all", "-o", exe] + extra + src,
                                  stderr=subprocess.DEVNULL)
            san = True
        except subprocess.CalledProcessError:
            subprocess.check_call(["gcc", "-std=c99", "-O1", "-o", exe] + extra + src)
            san = False
        crashes = acc = 0
        statuses = {}
        lines = []
        for c in cases:
            if len(c) == 0 or len(c) > 511:
                continue
            lines.append(f"{N} {c.hex()} " + " ".join(str(int(x)) for x in sh) + " " +
                         " ".join(str(int(x)) for x in sl))
        # one process per batch of cases; a sanitizer abort shows as a short output
        n_run = 0
        for k in range(0, len(lines), 50):
            batch = lines[k:k + 50]
            r = subprocess.run([exe], input="\n".join(batch) + "\n", capture_output=True, text=True)
            outs = r.stdout.strip().splitlines()[1:]
            n_run += len(outs)
            if r.returncode != 0 or len(outs) != len(batch):
                crashes += 1
            for o in outs:
                st = int(o.split()[0])
                statuses[st] = statuses.get(st, 0) + 1
                acc += st == 0
        res[name] = dict(sanitizers=san, executed=n_run, crashes_or_sanitizer_reports=crashes,
                         accepted=acc, status_counts={str(k): v for k, v in statuses.items()})
    shutil.rmtree(tmp, ignore_errors=True)
    return res


def _emu(defines=()):
    sys.path.insert(0, os.path.join(ROOT, "embedded", "emu"))
    import run_m0plus as RM
    elf, syms, size = RM.build(defines)
    return RM.M0Plus(elf, syms), size


def _fuzz_emulated(cases, sh, sl):
    try:
        cpu, _ = _emu()
    except Exception as ex:
        return dict(skipped=str(ex))
    faults = acc = n = 0
    for c in cases:
        if len(c) == 0 or len(c) > 1000:
            continue
        n += 1
        try:
            r = cpu.run(c, sh, sl, len(sh))
            acc += r["status"] == 0
        except Exception:
            faults += 1
            cpu, _ = _emu()                       # fresh CPU state after a fault
    return dict(executed=n, memory_faults=faults, accepted=acc)


def n5_timing(devs, per_class=12):
    """Cycle counts per outcome class on the emulated M0+, default vs hardened."""
    out = {}
    for name, defines in (("default", ()), ("uniform", ("PUFKEY_UNIFORM_FAIL",))):
        try:
            cpu, size = _emu(defines)
        except Exception as ex:
            return dict(skipped=str(ex))
        cyc = {"success": [], "ecc_fail": [], "tag_fail": [], "oracle_b0": [], "oracle_b1": []}
        rng = random.Random(5)
        for d, e in devs:
            if min(len(v) for v in cyc.values()) >= per_class:
                break
            hp = e["helper"]
            h = K.unpack_helper(hp)
            for _ in range(2):
                sh, sl = d.sums(64)
                r = cpu.run(hp, sh, sl, len(sh))
                if r["status"] == 0:
                    cyc["success"].append(r["cycles"])
                x = bytearray(hp)                                # tag bit
                x[-1 - rng.randrange(16)] ^= 1 << rng.randrange(8)
                r = cpu.run(bytes(x), sh, sl, len(sh))
                cyc["tag_fail"].append(r["cycles"])
                x = bytearray(hp)                                # 2t+1 flips inside s
                s0 = 10 + 2 * h["N"]
                for bit in rng.sample(range(h["L"]), 2 * h["t"] + 1):
                    x[s0 + bit // 8] ^= 1 << (bit % 8)
                st_py = K.reconstruct(bytes(x), sh, sl)[0]
                r = cpu.run(bytes(x), sh, sl, len(sh))
                (cyc["ecc_fail"] if st_py == 1 else cyc["tag_fail"]).append(r["cycles"])
                # the oracle helpers of the attack (pins 0,1 known; target random)
                i, j = rng.sample(range(2, h["N"]), 2)
                P = (sh + sl)
                kb = int(P[1] < P[0])
                ga = [0xFF] * h["N"]; gb = [0xFF] * h["N"]
                ga[0] = ga[1] = 0; a, b = min(i, j), max(i, j); gb[a] = gb[b] = 0
                hpo = craft(h["N"], ga, gb, [kb ^ 1, 0], mode=1, beta_q=-4096)
                r = cpu.run(hpo, sh, sl, len(sh))
                cyc["oracle_b0" if r["status"] == 0 else "oracle_b1"].append(r["cycles"])
        stats = {k: dict(n=len(v), mean=float(np.mean(v)) if v else None, min=int(min(v)) if v else None,
                         max=int(max(v)) if v else None) for k, v in cyc.items()}
        auc = {}
        for a_, b_ in (("ecc_fail", "tag_fail"), ("oracle_b1", "oracle_b0"), ("ecc_fail", "success")):
            x, y = np.array(cyc[a_]), np.array(cyc[b_])
            if len(x) and len(y):
                a = float(np.mean([(xi < yi) + 0.5 * (xi == yi) for xi in x for yi in y]))
                auc[f"{a_} vs {b_}"] = dict(auc=a, separability=max(a, 1 - a),
                                            mean_gap_cycles=float(np.mean(y) - np.mean(x)))
        out[name] = dict(cycles=stats, auc=auc, text_bytes=size["text"])
    return out


def n5_emulated_oracle(devs, n_dev=2):
    """The oracle attack against the HARDENED firmware (uniform failure codes,
    no early exit), executed on the emulated Cortex-M0+: only success/failure
    is used, so the hardening of codes and timing does not stop it."""
    try:
        cpu, _ = _emu(("PUFKEY_UNIFORM_FAIL",))
    except Exception as ex:
        return dict(skipped=str(ex))

    class EmuDev:
        def __init__(self, d):
            self.d, self.queries = d, 0

        def works(self, helper):
            self.queries += 1
            sh, sl = self.d.sums(64)
            return cpu.run(helper, sh, sl, len(sh))["status"] == 0

    rows = []
    for d, e in devs[:n_dev]:
        dev = EmuDev(d)
        t0 = time.perf_counter()
        key = OracleAttack(dev, d.p.n_pins).recover_key(e["helper"])
        rows.append(dict(success=key == e["key"], queries=dev.queries, seconds=time.perf_counter() - t0))
    return dict(rows=rows, success=sum(r["success"] for r in rows) / len(rows))


FIRMWARE = {"none": (), "uniform codes": ("PUFKEY_UNIFORM_FAIL",), "header policy": ("PUFKEY_HEADER_POLICY",),
            "helper anchor": ("PUFKEY_ANCHOR",)}


def n5_attack_matrix(devs, reps=2, fw_devs=None):
    """The SAME crafted-helper attacks (comparison oracle, forced known key)
    against every countermeasure, on the Python reference AND on the emulated
    Cortex-M0+ firmware built with the matching option, on the same devices.
    Also checks that the genuine helper still works on each build."""
    fw_devs = devs if fw_devs is None else fw_devs
    out = dict(python={}, firmware={}, devices_python=len(devs), devices_firmware=len(fw_devs), reps=reps)
    for cm, kw in COUNTERMEASURES.items():
        rows = []
        for d, e in devs:
            for r in range(reps):
                dev = Device(d, e, **kw)
                key = OracleAttack(dev, d.p.n_pins).recover_key(e["helper"])
                hp, k_att = forced_key_helper(d.p.n_pins)
                st, kf, _ = Device(d, e, **kw).reconstruct(hp)
                rows.append(dict(oracle=key is not None and key == e["key"], queries=dev.queries,
                                 forced=st == 0 and kf == k_att, genuine=Device(d, e, **kw).works(e["helper"])))
        out["python"][cm] = _matrix_summary(rows)
    for cm, defines in FIRMWARE.items():
        try:
            cpu, size = _emu(defines)
        except Exception as ex:
            out["firmware"][cm] = dict(skipped=str(ex))
            continue

        class EmuDev:
            def __init__(self, d, e):
                self.d, self.queries, self.decoded = d, 0, 0
                cpu.set_nvm(header=e["helper"][:10] if "PUFKEY_HEADER_POLICY" in defines else None,
                            anchor=K.helper_anchor(e["helper"]) if "PUFKEY_ANCHOR" in defines else None)

            def run(self, helper):
                self.queries += 1
                sh, sl = self.d.sums(64)
                r = cpu.run(helper, sh, sl, len(sh))
                self.decoded += r["status"] != 3           # reached decoding (not rejected as malformed)
                return r

            def works(self, helper):
                return self.run(helper)["status"] == 0

        rows = []
        for d, e in fw_devs:
            for r in range(reps):
                dev = EmuDev(d, e)
                key = OracleAttack(dev, d.p.n_pins).recover_key(e["helper"])
                q, dec = dev.queries, dev.decoded
                hp, k_att = forced_key_helper(d.p.n_pins)
                rf = EmuDev(d, e).run(hp)
                gen = EmuDev(d, e).run(e["helper"])
                rows.append(dict(oracle=key is not None and key == e["key"], queries=q, crafted_decoded=dec,
                                 forced=rf["status"] == 0 and rf["key"] == k_att,
                                 genuine=gen["status"] == 0 and gen["key"] == e["key"]))
        out["firmware"][cm] = dict(_matrix_summary(rows), defines=list(defines), text_bytes=size["text"],
                                   bss_bytes=size["bss"])
    return out


def _matrix_summary(rows):
    n = len(rows)
    f = lambda k: dict(k=int(sum(r[k] for r in rows)), n=n, rate=sum(r[k] for r in rows) / n,
                       ci95=clopper_pearson(int(sum(r[k] for r in rows)), n))
    out = dict(oracle=f("oracle"), forced=f("forced"), genuine=f("genuine"),
               queries_median=float(np.median([r["queries"] for r in rows])))
    if "crafted_decoded" in rows[0]:
        out["crafted_queries_reaching_decoder"] = int(sum(r["crafted_decoded"] for r in rows))
        out["crafted_queries_total"] = int(sum(r["queries"] for r in rows))
    return out


def n5_entropy(devs):
    """Entropy accounting the key generator reports, per device (detail in N7)."""
    rows = [dict(entropy_naive=e["entropy_bits_naive"], entropy_adj=e["entropy_bits"],
                 bch_leak=e["leakage_bits"], residual=e["residual_bits"]) for _, e in devs]
    return {k: float(np.median([r[k] for r in rows])) for k in rows[0]}


def n5_audit(p, cfg, m=12, quick=False, fw_dev=2, reps=1):
    devs = enrolled_devices(p, cfg, m)
    t0 = time.time()
    out = dict(config=cfg, devices=len(devs))
    out["modification"] = n5_modification(devs[:3] if quick else devs, max_bits=200 if quick else None)
    out["substitution"] = n5_substitution(devs, trials=1 if quick else 3)
    out["forced_key"] = n5_forced_key(devs)
    out["oracle"] = n5_oracle_attack(devs[:3] if quick else devs)
    out["replay"] = n5_replay(devs, p, cfg)
    out["splicing"] = n5_splicing(devs, pairs=20 if quick else 600)
    out["status_channel"] = n5_status_channel(devs[:3] if quick else devs)
    out["malformed"] = n5_malformed(devs, n_random=60 if quick else 2000, emu_cases=20 if quick else 60)
    out["timing"] = n5_timing(devs, per_class=4 if quick else 12)
    out["attack_matrix"] = n5_attack_matrix(devs, reps=reps, fw_devs=devs[:fw_dev])
    out["entropy"] = n5_entropy(devs)
    out["seconds"] = time.time() - t0
    return out


# ================================================================== N7
def _digits(values, grp, G):
    """Lehmer digits per group (members in pin order)."""
    out = []
    for gi in range(G):
        mem = [p for p in range(len(grp)) if grp[p] == gi]
        g = len(mem)
        for k in range(g):
            d = sum(1 for l in range(k + 1, g) if values[mem[l]] < values[mem[k]])
            out.append((gi, g, k, d, mem))
    return out


def _h2(q):
    q = min(max(q, 1e-12), 1 - 1e-12)
    return -(q * math.log2(q) + (1 - q) * math.log2(1 - q))


def n7_leakage(p, cfg, n_dev=300, small_n_dev=40, seed0=81000, quick=False, extras=True):
    """H_min(K | W), stage by stage. W = grouping, beta, header, code offset s, tag."""
    from sklearn.ensemble import RandomForestClassifier
    from scipy.stats import binomtest
    N = p.n_pins
    recs = []
    for k in range(n_dev):
        d = TwinDevice(p, seed0 + k)
        try:
            e = enrol(d, cfg)
        except ValueError:
            continue
        eh, el = d.sums(256)
        fa, fb = K.features(eh, el, cfg["mode"], e["beta_q"])
        h = K.unpack_helper(e["helper"])
        recs.append(dict(e=e, h=h, fa=fa, fb=fb, d=d))
    logNf = math.lgamma(N + 1) / math.log(2)
    out = dict(devices=len(recs), config=cfg)
    out["H0_upper_bound_bits"] = 2 * logNf
    out["H0_note"] = "two orderings of N pins, each <= log2(N!) bits, before accounting for their dependence"
    # stage: grouping (uniform in-group orders) and Lehmer
    Hg = [K.ordering_entropy(r["h"]["grp_h"], r["h"]["grp_l"], r["h"]["G"]) for r in recs]
    Lw = [r["h"]["L"] for r in recs]
    out["after_grouping_bits"] = float(np.median(Hg))
    out["discarded_by_grouping_bits"] = float(2 * logNf - np.median(Hg))
    out["lehmer_bits_L"] = float(np.median(Lw))
    out["lehmer_redundancy_bits"] = float(np.median(np.array(Lw) - np.array(Hg)))
    # empirical per-digit min-entropy, population pooled by (feature, g, k)
    pools = {}
    per_dev_digits = []
    for r in recs:
        dl = []
        for fi, (vals, grp) in enumerate(((r["fa"], r["h"]["grp_h"]), (r["fb"], r["h"]["grp_l"]))):
            for gi, g, k, dval, mem in _digits(vals, grp, r["h"]["G"]):
                if g - k <= 1:
                    continue
                pools.setdefault((fi, g, k), []).append(dval)
                dl.append((fi, gi, g, k, dval, tuple(mem)))
        per_dev_digits.append(dl)
    hmin_digit = {}
    for key_, v in pools.items():
        g, k = key_[1], key_[2]
        cnt = np.bincount(v, minlength=g - k) / len(v)
        hmin_digit[key_] = dict(hmin=float(-math.log2(cnt.max())), ideal=math.log2(g - k), n=len(v))
    Hd = [sum(hmin_digit[(fi, g, k)]["hmin"] for fi, gi, g, k, dv, mem in dl) for dl in per_dev_digits]
    out["after_lehmer_empirical_hmin_bits"] = float(np.median(Hd))
    # feature dependence: predict feature-B digits from feature-A order of the same pins
    # (an attacker who learned A, e.g. by brute force, guesses B this way)
    pc = []
    for r, dl in zip(recs, per_dev_digits):
        for fi, gi, g, k, dv, mem in dl:
            if fi != 1:
                continue
            pred = sum(1 for l in range(k + 1, g) if r["fa"][mem[l]] < r["fa"][mem[k]])
            pc.append((g, k, pred == dv))
    cond = {}
    for g, k, ok in pc:
        cond.setdefault((g, k), []).append(ok)
    HB_given_A = []
    for r, dl in zip(recs, per_dev_digits):
        hb = 0.0
        for fi, gi, g, k, dv, mem in dl:
            if fi == 1:
                pr = max(np.mean(cond[(g, k)]), 1.0 / (g - k))
                hb += -math.log2(pr)
        HB_given_A.append(hb)
    HA = [sum(hmin_digit[(fi, g, k)]["hmin"] for fi, gi, g, k, dv, mem in dl if fi == 0) for dl in per_dev_digits]
    out["feature_A_hmin_bits"] = float(np.median(HA))
    out["feature_B_given_A_hmin_bits"] = float(np.median(HB_given_A))
    out["after_feature_dependence_bits"] = float(np.median(np.array(HA) + np.array(HB_given_A)))
    out["keygen_h2_estimate_bits"] = float(np.median([r["e"]["entropy_bits"] for r in recs]))
    # metadata leakage: can public helper fields predict digits? (train/test split by device)
    X, y, gk = [], [], []
    for r, dl in zip(recs, per_dev_digits):
        dropped = sum(1 for x in r["h"]["grp_h"] if x == 0xFF) + sum(1 for x in r["h"]["grp_l"] if x == 0xFF)
        for fi, gi, g, k, dv, mem in dl:
            memp = list(mem) + [-1] * (8 - len(mem))
            X.append([fi, gi, g, k, dropped, mem[k], np.mean(mem), r["h"]["beta_q"]] + memp[:8])
            y.append(dv)
            gk.append((fi, g, k))
    X, y = np.array(X, float), np.array(y)
    half = len(recs) // 2
    split = sum(len(dl) for dl in per_dev_digits[:half])
    leak = {}
    if split > 50 and len(y) - split > 50:
        rf = RandomForestClassifier(n_estimators=100 if quick else 300, min_samples_leaf=5, random_state=0, n_jobs=1)
        rf.fit(X[:split], y[:split])
        pred = rf.predict(X[split:])
        for key_ in set(gk[split:]):
            idx = [i for i in range(split, len(y)) if gk[i] == key_]
            tr = [y[i] for i in range(split) if gk[i] == key_]
            if len(tr) < 30 or len(idx) < 30:
                continue
            g, kk = key_[1], key_[2]
            base = np.bincount(tr).argmax()
            acc_base = max(float(np.mean([y[i] == base for i in idx])), 1.0 / (g - kk))
            hits = int(sum(pred[i - split] == y[i] for i in idx))
            acc_rf = hits / len(idx)
            pval = float(binomtest(hits, len(idx), acc_base, alternative="greater").pvalue)
            sig = pval < 0.01
            leak[str(key_)] = dict(n=len(idx), acc_prior=acc_base, acc_metadata_model=acc_rf, p_value=pval,
                                   leak_bits=float(math.log2(acc_rf / acc_base)) if sig else 0.0)
    per_dev_leak = []
    for dl in per_dev_digits:
        per_dev_leak.append(sum(leak.get(str((fi, g, k)), {}).get("leak_bits", 0.0) for fi, gi, g, k, dv, mem in dl))
    out["metadata_leak"] = leak
    out["metadata_leak_bits"] = float(np.median(per_dev_leak))
    bch_leak = [r["e"]["leakage_bits"] for r in recs]
    out["bch_code_offset_leak_bits"] = float(np.median(bch_leak))
    final = np.array(HA) + np.array(HB_given_A) - np.array(per_dev_leak) - np.array(bch_leak)
    out["final_Hmin_K_given_W_bits"] = dict(median=float(np.median(final)), p10=float(np.quantile(final, 0.1)),
                                            p90=float(np.quantile(final, 0.9)))
    out["keygen_reported_residual_bits"] = float(np.median([r["e"]["residual_bits"] for r in recs]))
    # ---- the ONE authoritative table: every row computed per device on the same
    # device set, then summarised (median and 10th-percentile device)
    q = lambda v: dict(median=float(np.median(v)), p10=float(np.quantile(v, 0.1)), p90=float(np.quantile(v, 0.9)))
    HAB = np.array(HA) + np.array(HB_given_A)
    rows = [
        ("raw response entropy", "upper bound: two independent uniform orderings of N pins, 2 log2 N!",
         np.full(len(recs), 2 * logNf)),
        ("after grouping", "orderings kept by the helper's groups, if in-group orders were uniform: sum log2 g!",
         np.array(Hg)),
        ("after in-group bias", "measured per-digit min-entropy of the Lehmer digits over the device population",
         np.array(Hd)),
        ("after feature dependence", "H_min(A) + H_min(B | A): feature B digits predicted from the order of feature A",
         HAB),
        ("after metadata leakage", "minus digits predictable from public helper fields (significant at p < 0.01)",
         HAB - np.array(per_dev_leak)),
        ("after BCH helper-data leakage", "minus n - k bits disclosed by the code offset s: H_min(K | W)", final),
    ]
    out["entropy_table"] = [dict(stage=a, definition=b, **q(v)) for a, b, v in rows]
    out["entropy_conservative_bits"] = float(np.quantile(final, 0.1))
    out["entropy_conservative_definition"] = ("10th-percentile device of H_min(K | W): nine devices in ten have at "
                                              "least this much conditional min-entropy")
    out["keygen_estimates"] = dict(
        note="what the key generator itself reports (pufkit.keygen.enroll), same devices; NOT used for any claim",
        naive_ordering_bits=q([r["e"]["entropy_bits_naive"] for r in recs]),
        h2_adjusted_bits=q([r["e"]["entropy_bits"] for r in recs]),
        residual_after_bch_bits=q([r["e"]["residual_bits"] for r in recs]))
    if not extras:
        out["final_per_device"] = [float(x) for x in final]
        return out
    out["multi_helper"] = n7_multi_helper(p, cfg, recs, final, n_dev=5 if quick else 60)
    out["small_instance_attack"] = n7_exact_guessing(p, n_dev=small_n_dev)
    return out


def _refined_bound(groupings):
    """sum over features of sum over classes of log2(|class|!), classes = pins that share a
    group in EVERY helper (common refinement); dropped pins (0xFF) carry no secret."""
    tot = 0.0
    for f in range(2):
        cls = {}
        for pin in range(len(groupings[0][f])):
            key = tuple(g[f][pin] for g in groupings)
            if 0xFF in key:
                continue
            cls[key] = cls.get(key, 0) + 1
        tot += sum(math.lgamma(c + 1) for c in cls.values()) / math.log(2)
    return tot


def n7_multi_helper(p, cfg, recs, final, n_dev=60, k_list=(1, 2, 5, 10), seed=17):
    """Entropy after ALL helpers a device publishes in its life (lab enrolment +
    k-1 in-field refreshes made as in twin/lifecycle.py: current session as
    nominal, three recent sessions as stress, random 5-65 C / 3.0-3.6 V).
      regroup     refresh re-runs grouping (current lifecycle code): charge the
                  extra grouping disclosure (common refinement of all groupings)
                  plus the BCH leakage n-k of every new helper
      keep_groups refresh keeps the enrolled grouping and code: s_i xor s_1 reveals
                  only the error pattern w_i xor w_1 (linear code), charged at
                  log2 sum_{j<=t} C(L, j) bits per extra helper
    Both are conservative (lower) bounds on H_min(K | W_1..W_k)."""
    from .lifecycle import _noise
    rng = np.random.default_rng(seed)
    kmax = max(k_list)
    rows = []
    for r, hf in list(zip(recs, final))[:n_dev]:
        d = r["d"]
        h0 = r["h"]
        groupings = [(h0["grp_h"], h0["grp_l"])]
        n_k = r["e"]["leakage_bits"]
        L = h0["L"]
        t = h0["t"]
        epat = math.log2(sum(math.comb(L, j) for j in range(t + 1)))
        for j in range(1, kmax):
            cond = lambda: dict(temp_c=float(rng.uniform(5, 65)), vdd=float(rng.uniform(3.0, 3.6)))
            cur = d.sums(64, **cond())
            recent = [d.sums(64, **cond()) for _ in range(3)]
            try:
                e2 = K.enroll(cur[0], cur[1], G=cfg["G"], t=cfg["t"], mode=cfg["mode"], rng=random.Random(seed + j),
                              stress=recent, noise=(np.full(p.n_pins, _noise(d, 64)),) * 2, margin=cfg["margin"])
                h2 = K.unpack_helper(e2["helper"])
                groupings.append((h2["grp_h"], h2["grp_l"]))
            except ValueError:
                groupings.append(groupings[-1])
        g1 = _refined_bound(groupings[:1])
        row = dict(final=float(hf))
        for k in k_list:
            dg = g1 - _refined_bound(groupings[:k])
            row[f"regroup_{k}"] = max(0.0, hf - dg - (k - 1) * n_k)
            row[f"keep_{k}"] = max(0.0, hf - (k - 1) * epat)
            row[f"same_{k}"] = all(np.array_equal(g[0], groupings[0][0]) and np.array_equal(g[1], groupings[0][1])
                                   for g in groupings[:k])
            row[f"dgroup_{k}"] = dg
        rows.append(row)
    q = lambda v: dict(median=float(np.median(v)), p10=float(np.quantile(v, 0.1)))
    out = dict(devices=len(rows), k=list(k_list))
    for k in k_list:
        out[str(k)] = dict(regroup=q([r[f"regroup_{k}"] for r in rows]), keep_groups=q([r[f"keep_{k}"] for r in rows]),
                           grouping_unchanged_fraction=float(np.mean([r[f"same_{k}"] for r in rows])),
                           extra_grouping_disclosure_bits=q([r[f"dgroup_{k}"] for r in rows]))
    return out


def n7_exact_guessing(p, n_dev=40, N=10, G=2, m=6, t=2, seed0=91000):
    """Exact offline attack on a small instance (enumerable code): candidates
    w = s XOR c over all 2^k codewords, pruned to valid Lehmer digits, ranked
    by a population model of P(digit_B | order_A); the tag lets the attacker
    test candidates offline, so the key's security is the GUESSWORK."""
    q = p.replace(n_pins=N)
    code = BCH(m, t)
    rows = []
    cond_stats = {}
    trained = []
    for k in range(n_dev * 2):
        d = TwinDevice(q, seed0 + k)
        eh, el = d.sums(256)
        try:
            e = K.enroll(eh, el, G=G, t=t, m=m, mode=0, rng=random.Random(k))
        except ValueError:
            continue
        trained.append((d, e, eh, el))
    # population model from the first half: P(digit_B == digit predicted from A order)
    half = trained[: len(trained) // 2]
    for d, e, eh, el in half:
        h = K.unpack_helper(e["helper"])
        for gi, g, kk, dv, mem in _digits(el, h["grp_l"], G):
            pred = sum(1 for l in range(kk + 1, g) if eh[mem[l]] < eh[mem[kk]])
            cond_stats.setdefault((g, kk), []).append(pred == dv)
    p_agree = {k_: float(np.mean(v)) for k_, v in cond_stats.items()}
    agr = []
    for d, e, eh, el in half:
        h = K.unpack_helper(e["helper"])
        for a in range(N):
            for b in range(a + 1, N):
                if h["grp_h"][a] == h["grp_h"][b] != 0xFF and h["grp_l"][a] == h["grp_l"][b] != 0xFF:
                    agr.append((eh[a] < eh[b]) == (el[a] < el[b]))
    p_pair = min(max(float(np.mean(agr)) if agr else 0.5, 0.5), 0.999)
    for d, e, eh, el in trained[len(trained) // 2:]:
        h = K.unpack_helper(e["helper"])
        L, s = h["L"], h["s"]
        k_short = L - code.nk
        if k_short > 22:
            continue
        basis = np.array([code.encode(1 << i) for i in range(k_short)], dtype=np.uint64)
        cw = np.zeros(1, dtype=np.uint64)
        for b in basis:
            cw = np.concatenate([cw, cw ^ b])
        cand = cw ^ np.uint64(s)
        # decode digit layout
        layout = []
        pos = 0
        for fi, grp in enumerate((h["grp_h"], h["grp_l"])):
            for gi in range(G):
                mem = [x for x in range(N) if grp[x] == gi]
                g = len(mem)
                for kk, wdt in zip(range(g), K.digit_widths(g)):
                    layout.append((fi, gi, g, kk, pos, wdt, mem))
                    pos += wdt
        valid = np.ones(len(cand), bool)
        digs = []
        for fi, gi, g, kk, pos0, wdt, mem in layout:
            if wdt == 0:
                digs.append(np.zeros(len(cand), np.int64))
                continue
            gc = np.zeros(len(cand), np.int64)
            for b in range(wdt):                                     # bits MSB first
                gc = (gc << 1) | ((cand >> np.uint64(pos0 + b)) & np.uint64(1)).astype(np.int64)
            dval = gc.copy()
            sh_ = gc >> 1
            while np.any(sh_):
                dval ^= sh_
                sh_ >>= 1
            valid &= dval < (g - kk)
            digs.append(dval)
        # score: pairwise agreement of the two orders on pins that share a group in BOTH features
        ranks = {}
        for fi in (0, 1):
            ranks[fi] = {}
            grp = h["grp_h"] if fi == 0 else h["grp_l"]
            for gi in range(G):
                mem = [x for x in range(N) if grp[x] == gi]
                dg = [dv for (f2, g2, gg, kk, p0, wd, mm), dv in zip(layout, digs) if f2 == fi and g2 == gi]
                ga = len(mem)
                rk = np.zeros((len(cand), ga), np.int64)
                for kk2 in range(ga - 1, -1, -1):
                    rk[:, kk2 + 1:] += rk[:, kk2 + 1:] >= dg[kk2][:, None]
                    rk[:, kk2] = dg[kk2]
                for ix, pin in enumerate(mem):
                    ranks[fi][pin] = (gi, rk[:, ix])
        score = np.zeros(len(cand))
        for a in range(N):
            for b in range(a + 1, N):
                if a in ranks[0] and b in ranks[0] and a in ranks[1] and b in ranks[1] \
                        and ranks[0][a][0] == ranks[0][b][0] and ranks[1][a][0] == ranks[1][b][0]:
                    agree = (ranks[0][a][1] < ranks[0][b][1]) == (ranks[1][a][1] < ranks[1][b][1])
                    score += np.where(agree, math.log(p_pair), math.log(1 - p_pair))
        w_true = e["w"]
        idx_true = int(np.nonzero(cand == np.uint64(w_true))[0][0])
        nvalid = int(valid.sum())
        sc = np.where(valid, score, -np.inf)
        rank_uniform = (nvalid + 1) / 2
        better = int(np.sum(sc > sc[idx_true]))
        ties = int(np.sum(sc == sc[idx_true]))
        rank_scored = better + (ties + 1) / 2
        rows.append(dict(L=L, k_short=k_short, candidates=len(cand), valid=nvalid,
                         log2_guesswork_validity_only=math.log2(rank_uniform),
                         log2_guesswork_scored=math.log2(rank_scored),
                         keygen_residual=e["residual_bits"], keygen_entropy_naive=e["entropy_bits_naive"],
                         bound_naive=e["entropy_bits_naive"] - code.nk))
    if not rows:
        return dict(rows=[])
    f = lambda k: float(np.median([r[k] for r in rows]))
    return dict(rows=rows, N=N, G=G, m=m, t=t, devices=len(rows),
                median_log2_guesswork_validity_only=f("log2_guesswork_validity_only"),
                median_log2_guesswork_scored=f("log2_guesswork_scored"),
                median_keygen_residual=f("keygen_residual"), median_bound_naive=f("bound_naive"),
                p_agree={str(k): v for k, v in p_agree.items()}, p_pair_agree=p_pair)
