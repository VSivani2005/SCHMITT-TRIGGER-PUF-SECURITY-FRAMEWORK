"""VirtualDevice -- a physics model with PLANTED ground truth.

Purpose: (1) dry-run every command and analysis without hardware, and
(2) TEST the analyses: each novelty pipeline must recover the parameters
planted here (threshold correlation, ratiometricity, loop delay, C_p,
spatial offsets). Every number it produces is SYNTHETIC -- never report it
as a measurement.

Model per pin i (Eq. 2-5 of Grossi et al. plus the effects the paper ignores):
  V_iH(V,T) = V_iH0 * (kappa*V/3.3 + 1 - kappa) + kH_i*(T-25)
  V_iL(V,T) = V_iL0 * (kappa*V/3.3 + 1 - kappa) + kL_i*(T-25)
     kappa = 1: thresholds proportional to VDD (ratiometric), 0: fixed
  tau      = R*(C + C_p)                     C_p = node parasitics (pins+wiring)
  t_H,i    = tau*ln((V-V_iL)/(V-V_iH)) + dH_i      dH, dL = loop delays
  t_L,i    = tau*ln(V_iH/V_iL)          + dL_i
  each phase gets Gaussian jitter, then is quantised to the platform tick.
  (V_iH0, V_iL0) mismatch has correlation rho_hl; each physical pin group
  (header / GPIO bank) gets a small common offset (spatial effect).
Schmitt disabled (MCU ablation): V_iH = V_iL -> t = loop delay + jitter.
"""
import math

import numpy as np

from . import groups_for


class Silicon:
    """Ground truth of one physical device (fixed by its seed)."""

    def __init__(self, seed, n, platform, rho_hl=0.3, kappa=0.7, sigma_v=0.010,
                 bank_sigma_v=0.004, cp=150e-12, r_ohm=22e3):
        rng = np.random.default_rng(seed)
        z = rng.standard_normal((2, n))
        zl = rho_hl * z[0] + math.sqrt(1 - rho_hl ** 2) * z[1]
        groups = groups_for(platform, n)
        bank = {g: rng.normal(0, bank_sigma_v, 2) for g in sorted(set(groups))}
        off = np.array([bank[g] for g in groups])          # [n, 2]
        self.vih0 = 1.70 + sigma_v * z[0] + off[:, 0]
        self.vil0 = 1.50 + sigma_v * zl + off[:, 1]
        # temperature coefficients: common part + small per-pin spread, sized so
        # that ~5 % of pairs flip on average over 5-65 C with all pairs kept
        # (the base paper's 95.19 % reliability for 100 % of pairs)
        kc = rng.normal(0, 1, n)
        self.kH = -1.2e-3 + 0.05e-3 * kc + 0.02e-3 * rng.normal(0, 1, n)   # V/K
        self.kL = -1.1e-3 + 0.05e-3 * kc + 0.02e-3 * rng.normal(0, 1, n)
        base_d = 12.0 if platform == "fpga" else 30.0      # ns
        self.dH = rng.normal(base_d, 1.5, n)
        self.dL = rng.normal(base_d, 1.5, n)
        self.kappa = kappa
        self.rho_hl = rho_hl
        self.cp = cp * (1 + rng.normal(0, 0.05))
        self.r = r_ohm * (1 + rng.normal(0, 0.005))
        self.n = n

    def thresholds(self, vdd, temp_c):
        s = self.kappa * vdd / 3.3 + (1 - self.kappa)
        return (self.vih0 * s + self.kH * (temp_c - 25),
                self.vil0 * s + self.kL * (temp_c - 25))

    def phases_ns(self, vdd, temp_c, c_farad, schmitt=True):
        tau = self.r * (c_farad + self.cp) * 1e9
        vih, vil = self.thresholds(vdd, temp_c)
        if not schmitt:
            return self.dH.copy(), self.dL.copy()
        th = tau * np.log((vdd - vil) / (vdd - vih)) + self.dH
        tl = tau * np.log(vih / vil) + self.dL
        return th, tl


class VirtualDevice:
    """Same API as device.PufDevice."""

    def __init__(self, seed=1, platform="fpga", n_pins=None, vdd=3.3, temp_c=25.0,
                 c_farad=1e-9, jitter_ns=8.0, unwired=(), noise_seed=None, **silicon_kw):
        self.platform = platform
        self.n_pins = n_pins or (30 if platform == "fpga" else 24)
        self.fw = 0x03 if platform == "fpga" else 0x83
        self.tick_ps = 10000 if platform == "fpga" else 8000
        self.si = Silicon(seed, self.n_pins, platform, **silicon_kw)
        self.vdd, self.ambient_c, self.c_farad = vdd, temp_c, c_farad
        self.jitter, self.unwired, self.schmitt = jitter_ns, set(unwired), True
        self.rng = np.random.default_rng(noise_seed)
        self.helper = None

    # ------------------------------------------------------------ internals
    def _one(self, pin):
        if pin >= self.n_pins or pin in self.unwired:
            return None, None
        th, tl = self.si.phases_ns(self.vdd, self.ambient_c, self.c_farad, self.schmitt)
        tick = self.tick_ps / 1000.0
        a = max(1, round((th[pin] + self.jitter * self.rng.standard_normal()) / tick))
        b = max(1, round((tl[pin] + self.jitter * self.rng.standard_normal()) / tick))
        return a, a + b

    # ------------------------------------------------------------ API
    def close(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass

    def ping(self):
        return self.n_pins, self.fw

    def measure(self, pin):
        return self._one(pin)[1]

    def measure_hl(self, pin):
        return self._one(pin)

    def sweep(self):
        return [self._one(p)[1] for p in range(self.n_pins)]

    def sweep_hl(self):
        r = [self._one(p) for p in range(self.n_pins)]
        return [a for a, _ in r], [b for _, b in r]

    def conntest(self):
        hi = sum(1 << p for p in range(self.n_pins) if p not in self.unwired)
        return hi, 0

    def temp_c(self, vdd=3.3):
        return self.ambient_c + 3.0        # die runs a little above ambient

    def set_schmitt(self, enable):
        self.schmitt = bool(enable)

    def load_helper(self, blob):
        self.helper = bytes(blob)

    def keygen(self, avg=64):
        from . import keygen as K
        sh = np.zeros(self.n_pins)
        sl = np.zeros(self.n_pins)
        for _ in range(avg):
            th, p = self.sweep_hl()
            sh += np.array(th, float)
            sl += np.array(p, float) - np.array(th, float)
        st, key, nerr = K.reconstruct(self.helper, sh, sl)
        fp = K.fingerprint(key) if (st == 0 and key is not None) else bytes(8)
        return st, fp, nerr, 0

    def last_compute_us(self):
        return 0
