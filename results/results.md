# Measured results

PostgreSQL 16.16 (Ubuntu 16.16-0ubuntu0.24.04.1), default settings, 4 CPUs. Median execution time of 5 runs after one warm-up. Buffers are 8 kB pages touched by the last run.

| Scenario | Before | After | Buffers before / after | What changed |
|---|---|---|---|---|
| 1. One device, last day | 86.0 ms | 0.91 ms | 31,879 / 295 | composite b-tree, 130 MB |
| 2. One day's average | 123.0 ms | 21.41 ms | 31,765 / 1,190 | same index both times; only the WHERE clause changed |
| 3. Newest open critical events | 16.2 ms | 0.18 ms | 5,269 / 52 | partial index, 176 kB |
| 4. Latest reading per device | 5360.1 ms | 3.43 ms | 4,336,560 / 2,004 | DISTINCT ON rewritten as LATERAL, same index |

Scenario 4 check: forcing the same DISTINCT ON onto a sequential scan takes 2478 ms, so compare the rewrite with that figure too.

## 5. B-tree or BRIN for a one-week range

| Index on collected_at | Size | Time | Buffers |
|---|---|---|---|
| B-tree | 30 MB | 75.5 ms | 9,157 |
| BRIN | 24 kB | 67.6 ms | 7,560 |

## What the indexes cost on writes

Inserting 200,000 rows into a copy of the table without its foreign key, median of 3 runs:

| Table has | Time |
|---|---|
| primary key only | 300 ms |
| plus two b-tree indexes | 835 ms |
