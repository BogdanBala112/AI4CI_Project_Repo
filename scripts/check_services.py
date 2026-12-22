"""Check that Kafka, InfluxDB and PostgreSQL are reachable.

  python scripts/check_services.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from common.config import env, load_env  # noqa: E402

load_env()
ok = True


def report(name, fn):
    global ok
    try:
        detail = fn()
        print(f"  OK    {name} {detail or ''}")
    except Exception as e:  # noqa: BLE001
        ok = False
        print(f"  FAIL  {name}: {e}")


def kafka():
    from confluent_kafka.admin import AdminClient
    topics = AdminClient({"bootstrap.servers": env("KAFKA_BOOTSTRAP")}).list_topics(timeout=5).topics
    return f"topics: {sorted(t for t in topics if not t.startswith('__'))}"


def influx():
    from influxdb_client import InfluxDBClient
    with InfluxDBClient(url=env("INFLUX_URL"), token=env("INFLUX_TOKEN"), org=env("INFLUX_ORG")) as c:
        if not c.ping():
            raise RuntimeError("ping failed")


def postgres():
    import psycopg
    with psycopg.connect(host=env("POSTGRES_HOST"), port=env("POSTGRES_PORT"), user=env("POSTGRES_USER"),
                         password=env("POSTGRES_PASSWORD"), dbname=env("POSTGRES_DB")) as conn:
        rows = conn.execute("SELECT table_name FROM information_schema.tables WHERE table_schema='public'").fetchall()
        return f"tables: {sorted(r[0] for r in rows)}"


print("Checking services…")
report("Kafka", kafka)
report("InfluxDB", influx)
report("PostgreSQL", postgres)
sys.exit(0 if ok else 1)
