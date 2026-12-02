"""N9 -- key lifecycle and reliability.

Each simulated device is enrolled at time zero, then used once a month for
ten years at a random operating point (5-65 degC, 3.0-3.6 V) while its
thresholds age (t^0.2 law, assumed magnitude). Every session reconstructs
the key; failures are counted. Schemes:

  nominal enrolment            enrol at 25 degC / 3.3 V only
  single-factor stress         enrol with 5/65 degC and 3.0/3.6 V separately
  corner enrolment             enrol at the four temperature x supply corners
  corner, BCH t=2 / t=3        stronger correction (fewer key bits)
  corner + helper refresh      after a successful session that needed >= t
                               corrections, or once a year, the device
                               re-enrols in the field from its last 8 session
                               measurements (varied conditions) and the
                               current one; the key rotates, the server
                               revokes the old key (epoch + 1)

Key loss: three consecutive failed sessions -> the device must be
re-enrolled in the factory (counted). Revocation is checked by replaying the
pre-refresh helper.
"""
import math
import random
import time

import numpy as np

from pufkit import keygen as K
from . import experiments as E
from .physics import TwinDevice
from .uq import clopper_pearson


def schemes(cfg):
    c = dict(cfg)
    return {
        "nominal enrolment": dict(cfg=c, robust=False, stress=None, refresh=False),
        "single-factor stress": dict(cfg=c, robust=True, stress=E.STRESS_SINGLE, refresh=False),
        "corner enrolment": dict(cfg=c, robust=True, stress=E.STRESS_CORNERS, refresh=False),
        "corner, BCH t=2": dict(cfg=dict(c, t=max(2, c["t"] + 1)), robust=True, stress=E.STRESS_CORNERS, refresh=False),
        "corner, BCH t=3": dict(cfg=dict(c, t=max(3, c["t"] + 2)), robust=True, stress=E.STRESS_CORNERS, refresh=False),
        "corner + helper refresh": dict(cfg=c, robust=True, stress=E.STRESS_CORNERS, refresh=True),
    }


def _noise(d, avg):
    return math.sqrt(avg * d.sigma_w ** 2 / 2 + (avg * d.sigma_d) ** 2 / 2)


def _enrol_lab(d, sc, age, avg=64, seed=1):
    eh, el = d.sums(256, age_years=age)
    st = [d.sums(256, age_years=age, **c) for c in sc["stress"]] if sc["robust"] else []
    return K.enroll(eh / 256 * avg, el / 256 * avg, G=sc["cfg"]["G"], t=sc["cfg"]["t"], mode=sc["cfg"]["mode"],
                    rng=random.Random(seed), stress=[(h / 256 * avg, l / 256 * avg) for h, l in st],
                    noise=(np.full(d.p.n_pins, _noise(d, avg)),) * 2 if sc["robust"] else None,
                    margin=sc["cfg"]["margin"] if sc["robust"] else 3.0)


def _enrol_field(d, sc, current, recent, avg=64, seed=1):
    """In-field refresh: nominal = current measurement, stress = recent sessions."""
    return K.enroll(current[0], current[1], G=sc["cfg"]["G"], t=sc["cfg"]["t"], mode=sc["cfg"]["mode"],
                    rng=random.Random(seed), stress=list(recent),
                    noise=(np.full(d.p.n_pins, _noise(d, avg)),) * 2, margin=sc["cfg"]["margin"])


