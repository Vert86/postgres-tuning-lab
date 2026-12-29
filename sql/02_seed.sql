-- Synthetic data only. Fixed seed and fixed end date, so every run gets the same rows.
SET timezone = 'UTC';
SELECT setseed(0.42);

INSERT INTO devices
SELECT i, 'host-' || lpad(i::text, 4, '0'), 'site-' || (1 + i % 8)
FROM generate_series(1, 500) AS i;

-- 500 devices x 288 samples/day x 30 days = 4,320,000 rows
INSERT INTO readings (device_id, collected_at, cpu_pct, mem_pct)
SELECT d, t, (random() * 100)::real, (random() * 100)::real
FROM generate_series(timestamptz '2026-11-01', timestamptz '2026-11-30 23:55', interval '5 min') AS t,
     generate_series(1, 500) AS d
ORDER BY t, d;

-- 500,000 events over the same 30 days, about 1% still open
INSERT INTO events (device_id, severity, raised_at, cleared_at, message)
SELECT 1 + floor(random() * 500)::int,
       1 + floor(random() * 4)::int,
       ts,
       CASE WHEN random() < 0.01 THEN NULL ELSE ts + random() * interval '2 hours' END,
       'synthetic event ' || n
FROM (SELECT n, timestamptz '2026-11-01' + n * (interval '30 days' / 500000) AS ts
      FROM generate_series(0, 499999) AS n) AS s;

VACUUM (ANALYZE) devices;
VACUUM (ANALYZE) readings;
VACUUM (ANALYZE) events;
