import json

import numpy as np

from common.config import load_config
from common.schemas import OpsEvent, TelemetryMessage
from simulator.fleet import Fleet


def _cfg(**overrides):
    cfg = load_config()
    cfg["simulation"]["duration_s"] = 1800
    cfg["simulation"]["speed_factor"] = 0
    cfg.update(overrides)
    return cfg


def test_same_seed_same_output():
    a = [p for _, _, p, _ in Fleet(_cfg()).run()]
    b = [p for _, _, p, _ in Fleet(_cfg()).run()]
    assert a == b


def test_messages_match_schemas():
    cfg = _cfg()
    for topic, _, payload, _ in Fleet(cfg).run():
        data = json.loads(payload)
        if topic == cfg["kafka"]["telemetry_topic"]:
            TelemetryMessage.model_validate(data)
        else:
            OpsEvent.model_validate(data)


def test_weak_cell_runs_hotter_and_sags_more():
    fleet = Fleet(_cfg())
    for _ in fleet.run():
        pass
    v = next(v for v in fleet.vehicles if v.fault)
    c = v.fault.cell
    healthy = np.delete(v.pack.temp, c)
    assert v.pack.temp[c] > healthy.max()
    assert v.pack.r0[c] > 1.5 * np.median(v.pack.r0)


def test_current_cap_reduces_heat():
    hot, capped = Fleet(_cfg()), Fleet(_cfg())
    for veh in capped.vehicles:
        veh.apply_command("LIMIT_CURRENT_30")
    for _ in hot.run():
        pass
    for _ in capped.run():
        pass
    assert capped.vehicles[0].pack.temp.max() < hot.vehicles[0].pack.temp.max()
