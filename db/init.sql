-- PostgreSQL schema, created automatically on the first `docker compose up`.
-- To re-run after changes: docker compose down -v && docker compose up -d

-- Operations & environment events (from ev-ops-stream), after ingestion.
CREATE TABLE IF NOT EXISTS ops_events (
    event_id      TEXT PRIMARY KEY,            -- duplicates are rejected by the key
    vehicle_id    TEXT        NOT NULL,
    event_type    TEXT        NOT NULL,        -- CHARGING_START, CHARGING_END, ROUTE_ASSIGNED, SPEED_UPDATE, WEATHER_UPDATE
    event_time    TIMESTAMPTZ NOT NULL,        -- when it happened in the simulation
    received_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    value         JSONB       NOT NULL,
    late          BOOLEAN     NOT NULL DEFAULT FALSE  -- arrived after the alignment window
);
CREATE INDEX IF NOT EXISTS ops_events_vehicle_time ON ops_events (vehicle_id, event_time);

-- One row per high-risk incident (opened by the router).
CREATE TABLE IF NOT EXISTS incidents (
    incident_id   TEXT PRIMARY KEY,            -- e.g. INC-0193
    vehicle_id    TEXT        NOT NULL,
    cell_id       INTEGER,
    opened_at     TIMESTAMPTZ NOT NULL,
    closed_at     TIMESTAMPTZ,
    anomaly_score DOUBLE PRECISION,
    forecast_c    DOUBLE PRECISION,
    final_action  TEXT,                        -- LIMIT_CURRENT_20, LIMIT_CURRENT_30, RESCHEDULE_CHARGING, OPEN_MAINTENANCE_TICKET
    decided_by    TEXT,                        -- 'agent' or 'safety_rules'
    outcome       JSONB                        -- peak temperature, route completed, shutdown yes/no
);

-- Every step of a decision: tool calls, validation checks, commands.
CREATE TABLE IF NOT EXISTS audit_log (
    id            BIGSERIAL PRIMARY KEY,
    incident_id   TEXT REFERENCES incidents (incident_id),
    ts            TIMESTAMPTZ NOT NULL DEFAULT now(),
    step          TEXT        NOT NULL,        -- 'tool_call', 'check', 'command', 'fallback', 'ack'
    name          TEXT        NOT NULL,        -- tool name, check id (A1..A5) or command
    details       JSONB       NOT NULL DEFAULT '{}'::jsonb
);
CREATE INDEX IF NOT EXISTS audit_log_incident ON audit_log (incident_id, ts);
