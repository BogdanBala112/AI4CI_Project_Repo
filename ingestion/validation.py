"""Ingestion checks I1-I4 (see docs/milestone2-architecture.md, section 3.1).

Pure Python, no I/O, so it can be unit-tested without Kafka or databases.
I5 (alignment with the 30 s wait and late corrections) is the Week 9 task; see aligner.py.
"""
from __future__ import annotations

from collections import defaultdict, deque

from pydantic import ValidationError

from common.schemas import OpsEvent, TelemetryMessage


# I1: schema and types ------------------------------------------------------
def parse_telemetry(raw: dict) -> tuple[TelemetryMessage | None, str | None]:
    try:
        return TelemetryMessage.model_validate(raw), None
    except ValidationError as e:
        return None, str(e.errors()[:3])


def parse_ops(raw: dict) -> tuple[OpsEvent | None, str | None]:
    try:
        return OpsEvent.model_validate(raw), None
    except ValidationError as e:
        return None, str(e.errors()[:3])


# I2: physical ranges (flag, never drop) -------------------------------------
def range_flags(msg: TelemetryMessage, ranges: dict) -> list[str]:
    flags = []
    v_lo, v_hi = ranges["cell_voltage_v"]
    t_lo, t_hi = ranges["temperature_c"]
    i_lo, i_hi = ranges["pack_current_a"]
    for k, v in enumerate(msg.cell_voltages):
        if not v_lo <= v <= v_hi:
            flags.append(f"out_of_range:cell_{k}")
    for k, t in enumerate(msg.temperature_probes):
        if not t_lo <= t <= t_hi:
            flags.append(f"out_of_range:probe_{k}")
    if not i_lo <= msg.pack_current <= i_hi:
        flags.append("out_of_range:pack_current")
    return flags


# I3: duplicates ---------------------------------------------------------------
class Deduplicator:
    """Remembers the last N seq numbers per vehicle and the seen ops event ids."""

    def __init__(self, window: int = 1000):
        self._seq: dict[str, deque] = defaultdict(lambda: deque(maxlen=window))
        self._seq_set: dict[str, set] = defaultdict(set)
        self._events: set[str] = set()

    def is_duplicate_telemetry(self, vehicle_id: str, seq: int) -> bool:
        seen = self._seq_set[vehicle_id]
        if seq in seen:
            return True
        q = self._seq[vehicle_id]
        if len(q) == q.maxlen:
            seen.discard(q[0])
        q.append(seq)
        seen.add(seq)
        return False

    def is_duplicate_event(self, event_id: str) -> bool:
        if event_id in self._events:
            return True
        self._events.add(event_id)
        return False


# I4: stuck or missing probes ----------------------------------------------------
class StuckProbeDetector:
    """Flags a probe whose value has not changed for N readings while the current is high."""

    def __init__(self, n_samples: int, min_current_a: float):
        self.n = n_samples
        self.min_current = min_current_a
        self._history: dict[str, deque] = {}

    def check(self, msg: TelemetryMessage) -> list[str]:
        flags = []
        hist = self._history.setdefault(msg.vehicle_id, deque(maxlen=self.n))
        hist.append((abs(msg.pack_current), tuple(msg.temperature_probes)))
        for k, t in enumerate(msg.temperature_probes):
            if t != t:  # NaN
                flags.append(f"missing:probe_{k}")
        # A real probe must move when high current flows through the pack.
        if len(hist) == self.n and max(c for c, _ in hist) >= self.min_current:
            first = hist[0][1]
            for k in range(len(first)):
                if all(p[k] == first[k] for _, p in hist):
                    flags.append(f"stuck:probe_{k}")
        return flags
