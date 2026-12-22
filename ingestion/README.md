# Ingestion

Consumes `ev-telemetry-stream` and `ev-ops-stream`, applies checks I1–I5 and writes to the databases.

## What works (v0)
* I1 schema check, I2 range flags, I3 de-duplication, I4 stuck/missing probe flags (`validation.py`, unit-tested).
* Basic I5: latest known context per vehicle, out-of-order older events ignored (`aligner.py`).
* Telemetry → InfluxDB, measurement `telemetry`, one wide point per message: `v_00..v_95`, `t_00..t_11`, `pack_current`, `soc`, `flags`, plus context fields.
* Ops events → PostgreSQL `ops_events` (duplicates rejected by the primary key).

## Next tasks (plan, Week 9)
1. Full I5: hold each window up to `alignment_wait_s` (30 s); mark later events `late=true` and correct the stored context.
2. Track counts of rejected/flagged/late records (needed for the "lost data" stress test).
3. Measure end-to-end latency (simulator emit → stored).
