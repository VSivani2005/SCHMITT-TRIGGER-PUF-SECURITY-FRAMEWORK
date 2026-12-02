"""Physics-informed digital twin of the GPIO Schmitt-trigger PUF.

Base model = the circuit equations of Grossi et al. (IEEE Access 2025),
Eq. (1)-(5) and the empirical temperature law Eq. (14). Extended with the
effects the paper does not model, each with an explicit parameter so that it
can be (a) calibrated to the paper where the paper constrains it, or
(b) swept as an UNCERTAIN parameter where it does not.

Per pin i of a device, at supply V, temperature T (degC), age y (years):
  V_iH(V,y) = V_iH0 * (kappa_H*V/Vn + 1-kappa_H) - A_iH*(y/10)^n_age
  V_iL(V,y) = V_iL0 * (kappa_L*V/Vn + 1-kappa_L) - A_iL*(y/10)^n_age
  tau        = R * (C + C_p)
  t_H,i = tau*ln((V-V_iL)/(V-V_iH)) * (1 + a_iH*u(T)) + d_iH
  t_L,i = tau*ln(V_iH/V_iL)         * (1 + a_iL*u(T)) + d_iL
  u(T)  = T^1.6 - 25^1.6            (the paper's measured power law, Eq. 14)
Measurement noise per single-period measurement, per phase:
  white jitter  ~ N(0, sigma_w)            (averages out as 1/sqrt(A))
  slow drift    AR(1) over rounds, sd sigma_d, correlation length L rounds
                (does NOT average out inside a window -> steadiness floor)
  quantisation to the platform tick (10 ns FPGA, 8 ns RP2040).
Process variation: V_iH0, V_iL0 = device offset + bank offset + pin mismatch,
pin mismatch of H and L correlated with rho_HL.
"""
import math
from dataclasses import dataclass, field, asdict

import numpy as np

from pufkit import groups_for
from pufkit.io import Acq


@dataclass
class TwinParams:
    # ---- circuit (paper values) ------------------------------------------
    r_ohm: float = 22e3
    c_farad: float = 1e-9
    vdd_nom: float = 3.3
    # ---- thresholds (calibrated: mean period 5.48 us, pin spread) ----------
    v_center: float = 1.60          # (V_H+V_L)/2, not identifiable from the paper
    v_width: float = 0.20           # V_H - V_L, calibrated to the mean period
    sigma_v: float = 0.010          # pin mismatch (V), calibrated to pin spread
    sigma_dev: float = 0.020        # device-to-device offset (V), common to all pins
    sigma_bank: float = 0.003       # header/bank offset (V)
    rho_hl: float = 0.3             # UNCERTAIN: correlation of V_H and V_L mismatch
    # ---- supply (UNCERTAIN, the paper never tested it) ---------------------
    kappa_h: float = 0.7            # 1 = threshold proportional to VDD
    kappa_l: float = 0.7
    # ---- temperature (calibrated to Fig. 13/14) ------------------------------
    a_mean: float = -2.6e-4         # relative period coefficient per degC^1.6
    a_sigma: float = 2.0e-5         # pin-to-pin spread, calibrated to reliability
    a_hl_corr: float = 0.8          # UNCERTAIN: how the law splits over t_H/t_L
    # ---- loop parasitics (UNCERTAIN; RC sweep measures them on hardware) ------
    cp_farad: float = 150e-12
    delay_ns: float = 12.0
    delay_sigma_ns: float = 1.5
    # ---- noise (calibrated per board to Table 2) -------------------------------
    sigma_w_ns: float = 15.0        # median white jitter per period
    sigma_w_spread: float = 0.3     # log-sd across devices
    sigma_d_ns: float = 1.0         # median slow-drift sd per period
    sigma_d_spread: float = 0.3
    drift_len: float = 2000.0       # correlation length of the drift, rounds
    # calibrated per-board (sigma_w, sigma_d) pairs from Table 2; when set,
    # each device takes one board's noise profile (+10 % jitter)
    noise_library: list = field(default_factory=list)
    # ---- aging (UNCERTAIN; NBTI-like power law) ---------------------------------
    age_mean_v: float = 0.0         # mean threshold shift after 10 years (V)
    age_sigma_v: float = 0.0        # pin-to-pin spread of that shift (V)
    age_n: float = 0.2              # time exponent
    # ---- platform --------------------------------------------------------------
    platform: str = "fpga"
    n_pins: int = 30
    tick_ns: float = 10.0
    noise_df: float = 0.0         # 0 = Gaussian white jitter; >2 = Student-t (unit variance), misspecification test

    def replace(self, **kw):
        d = asdict(self)
        d.update(kw)
        return TwinParams(**d)


PAPER_PARAMS = TwinParams()          # overwritten by calibrate.py results


