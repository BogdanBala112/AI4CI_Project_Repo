from datetime import datetime, timedelta, timezone

from common.config import load_config
from common.schemas import OpsEvent, TelemetryMessage
from ingestion.aligner import Aligner
from ingestion.validation import Deduplicator, StuckProbeDetector, parse_telemetry, range_flags

T0 = datetime(2026, 12, 1, 8, 0, tzinfo=timezone.utc)


def _msg(seq=0, current=50.0, probes=None, volts=None):
    return TelemetryMessage(vehicle_id="EV-000", seq=seq, timestamp=T0 + timedelta(seconds=10 * seq),
                            pack_voltage=380.0, pack_current=current,
                            cell_voltages=volts or [3.9] * 4, temperature_probes=probes or [25.0, 25.0], soc=0.8)


def test_bad_schema_rejected():
    msg, err = parse_telemetry({"vehicle_id": "EV-000", "seq": "abc"})
    assert msg is None and err


def test_out_of_range_is_flagged_not_dropped():
    flags = range_flags(_msg(volts=[3.9, 1.0, 3.9, 3.9]), load_config()["ingestion"]["ranges"])
    assert flags == ["out_of_range:cell_1"]


def test_duplicates_removed():
    d = Deduplicator()
    assert not d.is_duplicate_telemetry("EV-000", 5)
    assert d.is_duplicate_telemetry("EV-000", 5)
    assert not d.is_duplicate_event("ops-1")
    assert d.is_duplicate_event("ops-1")


def test_frozen_probe_flagged_under_high_current():
    det = StuckProbeDetector(n_samples=5, min_current_a=100)
    flags = []
    for k in range(5):
        flags = det.check(_msg(seq=k, current=200, probes=[25.0, 25.0 + k]))
    assert flags == ["stuck:probe_0"]


def test_aligner_ignores_older_out_of_order_event():
    a = Aligner()
    a.add_event(OpsEvent(vehicle_id="EV-000", event_id="e2", timestamp=T0 + timedelta(seconds=60),
                         event_type="WEATHER_UPDATE", value={"ambient_c": 30.0}))
    a.add_event(OpsEvent(vehicle_id="EV-000", event_id="e1", timestamp=T0,
                         event_type="WEATHER_UPDATE", value={"ambient_c": 10.0}))
    assert a.context_for("EV-000", T0 + timedelta(seconds=120)) == {"ambient_c": 30.0}