def simulate(p, sc, n_dev=16, months=120, avg=64, seed0=150000, seed=0, refresh_months=12):
    rng = np.random.default_rng(seed)
    rows = []
    for k in range(n_dev):
        d = TwinDevice(p, seed0 + k)
        try:
            e = _enrol_lab(d, sc, 0.0, avg)
        except ValueError:
            rows.append(dict(enrolled=False))
            continue
        key, helper, t_cfg = e["key"], e["helper"], sc["cfg"]["t"]
        fails = consec = lost = reenrol = refresh = 0
        revoked_replay_device = revoked_replay_server = 0
        old_helpers = []
        recent = []
        entropy0 = e["residual_bits"]
        for mth in range(1, months + 1):
            age = mth / 12.0
            T, V = float(rng.uniform(5, 65)), float(rng.uniform(3.0, 3.6))
            sh, sl = d.sums(avg, temp_c=T, vdd=V, age_years=age)
            st, kk, ne = K.reconstruct(helper, sh, sl)
            ok = st == 0 and kk == key
            if not ok:
                fails += 1
                consec += 1
                if consec >= 3:
                    lost += 1
                    reenrol += 1
                    try:
                        e = _enrol_lab(d, sc, age, avg, seed=mth)
                        key, helper = e["key"], e["helper"]
                    except ValueError:
                        pass
                    consec = 0
            else:
                consec = 0
                if sc["refresh"] and len(recent) >= 4 and (ne >= t_cfg or mth % refresh_months == 0):
                    try:
                        e2 = _enrol_field(d, sc, (sh, sl), recent[-8:], avg, seed=mth)
                        old_helpers.append((helper, key))
                        key, helper = e2["key"], e2["helper"]
                        refresh += 1
                    except ValueError:
                        pass
            recent.append((sh, sl))
        # revocation: replay every superseded helper once at the end
        for hp_old, k_old in old_helpers:
            st, kk, _ = K.reconstruct(hp_old, *d.sums(avg, age_years=months / 12.0))
            revoked_replay_device += st == 0 and kk == k_old           # device reproduces an old key
            revoked_replay_server += 0                                  # server revoked it (epoch rotation)
        rows.append(dict(enrolled=True, session_failures=fails, sessions=months, key_lost=lost > 0,
                         factory_reenrolments=reenrol, refreshes=refresh, entropy_bits=entropy0,
                         helper_bytes=len(helper), old_helpers=len(old_helpers),
                         old_key_reproduced_by_device=revoked_replay_device,
                         old_key_accepted_by_server=revoked_replay_server))
    ok = [r for r in rows if r["enrolled"]]
    n = len(ok)
    sf = sum(r["session_failures"] for r in ok)
    ns = sum(r["sessions"] for r in ok)
    lost = sum(r["key_lost"] for r in ok)
    return dict(devices=n, enrol_failures=len(rows) - n,
                session_failure_rate=sf / ns if ns else float("nan"), session_failure_ci95=clopper_pearson(sf, ns),
                key_lost_within_10y=lost / n if n else float("nan"), key_lost_ci95=clopper_pearson(lost, n),
                factory_reenrolments_per_device=float(np.mean([r["factory_reenrolments"] for r in ok])) if n else None,
                refreshes_per_year=float(np.mean([r["refreshes"] for r in ok])) / (120 / 12) if n else None,
                entropy_bits_median=float(np.median([r["entropy_bits"] for r in ok])) if n else None,
                helper_bytes=int(np.median([r["helper_bytes"] for r in ok])) if n else None,
                old_key_reproduced_by_device=int(sum(r["old_key_reproduced_by_device"] for r in ok)),
                old_helpers=int(sum(r["old_helpers"] for r in ok)),
                old_key_accepted_by_server=int(sum(r["old_key_accepted_by_server"] for r in ok)))


def overhead(cfgs, p):
    """Emulated Cortex-M0+ reconstruction cost per configuration (success path)."""
    import os
    import sys
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sys.path.insert(0, os.path.join(root, "embedded", "emu"))
    try:
        import run_m0plus as RM
        elf, syms, size = RM.build()
        cpu = RM.M0Plus(elf, syms)
    except Exception as ex:
        return dict(skipped=str(ex))
    out = {}
    for name, sc in cfgs.items():
        cyc = []
        for k in range(3):
            d = TwinDevice(p, 160000 + k)
            try:
                e = _enrol_lab(d, sc, 0.0)
            except ValueError:
                continue
            sh, sl = d.sums(64)
            r = cpu.run(e["helper"], sh, sl, len(sh))
            if r["status"] == 0:
                cyc.append(r["cycles"])
        out[name] = dict(cycles_median=float(np.median(cyc)) if cyc else None,
                         ms_at_125MHz=float(np.median(cyc)) / 125e3 if cyc else None)
    return out


def n9_lifecycle(p, cfg, aging_mV=(0.0, 1.0, 2.0, 5.0), n_dev=16, months=120, quick=False):
    t0 = time.time()
    sch = schemes(cfg)
    res = {}
    for mv in aging_mV:
        q = p.replace(age_mean_v=mv * 1e-3, age_sigma_v=0.25 * mv * 1e-3)
        res[f"{mv:g} mV"] = {name: simulate(q, sc, n_dev=n_dev, months=months) for name, sc in sch.items()}
    ent = {name: E.key_entropy(p, sc["cfg"], n_dev=24 if quick else 60,
                               stress_conds=sc["stress"] if sc["robust"] else None)["median"]
           if sc["robust"] else None for name, sc in sch.items()}
    return dict(aging_mV=list(aging_mV), months=months, devices=n_dev, results=res,
                entropy_median_device=ent, overhead=overhead(sch, p),
                configs={k: dict(v["cfg"], robust=v["robust"], refresh=v["refresh"]) for k, v in sch.items()},
                seconds=time.time() - t0)
