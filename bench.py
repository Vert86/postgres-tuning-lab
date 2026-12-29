#!/usr/bin/env python3
"""Build the lab data, run each query before and after its fix, and record the numbers.

Usage:  createdb tuning_lab
        python3 bench.py                 # uses PGDATABASE, or tuning_lab
Needs:  psql on PATH. Python standard library only.
WARNING: drops and recreates the tables devices, readings and events.
"""
import json
import os
import statistics
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ENV = {**os.environ, "PGDATABASE": os.environ.get("PGDATABASE", "tuning_lab")}
RUNS = 5


def psql(sql):
    cmd = ["psql", "-X", "-q", "-A", "-t", "-v", "ON_ERROR_STOP=1", "-f", "-"]
    out = subprocess.run(cmd, input="SET timezone = 'UTC';\n" + sql, text=True,
                         capture_output=True, env=ENV)
    if out.returncode:
        raise SystemExit(out.stderr)
    return out.stdout.strip()


NO_INDEX = "SET enable_indexscan = off; SET enable_indexonlyscan = off; SET enable_bitmapscan = off;\n"


def measure(name, query, settings=""):
    """Median execution time over RUNS, after one warm-up run."""
    psql(f"{settings}EXPLAIN ANALYZE {query}")
    times, buffers = [], 0
    for _ in range(RUNS):
        plan = json.loads(psql(f"{settings}EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) {query}"))[0]
        times.append(plan["Execution Time"])
        buffers = plan["Plan"]["Shared Hit Blocks"] + plan["Plan"]["Shared Read Blocks"]
    text = psql(f"{settings}EXPLAIN (ANALYZE, BUFFERS) {query}")
    (ROOT / "results" / "plans" / f"{name}.txt").write_text(text + "\n")
    return statistics.median(times), buffers


def same_rows(a, b):
    """A faster query is only a fix if it returns the same answer."""
    diff = psql(
        f"WITH a AS MATERIALIZED (SELECT * FROM ({a}) q), b AS MATERIALIZED (SELECT * FROM ({b}) q) "
        "SELECT (SELECT count(*) FROM (TABLE a EXCEPT ALL TABLE b) m) "
        "+ (SELECT count(*) FROM (TABLE b EXCEPT ALL TABLE a) n)")
    if diff != "0":
        raise SystemExit(f"rewrite changed the result: {diff} rows differ")


def size(index):
    return psql(f"SELECT pg_size_pretty(pg_relation_size('{index}'))")


ONE_DEVICE = """
SELECT collected_at, cpu_pct, mem_pct FROM readings
WHERE device_id = 42 AND collected_at >= '2026-11-30'
ORDER BY collected_at"""

ONE_DAY_CAST = """
SELECT count(*), round(avg(cpu_pct)::numeric, 2) FROM readings
WHERE collected_at::date = date '2026-11-15'"""

ONE_DAY_RANGE = """
SELECT count(*), round(avg(cpu_pct)::numeric, 2) FROM readings
WHERE collected_at >= '2026-11-15' AND collected_at < '2026-11-16'"""

OPEN_CRITICAL = """
SELECT event_id, device_id, raised_at, message FROM events
WHERE cleared_at IS NULL AND severity = 4
ORDER BY raised_at DESC LIMIT 50"""

LATEST_DISTINCT = """
SELECT DISTINCT ON (device_id) device_id, collected_at, cpu_pct
FROM readings ORDER BY device_id, collected_at DESC"""

LATEST_LATERAL = """
SELECT d.device_id, r.collected_at, r.cpu_pct
FROM devices d
CROSS JOIN LATERAL (
    SELECT collected_at, cpu_pct FROM readings
    WHERE device_id = d.device_id
    ORDER BY collected_at DESC LIMIT 1) r
ORDER BY d.device_id"""

ONE_WEEK = """
SELECT count(*), round(avg(mem_pct)::numeric, 2) FROM readings
WHERE collected_at >= '2026-11-08' AND collected_at < '2026-11-15'"""


