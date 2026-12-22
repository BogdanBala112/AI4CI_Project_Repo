"""Per-cell battery model: 1RC equivalent circuit + lumped thermal node.

v0 uses placeholder parameters from config.yaml. The Oxford calibration (Week 8)
replaces the OCV table and R0/R1/C1 values; the interface stays the same.
"""
from __future__ import annotations

import numpy as np

# Placeholder OCV-SOC curve (typical NMC shape). Replace with the fitted Oxford curve.
_SOC_POINTS = np.linspace(0.0, 1.0, 11)
_OCV_POINTS = np.array([3.00, 3.45, 3.55, 3.62, 3.68, 3.74, 3.82, 3.90, 3.98, 4.08, 4.18])


def ocv(soc: np.ndarray) -> np.ndarray:
    return np.interp(soc, _SOC_POINTS, _OCV_POINTS)


class Pack:
    """n_cells in series. All state arrays have one entry per cell."""

    def __init__(self, cfg: dict, rng: np.random.Generator):
        fleet, bm = cfg["fleet"], cfg["battery_model"]
        n = fleet["n_cells"]
        self.n_cells = n
        self.n_probes = fleet["n_temp_probes"]
        if n % self.n_probes:
            raise ValueError("n_cells must be divisible by n_temp_probes")
        self.capacity_as = fleet["capacity_ah"] * 3600.0
        self.r0_base = rng.normal(bm["r0_mohm_mean"], bm["r0_mohm_std"], n).clip(min=0.5) / 1000.0
        self.r0_mult = np.ones(n)                   # fault injection changes this
        self.r1 = bm["r1_mohm"] / 1000.0
        self.c1 = bm["c1_f"]
        self.m_th = bm["thermal_mass_j_per_k"]
        self.h = bm["cooling_w_per_k"]

        self.soc = np.full(n, fleet["initial_soc"]) + rng.normal(0, 0.003, n)
        self.v_rc = np.zeros(n)
        self.temp = np.full(n, bm["ambient_c"])
        self.probe_temp = np.full(self.n_probes, bm["ambient_c"])
        self.cell_v = ocv(self.soc)

    @property
    def r0(self) -> np.ndarray:
        return self.r0_base * self.r0_mult

    def step(self, current_a: float, dt: float, ambient_c: float) -> None:
        """Advance the pack by dt seconds. current_a > 0 = discharge."""
        i = current_a
        tau = self.r1 * self.c1
        self.v_rc += dt * (i / self.c1 - self.v_rc / tau)
        self.cell_v = ocv(self.soc) - i * self.r0 - self.v_rc
        heat_w = i * i * self.r0 + i * self.v_rc
        self.temp += dt * (heat_w - self.h * (self.temp - ambient_c)) / self.m_th
        self.soc = np.clip(self.soc - i * dt / self.capacity_as, 0.0, 1.0)
        # Surface probes: mean of their cell group, with a 60 s sensor lag.
        group_mean = self.temp.reshape(self.n_probes, -1).mean(axis=1)
        self.probe_temp += (group_mean - self.probe_temp) * min(dt / 60.0, 1.0)
