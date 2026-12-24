# TokenLedger — 6-Week Deep Workbook Roadmap

> **Purpose**: Your master execution checklist. Follow the weeks in order—each file's header lists its exact prerequisites, specifications, MySQL 8 / Redis gotchas, verification checks, and interview talking points.

---

## Phase 0: Environment & Dual-Container Infrastructure (Day 1–2)

Goal: Boot two isolated MySQL 8 containers (`mysql-oltp` on `:3306`, `mysql-dw` on `:3307`) and Redis 7 (`:6379`) with deliberate, documented tuning configs.

- [ ] `.gitignore` — Guard secrets, CSV dumps, local volumes, and Python caches.
- [ ] `.env.example` — Define all OLTP, DW, Redis, ETL, and FastAPI environment variables.
- [ ] `pyproject.toml` — Set up your Python 3.11+ environment and dependencies.
- [ ] `infra/mysql_oltp/my.cnf` — Configure OLTP InnoDB settings, `local_infile`, event scheduler, slow query log, and `REPEATABLE-READ`.
- [ ] `infra/mysql_dw/my.cnf` — Configure DW analytical memory buffers, recursion depth, and `local_infile`.
- [ ] `infra/redis/redis.conf` — Configure RDB/AOF persistence, `maxmemory`, and eviction policy.
- [ ] `docker-compose.yml` — Wire all 3 containers with healthchecks, volumes, and CSV bind mount.
- [ ] `Makefile` — Create repeatable commands for every lifecycle step.
- **Milestone Gate 0**: All 3 containers pass healthchecks; you can connect to `tl_oltp` (`:3306`), `tl_dw` (`:3307`), and Redis (`:6379`) from your host machine.

---

## Week 1: Basic SQL on OLTP & 5M–10M Row Generation

Goal: Build the 3NF operational database (`tl_oltp`), generate 5M–10M realistic LLM request rows with historical price/plan changes, bulk-load them fast, and master core SQL.

- [ ] `sql/oltp/01_schema_ddl.sql` — Create all 3NF OLTP tables with constraints, FKs, org hierarchy, and JSON metadata.
- [ ] `sql/oltp/02_seed_reference_data.sql` — Seed plans, models, historical pricing, statuses, and sample org tree.
- [ ] `scripts/generate_data.py` — Write chunked CSV generator producing 5M–10M requests + orgs, users, keys, budgets, invoices, and change events.
- [ ] `sql/oltp/03_bulk_load_infile.sql` — Bulk-load CSVs into `tl_oltp` with `LOAD DATA LOCAL INFILE` and record load throughput.
- [ ] `sql/oltp/04_basic_crud_and_joins.sql` — Complete CRUD, multi-table joins, `GROUP BY`/`HAVING`, and sargability drills.
- [ ] Start `docs/data_dictionary.md` (OLTP section) and `docs/query_catalog.md` (Basic Q01–Q15).
- **Milestone Gate 1**: `tl_oltp.llm_requests` holds ≥ 5,000,000 rows, all FK constraints pass, and Basic queries Q01–Q15 are logged.

---

## Week 2: Intermediate OLTP (CTEs, Views, Indexes, JSON, ACID, Automation)

Goal: Optimize reads with composite/covering/JSON-generated indexes, isolate tenants via views/grants, and enforce transactional integrity.

- [ ] `sql/oltp/05_subqueries_ctes_views.sql` — Subqueries, CTEs, and tenant-scoped views + MySQL privilege-based pseudo-RLS.
- [ ] `sql/oltp/06_indexes_and_json_generated_cols.sql` — Composite & covering indexes + virtual/stored generated column over `metadata` JSON.
- [ ] `sql/oltp/07_transactions_and_upsert.sql` — Transactions, `INSERT ... ON DUPLICATE KEY UPDATE` (MySQL 8 row-alias syntax), and savepoints.
- [ ] `sql/oltp/08_triggers_procs_events.sql` — Audit triggers, monthly invoice stored procedure, and Event Scheduler job.
- [ ] Log Intermediate queries Q16–Q30 in `docs/query_catalog.md`.
- **Milestone Gate 2**: `EXPLAIN` shows covering index hits (`Using index`) and generated-column index lookups on JSON fields; triggers and events execute cleanly.

---

## Week 3: Advanced OLTP (Windows, Recursion, Locks, Queues, Tuning)

Goal: Master InnoDB concurrency internals, recursive org hierarchies, lock-free job queues, and query-plan profiling at 5M–10M rows.

- [ ] `sql/oltp/09_windows_and_recursive_cte.sql` — Window functions + recursive CTE rolling up spend across multi-level org hierarchies.
- [ ] `sql/oltp/10_isolation_and_locking_demo.sql` — Two-session experiments proving `REPEATABLE READ` gap locks, next-key locks, and deadlocks.
- [ ] `sql/oltp/11_skip_locked_invoice_queue.sql` — Concurrent `FOR UPDATE SKIP LOCKED` invoice job queue.
- [ ] `sql/oltp/12_explain_analyze_tuning.sql` — Before/after `EXPLAIN ANALYZE` tuning on heavy 5M–10M row OLTP queries.
- [ ] Log Advanced queries Q31–Q45 in `docs/query_catalog.md` and start `docs/mysql_vs_postgres_notes.md`.
- **Milestone Gate 3**: You have documented real two-session lock waits/deadlocks, verified zero double-claims in `SKIP LOCKED`, and captured baseline OLTP `EXPLAIN ANALYZE` plans.

