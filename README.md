# PostgreSQL query-tuning lab

A learning project: five small query-tuning exercises on synthetic monitoring data
(500 devices, 4.3 million readings, 500,000 events). Built in December 2026 with AI
assistance. It is not production or client work.

## Measured results

PostgreSQL 16.16 (Ubuntu 16.16-0ubuntu0.24.04.1), default settings, 4 CPUs. Median execution time of 5 runs after one warm-up. Buffers are 8 kB pages touched by the last run.

| Scenario | Before | After | Buffers before / after | What changed |
|---|---|---|---|---|
| 1. One device, last day | 86.0 ms | 0.91 ms | 31,879 / 295 | composite b-tree, 130 MB |
| 2. One day's average | 123.0 ms | 21.41 ms | 31,765 / 1,190 | same index both times; only the WHERE clause changed |
| 3. Newest open critical events | 16.2 ms | 0.18 ms | 5,269 / 52 | partial index, 176 kB |
| 4. Latest reading per device | 5360.1 ms | 3.43 ms | 4,336,560 / 2,004 | DISTINCT ON rewritten as LATERAL, same index |

Scenario 4 check: forcing the same DISTINCT ON onto a sequential scan takes 2478 ms, so compare the rewrite with that figure too.

### 5. B-tree or BRIN for a one-week range

| Index on collected_at | Size | Time | Buffers |
|---|---|---|---|
| B-tree | 30 MB | 75.5 ms | 9,157 |
| BRIN | 24 kB | 67.6 ms | 7,560 |

### What the indexes cost on writes

Inserting 200,000 rows into a copy of the table without its foreign key, median of 3 runs:

| Table has | Time |
|---|---|
| primary key only | 300 ms |
| plus two b-tree indexes | 835 ms |

## Run it

Needs PostgreSQL 12 or later (tested only on 16) with `psql` on your PATH, and
Python 3. Use an empty database, because the script drops and recreates its tables.
The script starts `psql` many times, so if your server asks for a password, set
`PGUSER` and `PGPASSWORD` (or use a password file) first. On Windows the command may
be `python` rather than `python3`.

```
createdb tuning_lab
python3 bench.py
```

Numbers go to `results/results.md`, and the full `EXPLAIN (ANALYZE, BUFFERS)` plans
to `results/plans/`. Timings differ between machines; buffer counts move much less.

## The exercises

**1. One device, last day.** With only a primary key, PostgreSQL scans the whole table
to find 288 rows. A b-tree on `(device_id, collected_at)` goes straight to them.
Equality column first, range column second. The price is a large index and slower
inserts.

**2. One day's average.** `WHERE collected_at::date = ...` cannot use an index on
`collected_at`, because the condition is on an expression rather than the column.
A half-open range (`>= day AND < next day`) can. The script checks both return the
same result.

**3. Newest open critical events.** About 1% of events are open. A partial index
(`WHERE cleared_at IS NULL`) holds only those, so it stays tiny. It is only usable by
queries whose `WHERE` clause implies the same condition.

**4. Latest reading per device.** `DISTINCT ON` reads all 4.3 million rows to return
500. A `LATERAL` subquery does one short index lookup per device. This works because
there are few devices and many readings each; with millions of devices and one reading
each it would not. The planner's own plan for the original query is not its fastest
one, so the results also show it forced onto a sequential scan.

**5. B-tree or BRIN.** Readings arrive in time order, so a BRIN index, which stores
only the min and max per block range, is a tiny fraction of the b-tree's size and
performs about the same on a one-week aggregate. If rows arrived out of order, BRIN
would lose that advantage.

## What this does not cover

Concurrency, replication and failover, vacuum tuning under heavy updates,
partitioning, and server settings such as `shared_buffers` and `work_mem`.
