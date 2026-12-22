"""Write validated data to InfluxDB (telemetry) and PostgreSQL (ops events)."""
from __future__ import annotations

import json

from common.config import env
from common.schemas import OpsEvent, TelemetryMessage


class InfluxWriter:
    """One wide point per telemetry message: measurement 'telemetry', tag vehicle_id.

    Fields: pack_current, pack_voltage, soc, v_00..v_NN (cell voltages),
    t_00..t_MM (probe temperatures), flags (comma-separated), plus the aligned
    context (ambient_c, speed_kmh, dispatch_priority) when known.
    """

    def __init__(self):
        from influxdb_client import InfluxDBClient
        from influxdb_client.client.write_api import WriteOptions

        self.client = InfluxDBClient(url=env("INFLUX_URL"), token=env("INFLUX_TOKEN"), org=env("INFLUX_ORG"))
        self.bucket = env("INFLUX_BUCKET")
        self.write_api = self.client.write_api(write_options=WriteOptions(batch_size=500, flush_interval=1000))

    def write(self, msg: TelemetryMessage, flags: list[str], context: dict) -> None:
        from influxdb_client import Point

        p = (Point("telemetry").tag("vehicle_id", msg.vehicle_id).time(msg.timestamp)
             .field("seq", msg.seq).field("pack_current", msg.pack_current)
             .field("pack_voltage", msg.pack_voltage).field("soc", msg.soc)
             .field("flags", ",".join(flags)))
        for k, v in enumerate(msg.cell_voltages):
            p = p.field(f"v_{k:02d}", v)
        for k, t in enumerate(msg.temperature_probes):
            p = p.field(f"t_{k:02d}", t)
        for name, value in context.items():
            p = p.field(name, value)
        self.write_api.write(bucket=self.bucket, record=p)

    def close(self) -> None:
        self.write_api.close()
        self.client.close()


class PostgresWriter:
    def __init__(self):
        import psycopg

        self.conn = psycopg.connect(
            host=env("POSTGRES_HOST"), port=env("POSTGRES_PORT"), user=env("POSTGRES_USER"),
            password=env("POSTGRES_PASSWORD"), dbname=env("POSTGRES_DB"), autocommit=True)

    def write_ops(self, ev: OpsEvent, late: bool = False) -> None:
        self.conn.execute(
            """INSERT INTO ops_events (event_id, vehicle_id, event_type, event_time, value, late)
               VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT (event_id) DO NOTHING""",
            (ev.event_id, ev.vehicle_id, ev.event_type.value, ev.timestamp, json.dumps(ev.value), late))

    def close(self) -> None:
        self.conn.close()