def insert_cost():
    """Time inserting 200,000 rows with the primary key only, then with the two extra indexes."""
    result = {}
    for label, extra in (("primary key only", ""),
                         ("plus two b-tree indexes",
                          "CREATE INDEX ON w (device_id, collected_at); CREATE INDEX ON w (collected_at);")):
        times = []
        for _ in range(3):
            psql("DROP TABLE IF EXISTS w; CREATE TABLE w (LIKE readings INCLUDING IDENTITY);"
                 "ALTER TABLE w ADD PRIMARY KEY (reading_id);" + extra)
            plan = json.loads(psql(
                "EXPLAIN (ANALYZE, FORMAT JSON) INSERT INTO w (device_id, collected_at, cpu_pct, mem_pct) "
                "SELECT device_id, collected_at, cpu_pct, mem_pct FROM readings "
                "WHERE reading_id <= 200000 ORDER BY reading_id"))[0]
            times.append(plan["Execution Time"])
        result[label] = statistics.median(times)
    psql("DROP TABLE w")
    return result


def main():
    print("building data ...")
    psql((ROOT / "sql" / "01_schema.sql").read_text())
    psql((ROOT / "sql" / "02_seed.sql").read_text())
    rows = []

    def record(title, before, after, note=""):
        rows.append((title, before, after, note))
        print(f"{title}: {before[0]:.1f} ms -> {after[0]:.2f} ms")

    before = measure("1_before", ONE_DEVICE)
    psql("CREATE INDEX readings_device_time ON readings (device_id, collected_at); ANALYZE readings")
    record("1. One device, last day", before, measure("1_after", ONE_DEVICE),
           f"composite b-tree, {size('readings_device_time')}")

    psql("CREATE INDEX readings_time ON readings (collected_at); ANALYZE readings")
    same_rows(ONE_DAY_CAST, ONE_DAY_RANGE)
    record("2. One day's average", measure("2_before", ONE_DAY_CAST), measure("2_after", ONE_DAY_RANGE),
           "same index both times; only the WHERE clause changed")

    before = measure("3_before", OPEN_CRITICAL)
    psql("CREATE INDEX events_open ON events (severity, raised_at DESC) WHERE cleared_at IS NULL; "
         "ANALYZE events")
    record("3. Newest open critical events", before, measure("3_after", OPEN_CRITICAL),
           f"partial index, {size('events_open')}")

    same_rows(LATEST_DISTINCT, LATEST_LATERAL)
    record("4. Latest reading per device", measure("4_before", LATEST_DISTINCT),
           measure("4_after", LATEST_LATERAL), "DISTINCT ON rewritten as LATERAL, same index")
    # Fair-comparison check: the planner's index walk may not be the best DISTINCT ON plan.
    no_index = measure("4_distinct_on_seqscan", LATEST_DISTINCT, NO_INDEX)

    btree = measure("5_btree", ONE_WEEK)
    btree_size = size("readings_time")
    psql("DROP INDEX readings_time; CREATE INDEX readings_time_brin ON readings USING brin (collected_at); "
         "ANALYZE readings")
    brin = measure("5_brin", ONE_WEEK)
    brin_size = size("readings_time_brin")

    writes = insert_cost()
    version = psql("SHOW server_version")
    lines = [
        "# Measured results", "",
        f"PostgreSQL {version}, default settings, {os.cpu_count()} CPUs. "
        f"Median execution time of {RUNS} runs after one warm-up. "
        "Buffers are 8 kB pages touched by the last run.", "",
        "| Scenario | Before | After | Buffers before / after | What changed |",
        "|---|---|---|---|---|",
    ]
    lines += [f"| {t} | {b[0]:.1f} ms | {a[0]:.2f} ms | {b[1]:,} / {a[1]:,} | {n} |" for t, b, a, n in rows]
    lines += ["", f"Scenario 4 check: forcing the same DISTINCT ON onto a sequential scan takes "
                  f"{no_index[0]:.0f} ms, so compare the rewrite with that figure too."]
    lines += ["", "## 5. B-tree or BRIN for a one-week range", "",
              "| Index on collected_at | Size | Time | Buffers |", "|---|---|---|---|",
              f"| B-tree | {btree_size} | {btree[0]:.1f} ms | {btree[1]:,} |",
              f"| BRIN | {brin_size} | {brin[0]:.1f} ms | {brin[1]:,} |",
              "", "## What the indexes cost on writes", "", "Inserting 200,000 rows into a copy of the table without its foreign key, median of 3 runs:", "",
              "| Table has | Time |", "|---|---|"]
    lines += [f"| {k} | {v:.0f} ms |" for k, v in writes.items()]
    (ROOT / "results" / "results.md").write_text("\n".join(lines) + "\n")
    print("wrote results/results.md")


if __name__ == "__main__":
    main()
