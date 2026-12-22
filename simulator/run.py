"""Run the fleet simulator.

  python -m simulator.run --dry-run --max-messages 5   # print to the terminal, no Kafka needed
  python -m simulator.run                              # publish to Kafka (docker compose up first)
"""
from __future__ import annotations

import argparse
import json
import time

from common.config import load_config, load_env
from .fleet import Fleet


def main() -> None:
    ap = argparse.ArgumentParser(description="EV fleet simulator")
    ap.add_argument("--config", default=None, help="path to config.yaml")
    ap.add_argument("--dry-run", action="store_true", help="print messages instead of sending to Kafka")
    ap.add_argument("--max-messages", type=int, default=0, help="stop after N messages (0 = run to the end)")
    args = ap.parse_args()

    cfg = load_config(args.config)
    load_env()
    fleet = Fleet(cfg)
    print(f"[sim] {len(fleet.vehicles)} vehicles, seed {cfg['seed']}, faults (ground truth): {fleet.ground_truth()}")

    producer = None
    if not args.dry_run:
        from common.kafka_io import make_producer, send
        producer = make_producer()

    speed = cfg["simulation"]["speed_factor"]
    wall_start = time.monotonic()
    count = {"telemetry": 0, "ops": 0}
    try:
        for topic, key, payload, t in fleet.run():
            if speed:  # pace simulated time against the wall clock
                lag = t / speed - (time.monotonic() - wall_start)
                if lag > 0:
                    time.sleep(lag)
            if args.dry_run:
                short = json.loads(payload)
                if "cell_voltages" in short:
                    short["cell_voltages"] = short["cell_voltages"][:4] + ["..."]
                print(topic, json.dumps(short))
            else:
                send(producer, topic, key, payload)
            count["telemetry" if topic == cfg["kafka"]["telemetry_topic"] else "ops"] += 1
            if args.max_messages and sum(count.values()) >= args.max_messages:
                break
    except KeyboardInterrupt:
        pass
    finally:
        if producer is not None:
            producer.flush(10)
    print(f"[sim] sent {count['telemetry']} telemetry and {count['ops']} ops messages")


if __name__ == "__main__":
    main()
