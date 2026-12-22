"""Driving current profiles.

v0 generates synthetic profiles (cruise, hard acceleration, regen, idle).
Week 8: replace or mix in real profiles extracted from the Changan dataset.
"""
from __future__ import annotations

import numpy as np

# state: (current range A, duration range s, speed range km/h)
_STATES = {
    "idle":   ((0.0, 5.0),     (20, 90),  (0, 0)),
    "cruise": ((40.0, 90.0),   (60, 300), (40, 80)),
    "accel":  ((200.0, 320.0), (5, 15),   (20, 60)),
    "regen":  ((-100.0, -40.0), (5, 20),  (20, 60)),
}
_NEXT = {
    "idle":   (["cruise", "accel"], [0.6, 0.4]),
    "cruise": (["accel", "regen", "idle", "cruise"], [0.35, 0.3, 0.1, 0.25]),
    "accel":  (["cruise", "regen"], [0.8, 0.2]),
    "regen":  (["idle", "cruise", "accel"], [0.3, 0.5, 0.2]),
}


def synthetic_profile(duration_s: int, rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray]:
    """Return (current_a, speed_kmh), one value per simulated second."""
    current = np.zeros(duration_s)
    speed = np.zeros(duration_s)
    t, state = 0, "idle"
    while t < duration_s:
        (i_lo, i_hi), (d_lo, d_hi), (s_lo, s_hi) = _STATES[state]
        d = int(rng.integers(d_lo, d_hi + 1))
        current[t:t + d] = rng.uniform(i_lo, i_hi)
        speed[t:t + d] = rng.uniform(s_lo, s_hi) if s_hi else 0.0
        t += d
        names, probs = _NEXT[state]
        state = str(rng.choice(names, p=probs))
    return current, speed
