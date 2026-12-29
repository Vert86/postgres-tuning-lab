DROP TABLE IF EXISTS events, readings, devices CASCADE;

CREATE TABLE devices (
    device_id  int PRIMARY KEY,
    hostname   text NOT NULL,
    site       text NOT NULL
);

-- One row per device every 5 minutes: append-only, arrives in time order.
CREATE TABLE readings (
    reading_id   bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    device_id    int NOT NULL REFERENCES devices,
    collected_at timestamptz NOT NULL,
    cpu_pct      real NOT NULL,
    mem_pct      real NOT NULL
);

CREATE TABLE events (
    event_id    bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    device_id   int NOT NULL REFERENCES devices,
    severity    smallint NOT NULL,          -- 1 info ... 4 critical
    raised_at   timestamptz NOT NULL,
    cleared_at  timestamptz,                -- NULL = still open
    message     text NOT NULL
);
