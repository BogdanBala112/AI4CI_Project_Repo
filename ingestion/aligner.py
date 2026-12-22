"""Check I5: align ops events with telemetry, per vehicle.

v0: keeps the latest known context per vehicle (by event time) and attaches it to
each telemetry reading whose timestamp is at or after the event.

TODO (Week 9): wait up to `alignment_wait_s` before releasing a window, mark
events that arrive later as `late`, and correct the stored context for that period.
"""
from __future__ import annotations

from datetime import datetime

from common.schemas import OpsEvent, OpsEventType

_CONTEXT_FIELDS = {
    OpsEventType.WEATHER_UPDATE: ("ambient_c",),
    OpsEventType.SPEED_UPDATE: ("speed_kmh",),
    OpsEventType.ROUTE_ASSIGNED: ("dispatch_priority", "route_km"),
}


class Aligner:
    def __init__(self):
        # vehicle_id -> field -> (event_time, value)
        self._ctx: dict[str, dict[str, tuple[datetime, object]]] = {}
        self._charging: dict[str, tuple[datetime, bool]] = {}

    def add_event(self, ev: OpsEvent) -> None:
        ctx = self._ctx.setdefault(ev.vehicle_id, {})
        for name in _CONTEXT_FIELDS.get(ev.event_type, ()):
            if name in ev.value:
                prev = ctx.get(name)
                if prev is None or ev.timestamp >= prev[0]:   # ignore older out-of-order events
                    ctx[name] = (ev.timestamp, ev.value[name])
        if ev.event_type in (OpsEventType.CHARGING_START, OpsEventType.CHARGING_END):
            prev = self._charging.get(ev.vehicle_id)
            if prev is None or ev.timestamp >= prev[0]:
                self._charging[ev.vehicle_id] = (ev.timestamp, ev.event_type == OpsEventType.CHARGING_START)

    def context_for(self, vehicle_id: str, ts: datetime) -> dict:
        out = {name: value for name, (t, value) in self._ctx.get(vehicle_id, {}).items() if t <= ts}
        ch = self._charging.get(vehicle_id)
        if ch and ch[0] <= ts:
            out["charging"] = ch[1]
        return out
