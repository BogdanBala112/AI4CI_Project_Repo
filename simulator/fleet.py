"""Virtual fleet: vehicles, fault injection, and the two output streams."""
from __future__ import annotations

import heapq
import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

import numpy as np

from common.schemas import OpsEvent, OpsEventType, TelemetryMessage
from .battery import Pack
from .profiles import synthetic_profile


@dataclass
class Fault:
    cell: int
    onset_s: int
    r0_multiplier: float
    ramp_s: int = 1800          # resistance grows gradually ("one cell ages faster")

    def multiplier(self, t: int) -> float:
        if t < self.onset_s:
            return 1.0
        frac = min((t - self.onset_s) / self.ramp_s, 1.0)
        return 1.0 + frac * (self.r0_multiplier - 1.0)


@dataclass
class Vehicle:
    vehicle_id: str
    pack: Pack
    current_profile: np.ndarray
    speed_profile: np.ndarray
    fault: Fault | None = None
    current_cap: float = 0.0     # 0.2 = current limited by 20 % (set by commands)
    seq: int = 0
    _last_current: float = 0.0

    def apply_command(self, command: str) -> None:
        """Entry point for the command webhook (Week 9). Keeps the contract in one place."""
        caps = {"LIMIT_CURRENT_20": 0.2, "LIMIT_CURRENT_30": 0.3}
        if command in caps:
            self.current_cap = caps[command]

    def step(self, t: int, dt: float, ambient_c: float) -> None:
        if self.fault:
            self.pack.r0_mult[self.fault.cell] = self.fault.multiplier(t)
        i = self.current_profile[t % len(self.current_profile)]
        if i > 0:
            i *= 1.0 - self.current_cap
        self.pack.step(i, dt, ambient_c)
        self._last_current = i

    def telemetry(self, ts: datetime) -> TelemetryMessage:
        msg = TelemetryMessage(
            vehicle_id=self.vehicle_id,
            seq=self.seq,
            timestamp=ts,
            pack_voltage=round(float(self.pack.cell_v.sum()), 3),
            pack_current=round(float(self._last_current), 2),
            cell_voltages=[round(float(v), 4) for v in self.pack.cell_v],
            temperature_probes=[round(float(x), 2) for x in self.pack.probe_temp],
            soc=round(float(self.pack.soc.mean()), 4),
        )
        self.seq += 1
        return msg


@dataclass(order=True)
class _Pending:
    deliver_at: float
    payload: str = field(compare=False)
    key: str = field(compare=False)


class Fleet:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.rng = np.random.default_rng(cfg["seed"])
        self.start = datetime.fromisoformat(cfg["simulation"]["start_time"].replace("Z", "+00:00")).astimezone(timezone.utc)
        self.ambient_c = cfg["battery_model"]["ambient_c"]
        duration = cfg["simulation"]["duration_s"]

        self.vehicles: list[Vehicle] = []
        for k in range(cfg["fleet"]["n_vehicles"]):
            current, speed = synthetic_profile(duration, self.rng)
            self.vehicles.append(Vehicle(f"EV-{k:03d}", Pack(cfg, self.rng), current, speed))

        f = cfg["faults"]
        if f["enabled"]:
            n_faulty = min(f["vehicles_with_fault"], len(self.vehicles))
            for idx in self.rng.choice(len(self.vehicles), size=n_faulty, replace=False):
                cell = int(self.rng.integers(cfg["fleet"]["n_cells"]))
                self.vehicles[idx].fault = Fault(cell, f["onset_s"], f["r0_multiplier"])

        self._ops_queue: list[_Pending] = []
        self._event_counter = 0

    def ground_truth(self) -> dict:
        """Which vehicle/cell is faulty — for evaluation only, never sent to the platform."""
        return {v.vehicle_id: {"cell": v.fault.cell, "onset_s": v.fault.onset_s}
                for v in self.vehicles if v.fault}

    def ts(self, t: float) -> datetime:
        return self.start + timedelta(seconds=t)

    # ---- ops stream -------------------------------------------------------
    def _schedule_event(self, t: int, vehicle: Vehicle, etype: OpsEventType, value: dict) -> None:
        oc = self.cfg["ops_stream"]
        self._event_counter += 1
        ev = OpsEvent(vehicle_id=vehicle.vehicle_id, event_id=f"ops-{self._event_counter:06d}",
                      timestamp=self.ts(t), event_type=etype, value=value)
        payload = ev.model_dump_json()
        lo, hi = oc["delay_s"]
        heapq.heappush(self._ops_queue, _Pending(t + self.rng.uniform(lo, hi), payload, vehicle.vehicle_id))
        if self.rng.random() < oc["duplicate_prob"]:
            heapq.heappush(self._ops_queue, _Pending(t + self.rng.uniform(lo, hi), payload, vehicle.vehicle_id))

    def _generate_ops(self, t: int) -> None:
        oc = self.cfg["ops_stream"]
        for v in self.vehicles:
            if t == 0:
                self._schedule_event(t, v, OpsEventType.ROUTE_ASSIGNED, {
                    "route_km": round(float(self.rng.uniform(20, 120)), 1),
                    "dispatch_priority": str(self.rng.choice(["LOW", "NORMAL", "HIGH"]))})
            if t % oc["weather_every_s"] == 0:
                self._schedule_event(t, v, OpsEventType.WEATHER_UPDATE, {"ambient_c": self.ambient_c})
            if t % oc["speed_every_s"] == 0:
                self._schedule_event(t, v, OpsEventType.SPEED_UPDATE,
                                     {"speed_kmh": round(float(v.speed_profile[t % len(v.speed_profile)]), 1)})

    # ---- main loop --------------------------------------------------------
    def run(self):
        """Yield (topic_key, vehicle_id, json_payload, sim_time_s) in delivery order."""
        sim = self.cfg["simulation"]
        dt = sim["internal_step_s"]
        topics = self.cfg["kafka"]
        for t in range(0, sim["duration_s"], dt):
            self._generate_ops(t)
            for v in self.vehicles:
                v.step(t, dt, self.ambient_c)
            if t % sim["telemetry_interval_s"] == 0:
                for v in self.vehicles:
                    yield topics["telemetry_topic"], v.vehicle_id, v.telemetry(self.ts(t)).model_dump_json(), t
            while self._ops_queue and self._ops_queue[0].deliver_at <= t:
                p = heapq.heappop(self._ops_queue)
                yield topics["ops_topic"], p.key, p.payload, t


def to_dict(payload: str) -> dict:
    return json.loads(payload)