---

## Weeks 4–5: Star-Schema Warehouse & Cross-Container SQL-First ETL

Goal: Build `tl_dw` on `mysql-dw` (`:3307`) with all 3 Kimball fact types, hash-diff SCD Type 2 dimensions, `RANGE COLUMNS` partitioning, summary tables, and an idempotent watermarked ETL pipeline protected by a Redis lock.

- [ ] `sql/dw/01_dw_schema_ddl.sql` — Create conformed dims, SCD2 dims (`dim_model`, `dim_org`), 3 fact tables (with monthly `RANGE COLUMNS` partitioning on `fact_requests`), `agg_daily_org_model`, `etl_run_log`, `etl_watermarks`.
- [ ] `sql/dw/02_staging_tables_ddl.sql` — Create staging tables (`stg_*`) in `tl_dw` for cross-container loads.
- [ ] `sql/dw/03_load_dim_date.sql` — Populate `dim_date` via Recursive CTE (no `generate_series` in MySQL).
- [ ] `sql/dw/04_etl_scd2_dimensions.sql` — SQL-first hash-diff SCD2 merges + Type-1 upserts.
- [ ] `sql/dw/05_etl_fact_loads.sql` — Incremental, idempotent loads for transaction, periodic snapshot, and accumulating snapshot facts with point-in-time SCD2 key lookup.
- [ ] `sql/dw/06_etl_summary_tables.sql` — Incremental refresh of `agg_daily_org_model`.
- [ ] `sql/dw/07_data_quality_checks.sql` — Row-count/sum reconciliation, orphan-key checks, SCD2 interval integrity checks.
- [ ] `redis/lua/release_lock.lua` — Atomic compare-and-delete script for ETL lock safety.
- [ ] `etl/config.py`, `etl/db.py`, `etl/lock.py`, `etl/extract.py`, `etl/runner.py` — Thin Python orchestrator (extract → stage → run SQL `04`–`07` → bump Redis cache version → reconcile live counters → log run).
- [ ] Complete `docs/data_dictionary.md` (DW section).
- **Milestone Gate 4**: Running `make run-etl` twice back-to-back produces identical fact/dim counts (100% idempotent), passes every DQ check, and accurately preserves historical revenue across a mid-month model price change.

---

## Week 5: Analytical SQL Suite

Goal: Write production-grade BI and product analytics queries over `tl_dw`.

- [ ] `sql/analytics/01_rollup_and_grouping.sql` — `WITH ROLLUP`, `GROUPING()`, and `UNION ALL` emulation of `GROUPING SETS`/`CUBE`.
- [ ] `sql/analytics/02_cohorts_and_retention.sql` — Acquisition cohorts, retention matrix, net dollar retention.
- [ ] `sql/analytics/03_growth_and_running_totals.sql` — MoM/YoY growth, rolling averages, cumulative spend & burn rate.
- [ ] `sql/analytics/04_top_n_gaps_islands_pivots_percentiles.sql` — Top-N per group, gaps-and-islands, conditional-aggregation pivots, `NTILE`/`PERCENT_RANK` percentiles.
- [ ] Log Analytical queries Q46–Q60 in `docs/query_catalog.md`.
- **Milestone Gate 5**: All 60 catalog queries are tested, verified, and documented.

---

## Weeks 5–6: Redis Write/Read Protection, FastAPI, Workers & Final Proof

Goal: Complete the live ingestion buffer, Lua rate limiter, live budget enforcement + Pub/Sub alerts, versioned cache-aside dashboards, 4-setup benchmark, and portfolio deliverables.

- [ ] `redis/lua/token_bucket.lua` — Atomic per-API-key token-bucket rate limiter.
- [ ] `app/config.py` & `app/redis_client.py` — All 7 Redis features unified cleanly.
- [ ] `app/routes/ingest.py`, `app/routes/dashboard.py`, `app/main.py` — Thin FastAPI ingestion & dashboard APIs.
- [ ] `workers/stream_consumer.py` — Redis Stream consumer-group batch writer to `tl_oltp`.
- [ ] `workers/alert_subscriber.py` — Budget-threshold Pub/Sub alert subscriber.
- [ ] `workers/invoice_worker.py` — Concurrent `SKIP LOCKED` invoice job runner.
- [ ] `benchmarks/queries.sql` & `benchmarks/run_benchmark.py` — Automated p50/p95/p99 + `EXPLAIN ANALYZE` benchmark across all 4 setups at 5M–10M rows.
- [ ] Finalize all deliverables:
  - `docs/architecture_and_diagrams.md`
  - `docs/mysql_vs_postgres_notes.md`
  - `docs/redis_operations_guide.md`
  - `docs/benchmark_report.md`
  - `README.md` (final case study)
- **Milestone Gate 6**: Live end-to-end demo works (API → Redis Stream → OLTP → ETL → DW → Versioned Redis Cache → Dashboard), and `docs/benchmark_report.md` + `README.md` contain real measured p50/p95/p99 numbers.
