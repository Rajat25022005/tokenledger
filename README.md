# TokenLedger — LLM Usage Metering, Billing & Analytics Platform

> **WORKBOOK INSTRUCTIONS — DO NOT LEAVE THIS AS A TEMPLATE**
> This file is your final **portfolio case-study README**. Fill it in incrementally as you complete Weeks 1–6. Write it in the first person ("I designed...", "I benchmarked..."), backing every claim with real numbers, `EXPLAIN ANALYZE` evidence, and architectural trade-offs you observed locally.

---

## Section 1: Executive Summary & Problem Statement (Write after Week 1, polish in Week 6)

- [ ] Explain the business domain: an AI platform metering millions of LLM API requests per day, enforcing per-organization budgets in near real time, invoicing customers accurately even when model prices or plan tiers change mid-month, and serving fast customer-facing usage dashboards.
- [ ] Explain **why a single OLTP database is not enough**: heavy analytical dashboard scans (`GROUP BY` across 5–10M rows) contend with live ingestion writes (`INSERT`s and invoice lock queues) and degrade p99 API latency.
- [ ] State your 3-layer solution:
  1. **Write-path protection**: FastAPI → Redis Lua rate limiter & live budget counters → Redis Streams buffer → batch consumer → MySQL 8 OLTP (`tl_oltp`, 3NF, Container 1).
  2. **Analytical warehouse**: Incremental, watermark-driven, SQL-first ETL (with staging tables across the two-container boundary, hash-diff SCD Type 2 dimensions, all 3 Kimball fact types, monthly `RANGE COLUMNS` partitioning, and pre-aggregated summary tables) → MySQL 8 DW (`tl_dw`, Container 2).
  3. **Read-path acceleration**: Versioned Redis cache-aside filling the gap left by MySQL 8 removing its built-in query cache, plus real-time Redis analytics (Sorted Set leaderboards, HyperLogLog unique users, Bitmap DAU).

---

## Section 2: System Architecture (Link to `docs/architecture_and_diagrams.md`)

- [ ] Embed or link your 3 final diagrams from `docs/architecture_and_diagrams.md`:
  1. OLTP 3NF Entity-Relationship Diagram (`tl_oltp`)
  2. Warehouse Star-Schema Diagram (`tl_dw`)
  3. End-to-End Ingestion, Incremental ETL, and Cache-Invalidation Flow
- [ ] Explicitly note the **two-container MySQL 8 topology** (`mysql-oltp` on port 3306, `mysql-dw` on port 3307) and explain how staging tables in `tl_dw` decouple extraction from SQL-first transformation across a network boundary.

---

## Section 3: Data Warehouse Design Highlights (Complete after Week 4–5)

- [ ] Summarize why you modeled **all three Kimball fact table types**:
  - `fact_requests` (*Transaction fact* — grain: 1 LLM request; `RANGE COLUMNS` monthly partitioned)
  - `fact_org_budget_daily` (*Periodic snapshot* — grain: 1 org × 1 day; daily budget vs. spend)
  - `fact_invoice_lifecycle` (*Accumulating snapshot* — grain: 1 invoice; Created → Issued → Paid milestone date keys and lag metrics)
- [ ] Explain why `dim_model` and `dim_org` use **SCD Type 2** (historical revenue accuracy when token pricing or plan tiers change) while `dim_date`, `dim_user`, `dim_api_key`, and `dim_status` are conformed dimensions.
- [ ] Explain `agg_daily_org_model` as MySQL 8's explicit substitute for materialized views.

---

## Section 4: Redis Architecture Highlights (Complete after Week 6)

- [ ] Document each Redis capability and why it was chosen over MySQL for that workload:
  - Streams + Consumer Groups (`XADD`/`XREADGROUP`/`XACK`/`XAUTOCLAIM`)
  - Atomic Lua Token-Bucket Rate Limiter
  - Versioned Cache-Aside (`String + TTL` + `dw:cache:version` bumped post-ETL) & Exact-Match LLM Prompt Cache
  - Live Spend Counters (`INCRBYFLOAT` / Hash) + post-ETL warehouse reconciliation
  - Sorted Set (top spenders), HyperLogLog (approx unique users), Bitmap (DAU)
  - `SET NX PX` + Lua compare-and-delete distributed ETL lock
  - Pub/Sub budget-threshold alerts
  - Persistence (`RDB` vs. `AOF`) and `maxmemory-policy` decision

---

## Section 5: MySQL 8 Engineering Trade-offs (Link to `docs/mysql_vs_postgres_notes.md`)

- [ ] Add a concise summary table of the MySQL 8 limitations you engineered around:
  - No materialized views → ETL-refreshed summary tables
  - No `generate_series` → Recursive CTE (`dim_date`) & Python generator
  - Partitioned tables cannot have foreign keys & partition key must be in PK/UK → SQL DQ orphan-key checks + composite PK `(request_id, request_date)`
  - No row-level security → Tenant-scoped views + least-privilege grants
  - No `CUBE` / `GROUPING SETS` → `WITH ROLLUP` + `UNION ALL`
  - Default `REPEATABLE READ` with gap & next-key locks → Documented two-session concurrency findings
  - Query cache removed in MySQL 8 → Versioned Redis cache-aside

---

## Section 6: Benchmark Results — The Proof (Copy headline table from `docs/benchmark_report.md`)

- [ ] Document your exact test setup: hardware (CPU/RAM), MySQL buffer pool sizes, row count (5M–10M fact rows), and iterations per query.
- [ ] Paste the single headline **p50 / p95 / p99 latency table** comparing all 4 setups:
  1. Raw OLTP (`tl_oltp`)
  2. Star Schema (`tl_dw` facts + dims)
  3. Star Schema + Summary Tables (`agg_daily_org_model`)
  4. Star Schema + Summary Tables + Redis Cache-Aside
- [ ] Highlight 2–3 dramatic `EXPLAIN ANALYZE` before/after wins (e.g., partition pruning, covering index elimination of table lookups, summary table cutting scanned rows by 99%+).

---

## Section 7: How to Run Locally (Fill in once `Makefile` & `docker-compose.yml` are built)

- [ ] List prerequisites (Docker Desktop / OrbStack, Python 3.11+, MySQL CLI client).
- [ ] Document the exact end-to-end command sequence (`make up`, `make init-oltp`, `make generate-data`, `make load-oltp`, `make init-dw`, `make run-etl`, `make run-api`, `make benchmark`).

---

## Section 8: Deliverables Index

- [ ] Link every deliverable so recruiters and interviewers can jump straight to them:
  - `ROADMAP.md` — 6-week build log
  - `docs/architecture_and_diagrams.md` — ER, Star-Schema, and ETL/Redis flow diagrams
  - `docs/data_dictionary.md` — Complete OLTP + DW schema dictionary
  - `docs/query_catalog.md` — 60-query SQL catalog (Basic / Intermediate / Advanced / Analytical)
  - `docs/mysql_vs_postgres_notes.md` — MySQL 8 deep-dive trade-offs
  - `docs/redis_operations_guide.md` — Redis persistence, eviction, and reconciliation notes
  - `docs/benchmark_report.md` — Full benchmark methodology, latency percentiles, and `EXPLAIN ANALYZE` traces

---

## Verification & Portfolio Polish Checklist

- [ ] Every number in this README is measured on your own machine (zero invented metrics).
- [ ] Every diagram renders cleanly on GitHub.
- [ ] A hiring manager reading only this README for 2 minutes understands the scale (5–10M rows), architecture (dual-container OLTP/DW + Redis), and concrete speedup (p50/p95/p99 table).
