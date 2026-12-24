# TokenLedger — MySQL 8 Engineering Trade-offs & Postgres Comparison Notes

> **Deliverable Companion**: Document every MySQL 8 architectural difference you actually hit and solved while building TokenLedger. Interviewers LOVE engineers who know the exact boundaries of their chosen database rather than blindly reciting marketing slogans.

---

## 1. No Materialized Views → ETL-Refreshed Summary Tables
- **What Postgres has**: `CREATE MATERIALIZED VIEW ... REFRESH MATERIALIZED VIEW CONCURRENTLY`.
- **What MySQL 8 does**: No native materialized views.
- **How I engineered around it in TokenLedger**:
  - [ ] Document `tl_dw.agg_daily_org_model` (`sql/dw/06_etl_summary_tables.sql`).
  - [ ] Explain why delete-and-reinsert on ONLY touched `date_key`s inside one InnoDB transaction gives atomic reads + mathematical idempotency.
  - [ ] Explain storing `total_latency_ms` + `request_count` instead of `avg_latency_ms`.
  - [ ] Cite your measured Week 6 speedup (Setup 2 Star Schema vs. Setup 3 Summary Table).

---

## 2. No `generate_series()` → Recursive CTE & Python Vectorized Generator
- **What Postgres has**: `generate_series('2023-01-01'::date, '2028-12-31'::date, '1 day')`.
- **What MySQL 8 does**: No built-in set-generating function.
- **How I engineered around it in TokenLedger**:
  - [ ] Document `WITH RECURSIVE` in `sql/dw/03_load_dim_date.sql` AND the `cte_max_recursion_depth` gotcha (default 1000 fails at ~2.7 years!).
  - [ ] Document `scripts/generate_data.py` (NumPy chunked CSV + `LOAD DATA LOCAL INFILE`) for 5M–10M synthetic rows.

---

## 3. Partitioned Table Constraints (No FKs & Partition Key in PK/UK)
- **What MySQL 8 enforces**:
  1. `ERROR 1506`: Partitioned tables CANNOT declare or be referenced by `FOREIGN KEY` constraints.
  2. `ERROR 1503`: Every `PRIMARY KEY` and `UNIQUE KEY` must include every column of the partitioning expression.
- **How I engineered around it in TokenLedger**:
  - [ ] Document `tl_dw.fact_requests` partitioned by `RANGE COLUMNS(request_date)` with composite `PRIMARY KEY (request_id, request_date)` and zero DB FKs.
  - [ ] Document how `sql/dw/07_data_quality_checks.sql` replaces DB FKs (Check 1: orphan key check across all 6 dims) AND catches cross-partition duplicate `request_id`s (Check 5!).
  - [ ] Include an `EXPLAIN` snippet proving partition pruning (`partitions: p_2026_01`) when filtering on `request_date` vs. full-partition scan when filtering only on `date_key`!

---

## 4. No Row-Level Security (RLS) → Tenant-Scoped Views + Privilege Isolation
- **What Postgres has**: `ALTER TABLE ... ENABLE ROW LEVEL SECURITY; CREATE POLICY ...`.
- **What MySQL 8 does**: No native row-level policies.
- **How I engineered around it in TokenLedger**:
  - [ ] Document `db_user_tenant_map`, `v_tenant_llm_requests` (`SQL SECURITY DEFINER`), and least-privilege `GRANT SELECT` on the view only (`sql/oltp/05_subqueries_ctes_views.sql`).
  - [ ] Highlight the critical `USER()` vs. `CURRENT_USER()` security trap and `ALGORITHM = MERGE` performance check.

---

## 5. No `CUBE`, `GROUPING SETS`, `PIVOT`, `QUALIFY`, `MERGE`, or `PERCENTILE_CONT`
- **How I engineered around each in TokenLedger**:
  - [ ] `GROUPING SETS` & `CUBE` → `GROUP BY ... WITH ROLLUP` + `GROUPING()` and shared-CTE `UNION ALL` (`sql/analytics/01_rollup_and_grouping.sql`).
  - [ ] `PIVOT` / `FILTER (WHERE ...)` → Conditional aggregation `SUM(CASE WHEN ...)` (`sql/analytics/04_...sql`).
  - [ ] `PERCENTILE_CONT` → `CUME_DIST()` / `PERCENT_RANK()` vs. `NTILE(100)` (`sql/analytics/04_...sql`).
  - [ ] `MERGE` (for SCD Type 2) → Transactional 2-step `UPDATE` (expire) + `INSERT` (new versions) (`sql/dw/04_etl_scd2_dimensions.sql`).
  - [ ] `QUALIFY` → CTE wrapper + outer `WHERE rnk <= N`.

---

## 6. Default `REPEATABLE READ` + Gap Locks & Next-Key Locks (InnoDB vs. Postgres MVCC)
- **Key difference**: Postgres defaults to `READ COMMITTED` and never uses index gap locks (its `REPEATABLE READ` uses Snapshot Isolation, which allows write skew rather than blocking range inserts). MySQL InnoDB defaults to `REPEATABLE READ` and uses **Gap Locks + Next-Key Locks** on locking reads to block phantom inserts!
- **My observed lab findings** (from `sql/oltp/10_isolation_and_locking_demo.sql`):
  - [ ] Paste your actual `performance_schema.data_locks` snapshot from Lab 2 (`X,GAP` and `X` next-key locks blocking an `INSERT` of a non-existent `org_code`).
  - [ ] Paste your Lab 3 result showing `READ COMMITTED` removing gap locks.
  - [ ] Paste your Lab 4 finding (unindexed `FOR UPDATE` locking the entire clustered index!).
  - [ ] Paste a brief annotated excerpt of `SHOW ENGINE INNODB STATUS` from Lab 5's deadlock.

---

## 7. MySQL 8 Removed Its Query Cache → Versioned Redis Cache-Aside
- **Why MySQL 8 deleted the Query Cache**: Global mutex contention + table-level invalidation on every single write made it actively *harmful* on modern multi-core OLTP workloads.
- **Why Redis Cache-Aside is strictly better in TokenLedger**:
  - [ ] Explain how separating `tl_oltp` (high-write) from `tl_dw` (ETL-batch updated) lets Redis cache expensive analytical queries with **O(1) version-key invalidation** (`INCR tl:dw:cache_version`) only when fresh verified warehouse data lands!
  - [ ] Cite your Setup 3 vs. Setup 4 latency drop from `docs/benchmark_report.md`.
