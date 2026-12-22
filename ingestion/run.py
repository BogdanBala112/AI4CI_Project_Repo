"""Ingestion service v0: Kafka -> checks I1-I4 (+ basic I5) -> InfluxDB / PostgreSQL.

  python -m ingestion.run                    # needs docker compose up and a running simulator
  python -m ingestion.run --from-beginning   # re-read everything already in Kafka
"""
from __future__ import annotations

import argparse
from collections import Counter

from common.config import load_config, load_env
from common.kafka_io import consume
from .aligner import Aligner
from .validation import Deduplicator, StuckProbeDetector, parse_ops, parse_telemetry, range_flags


def main() -> None:
    ap = argparse.ArgumentParser(description="EV fleet ingestion service")
    ap.add_argument("--config", default=None)
    ap.add_argument("--from-beginning", action="store_true")
    args = ap.parse_args()

    cfg = load_config(args.config)
    load_env()
    from .writers import InfluxWriter, PostgresWriter
    influx, pg = InfluxWriter(), PostgresWriter()

    icfg, topics = cfg["ingestion"], cfg["kafka"]
    dedup = Deduplicator()
    stuck = StuckProbeDetector(icfg["stuck_probe_samples"], icfg["stuck_probe_min_current_a"])
    aligner = Aligner()
    stats = Counter()

    print("[ingestion] listening… (Ctrl+C to stop)")
    try:
        for topic, raw in consume([topics["telemetry_topic"], topics["ops_topic"]],
                                  group_id="ingestion", from_beginning=args.from_beginning):
            if topic == topics["telemetry_topic"]:
                msg, err = parse_telemetry(raw)
                if err:
                    stats["telemetry_rejected"] += 1
                    continue
                if dedup.is_duplicate_telemetry(msg.vehicle_id, msg.seq):
                    stats["telemetry_duplicate"] += 1
                    continue
                flags = range_flags(msg, icfg["ranges"]) + stuck.check(msg)
                influx.write(msg, flags, aligner.context_for(msg.vehicle_id, msg.timestamp))
                stats["telemetry_ok"] += 1
                stats["flagged"] += bool(flags)
            else:
                ev, err = parse_ops(raw)
                if err:
                    stats["ops_rejected"] += 1
                    continue
                if dedup.is_duplicate_event(ev.event_id):
                    stats["ops_duplicate"] += 1
                    continue
                aligner.add_event(ev)
                pg.write_ops(ev)
                stats["ops_ok"] += 1
            if sum(stats.values()) % 500 == 0:
                print(f"[ingestion] {dict(stats)}")
    except KeyboardInterrupt:
        pass
    finally:
        influx.close()
        pg.close()
        print(f"[ingestion] final: {dict(stats)}")


if __name__ == "__main__":
    main()
