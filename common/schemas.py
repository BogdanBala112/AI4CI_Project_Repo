"""Message formats of the two Kafka streams (the contract between teams)."""
from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class TelemetryMessage(BaseModel):
    """Topic ev-telemetry-stream: one message per vehicle every 10 s."""

    vehicle_id: str
    seq: int = Field(ge=0, description="Per-vehicle message counter, used for de-duplication")
    timestamp: datetime = Field(description="Simulation time of the reading (UTC)")
    pack_voltage: float
    pack_current: float = Field(description="A, positive = discharge (driving), negative = charging/regen")
    cell_voltages: list[float]
    temperature_probes: list[float]
    soc: float = Field(ge=0.0, le=1.0)


class OpsEventType(str, Enum):
    CHARGING_START = "CHARGING_START"
    CHARGING_END = "CHARGING_END"
    ROUTE_ASSIGNED = "ROUTE_ASSIGNED"
    SPEED_UPDATE = "SPEED_UPDATE"
    WEATHER_UPDATE = "WEATHER_UPDATE"


class OpsEvent(BaseModel):
    """Topic ev-ops-stream: asynchronous events, may arrive late, out of order or twice."""

    vehicle_id: str
    event_id: str
    timestamp: datetime = Field(description="Simulation time when the event happened (UTC)")
    event_type: OpsEventType
    value: dict[str, Any]
    # Examples of value:
    #   ROUTE_ASSIGNED  {"route_km": 42.0, "dispatch_priority": "HIGH"}
    #   SPEED_UPDATE    {"speed_kmh": 52.0}
    #   WEATHER_UPDATE  {"ambient_c": 31.0}
    #   CHARGING_START  {"charger_kw": 60.0}
