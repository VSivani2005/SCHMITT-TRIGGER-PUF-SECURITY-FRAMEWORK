"""Acquisition files (.npz).

Stored exactly as measured (integer ticks, -1 = timeout) plus metadata:
  platform ("fpga"/"mcu"), board, tick_ps, vdd (V), temp_c (logged or
  set-point), die_temp_c (read from the chip), c_farad, r_ohm, schmitt,
  rounds, label, ...
load() returns periods and t_high in NANOSECONDS (NaN = timeout).
Files written by the v2 tool (no tick_ps) are read as 10 ns FPGA data.
"""
import json
import time

import numpy as np


def save(path, periods_ticks, meta, t_high_ticks=None):
    meta = dict(meta)
    meta.setdefault("saved_at", time.strftime("%Y-%m-%dT%H:%M:%S"))
    meta.setdefault("tick_ps", 10000)
    arr = {"periods": np.asarray(periods_ticks, dtype=np.int32),
           "meta": np.array(json.dumps(meta))}
    if t_high_ticks is not None:
        arr["t_high"] = np.asarray(t_high_ticks, dtype=np.int32)
    np.savez_compressed(path, **arr)


class Acq:
    """One acquisition: .periods / .t_high in ns [rounds, N], .meta dict."""

    def __init__(self, periods, t_high, meta, path=""):
        self.periods, self.t_high, self.meta, self.path = periods, t_high, meta, path

    @property
    def n(self):
        return self.periods.shape[1]

    @property
    def t_low(self):
        return None if self.t_high is None else self.periods - self.t_high

    def mean(self, what="P"):
        a = {"P": self.periods, "tH": self.t_high, "tL": self.t_low}[what]
        if a is None:
            raise ValueError(f"{self.path}: no t_high data; acquire with --hl")
        return np.nanmean(a, axis=0)

    def get(self, key, default=None):
        return self.meta.get(key, default)

    def __repr__(self):
        m = self.meta
        return (f"Acq({self.path}: {self.periods.shape[0]}x{self.n}, {m.get('platform')}, "
                f"board={m.get('board')}, VDD={m.get('vdd')}, T={m.get('temp_c')}, "
                f"C={m.get('c_farad')})")


def load(path):
    z = np.load(path, allow_pickle=False)
    meta = json.loads(str(z["meta"]))
    tick_ns = meta.get("tick_ps", 10000) / 1000.0
    meta.setdefault("tick_ps", 10000)
    meta.setdefault("platform", "fpga")

    def conv(a):
        a = a.astype(float)
        a[a < 0] = np.nan
        return a * tick_ns

    th = conv(z["t_high"]) if "t_high" in z.files else None
    return Acq(conv(z["periods"]), th, meta, path)


def load_many(paths):
    return [load(p) for p in paths]