class TwinDevice:
    """One virtual device: fixed 'silicon' (seeded) + noise process."""

    def __init__(self, params: TwinParams, seed: int, noise_seed=None):
        p = self.p = params
        rng = np.random.default_rng(seed)
        n = p.n_pins
        z = rng.standard_normal((2, n))
        zl = p.rho_hl * z[0] + math.sqrt(max(0.0, 1 - p.rho_hl ** 2)) * z[1]
        groups = groups_for(p.platform, n)
        bank = {g: rng.normal(0, p.sigma_bank, 2) for g in sorted(set(groups))}
        boff = np.array([bank[g] for g in groups])
        dev = rng.normal(0, p.sigma_dev)
        self.vih0 = p.v_center + p.v_width / 2 + dev + boff[:, 0] + p.sigma_v * z[0]
        self.vil0 = p.v_center - p.v_width / 2 + dev + boff[:, 1] + p.sigma_v * zl
        za = rng.standard_normal((2, n))
        zal = p.a_hl_corr * za[0] + math.sqrt(max(0.0, 1 - p.a_hl_corr ** 2)) * za[1]
        self.a_h = p.a_mean + p.a_sigma * za[0]
        self.a_l = p.a_mean + p.a_sigma * zal
        self.d_h = rng.normal(p.delay_ns, p.delay_sigma_ns, n)
        self.d_l = rng.normal(p.delay_ns, p.delay_sigma_ns, n)
        self.cp = p.cp_farad * (1 + 0.05 * rng.standard_normal())
        self.age_h = rng.normal(p.age_mean_v, p.age_sigma_v, n)
        self.age_l = rng.normal(p.age_mean_v, p.age_sigma_v, n)
        if p.noise_library:
            sw, sd = p.noise_library[int(rng.integers(len(p.noise_library)))]
            self.sigma_w = sw * math.exp(0.1 * rng.standard_normal())
            self.sigma_d = sd * math.exp(0.1 * rng.standard_normal())
        else:
            self.sigma_w = p.sigma_w_ns * math.exp(p.sigma_w_spread * rng.standard_normal())
            self.sigma_d = p.sigma_d_ns * math.exp(p.sigma_d_spread * rng.standard_normal())
        self.rng = np.random.default_rng(noise_seed if noise_seed is not None else seed + 10 ** 6)
        self._drift = None
        self.schmitt = True

    # ---------------------------------------------------------------- truth
    def thresholds(self, vdd=None, age_years=0.0):
        p = self.p
        vdd = p.vdd_nom if vdd is None else vdd
        sh = p.kappa_h * vdd / p.vdd_nom + 1 - p.kappa_h
        sl = p.kappa_l * vdd / p.vdd_nom + 1 - p.kappa_l
        ag = (age_years / 10.0) ** p.age_n if age_years > 0 else 0.0
        return self.vih0 * sh - self.age_h * ag, self.vil0 * sl - self.age_l * ag

    def phases_ns(self, vdd=None, temp_c=25.0, c_farad=None, age_years=0.0):
        """Noise-free t_H, t_L (ns) per pin."""
        p = self.p
        vdd = p.vdd_nom if vdd is None else vdd
        c = p.c_farad if c_farad is None else c_farad
        tau = p.r_ohm * (c + self.cp) * 1e9
        if not self.schmitt:
            return self.d_h.copy(), self.d_l.copy()
        vih, vil = self.thresholds(vdd, age_years)
        u = temp_c ** 1.6 - 25.0 ** 1.6
        th = tau * np.log((vdd - vil) / (vdd - vih)) * (1 + self.a_h * u) + self.d_h
        tl = tau * np.log(vih / vil) * (1 + self.a_l * u) + self.d_l
        return th, tl

    # ---------------------------------------------------------------- measuring
    def _drift_rounds(self, R):
        """AR(1) drift per pin and phase, continuing between calls."""
        n = self.p.n_pins
        rho = math.exp(-1.0 / self.p.drift_len)
        s = self.sigma_d / math.sqrt(2)                 # per phase
        if self._drift is None:
            self._drift = s * self.rng.standard_normal((2, n))
        out = np.empty((R, 2, n))
        e = self.rng.standard_normal((R, 2, n)) * s * math.sqrt(1 - rho ** 2)
        x = self._drift
        for r in range(R):
            x = rho * x + e[r]
            out[r] = x
        self._drift = x
        return out

    def measure(self, rounds, vdd=None, temp_c=25.0, c_farad=None, age_years=0.0):
        """-> (t_high_ns, period_ns) arrays [rounds, N], quantised."""
        th, tl = self.phases_ns(vdd, temp_c, c_farad, age_years)
        n = self.p.n_pins
        if self.p.noise_df and self.p.noise_df > 2:
            df = self.p.noise_df
            w = self.rng.standard_t(df, (rounds, 2, n)) * math.sqrt((df - 2) / df) * (self.sigma_w / math.sqrt(2))
        else:
            w = self.rng.standard_normal((rounds, 2, n)) * (self.sigma_w / math.sqrt(2))
        d = self._drift_rounds(rounds)
        tick = self.p.tick_ns
        H = np.maximum(1, np.round((th + w[:, 0] + d[:, 0]) / tick)) * tick
        L = np.maximum(1, np.round((tl + w[:, 1] + d[:, 1]) / tick)) * tick
        return H, H + L

    def acquire(self, rounds, vdd=None, temp_c=25.0, c_farad=None, age_years=0.0, board=""):
        """Acquisition object compatible with every pufkit analysis."""
        p = self.p
        H, P = self.measure(rounds, vdd, temp_c, c_farad, age_years)
        meta = dict(platform=p.platform, board=board, tick_ps=int(p.tick_ns * 1000),
                    vdd=p.vdd_nom if vdd is None else vdd, temp_c=temp_c,
                    c_farad=p.c_farad if c_farad is None else c_farad, r_ohm=p.r_ohm,
                    age_years=age_years, schmitt="on" if self.schmitt else "off",
                    source="digital twin (SIMULATED)")
        return Acq(P, H, meta, f"{board}_V{meta['vdd']}_T{temp_c}_C{meta['c_farad']*1e9:g}n_y{age_years}")

    # ---------------------------------------------------------------- sums for keygen
    def sums(self, avg, **cond):
        H, P = self.measure(avg, **cond)
        return H.sum(0), (P - H).sum(0)


def fleet(params: TwinParams, m: int, seed0=1000):
    return [TwinDevice(params, seed0 + k) for k in range(m)]
