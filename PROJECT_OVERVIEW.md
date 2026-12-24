# TokenLedger — Complete Project Guide, Architecture & Decisions

> This single document explains **what TokenLedger is**, **why it exists**, **every technology choice and architectural decision we made (and why)**, **your 6-week learning curve**, and **how all 57 workbook files fit together**.

---

## 1. What Is TokenLedger? (Purpose & Business Problem)

**TokenLedger** is a realistic **LLM usage metering, billing, and analytics platform** — the kind of backend infrastructure powering an AI API provider (like OpenAI, Anthropic, or Gemini) or a large company's internal AI gateway.

Whenever applications send millions of LLM API requests per day, the backend has to solve **four competing problems simultaneously**:

1. **Protect the platform in real time**: Enforce per-API-key rate limits and stop runaway scripts before an organization blows through its daily AI spend budget.
2. **Capture every billable request accurately**: Record prompt tokens, completion tokens, cached tokens, latency, errors, and micro-dollar costs (down to `$0.000001`) without dropping events during traffic spikes or double-charging on retries.
3. **Maintain financial accuracy over time**: If a model's token price drops on July 1st, or a company upgrades from *Pro* to *Enterprise* (or moves a team under a new parent department), historical revenue reports and monthly invoices must still reflect the exact price and plan active *when each call happened*.
4. **Serve fast dashboards at multi-million-row scale**: Let customers and executives explore daily spend, cohort retention, MoM/YoY growth, budget burn rates, and `p50/p95/p99` latency across **5–10 million requests** in milliseconds — without starving live production writes.

### Why One Database Isn't Enough
If you run live API writes, invoicing transactions, and heavy 12-month analytical `GROUP BY` scans on the **same** MySQL database:
- Analytical scans evict hot OLTP pages from InnoDB's buffer pool and saturate CPU/disk I/O.
- Normalized 3NF tables require expensive 5-way joins and temporal price-range lookups on every dashboard load.
- Traffic bursts directly hammer InnoDB redo-log `fsync`s and lock queues.

**TokenLedger solves this the way real production companies do**: separating **Write Protection & Caching (Redis)**, **Live Operations (MySQL 8 OLTP)**, and **Analytics (MySQL 8 Star-Schema Data Warehouse)**.

---

## 2. System Architecture at a Glance

```mermaid
flowchart LR
    subgraph WRITE["1. Write Path (Protected by Redis)"]
        CLIENT["API Callers"] --> API["FastAPI Ingestion\nPOST /v1/usage"]
        API --> LUA["Redis Lua\nToken-Bucket Limiter"]
        API --> EXCACHE["Redis String+TTL\nExact-Match LLM Cache"]
        API --> SPEND["Redis Hash INCRBYFLOAT\nLive Spend Guard"]
        SPEND -. 80% / 100% hit .-> PUBSUB["Redis Pub/Sub\nAlert Subscriber"]
        API --> RT["Redis ZSet / HLL / Bitmap\nLeaderboard, Uniques, DAU"]
        API --> STREAM["Redis Stream\nUsage Buffer"]
        STREAM --> CONSUMER["Stream Consumer Workers\nXREADGROUP -> Batch INSERT -> XACK"]
    end

    subgraph OLTP["2. Operational Layer (Container 1 :3306)"]
        CONSUMER --> DB_OLTP[("MySQL 8 OLTP\ntl_oltp (3NF)")]
        DB_OLTP <--> INV["Invoice Workers\nFOR UPDATE SKIP LOCKED"]
    end

    subgraph ETL["3. Cross-Container SQL-First ELT"]
        LOCK["Redis SET NX PX\n+ Lua Safe Release"] -. guards .-> RUNNER["Thin Python Runner\netl/runner.py"]
        DB_OLTP -->|watermark + 5m overlap| RUNNER
        RUNNER -->|LOAD DATA LOCAL INFILE| STG["tl_dw.stg_* Staging"]
        STG -->|Pure SQL: SCD2 + 3 Facts + Agg + DQ| DB_DW
    end

    subgraph DW["4. Analytical Layer (Container 2 :3307)"]
        DB_DW[("MySQL 8 Warehouse\ntl_dw (Star Schema + Summary)")]
    end

    subgraph READ["5. Read Path (Accelerated by Redis)"]
        RUNNER -. INCR cache_version .-> CACHE["Redis Versioned Cache-Aside\ntl:dw:v{N}:..."]
        DB_DW --> CACHE
        CACHE --> DASH["FastAPI Dashboards\nGET /v1/dashboard/*"]
    end
```

---

## 3. Tech Stack & Why We Chose Each Piece

| Layer | Technology | Why We Chose It |
|---|---|---|
| **OLTP Database** | **MySQL 8 (Container 1, `:3306`)** | Industry-standard relational OLTP engine with InnoDB clustered indexes, `REPEATABLE READ` gap/next-key locking, `FOR UPDATE SKIP LOCKED`, JSON generated columns, CTEs, window functions, and `EXPLAIN ANALYZE`. |
| **Data Warehouse** | **MySQL 8 (Container 2, `:3307`)** | Forces you to learn **real dimensional modeling & physical tuning** (star schemas, SCD2, `RANGE COLUMNS` partitioning, summary tables, hash joins) on a standard RDBMS instead of letting a cloud columnar warehouse hide sloppy design — AND exposes real MySQL 8 trade-offs vs. PostgreSQL. |
| **Cache, Queue & Coordination** | **Redis 7 (`:6379`)** | Protects writes (Streams, Lua rate limiter, live budget counters), coordinates batch jobs (distributed lock), broadcasts alerts (Pub/Sub), powers sub-ms real-time metrics (Sorted Set, HLL, Bitmap), and **replaces MySQL 8's removed Query Cache**. |
| **Data Gen & ETL Orchestration** | **Python 3.11+ (NumPy, PyMySQL, redis-py)** | Best ecosystem for fast vectorized synthetic data generation (5–10M rows in under a minute) and clean, thin pipeline orchestration while keeping **all transformations SQL-first**. |
| **API Layer** | **FastAPI + Uvicorn** | Minimal, strongly typed HTTP layer to wire live ingestion (`POST /v1/usage`) and cached dashboards (`GET /v1/dashboard/*`) cleanly without web-framework bloat. |
| **Local Infra** | **Docker Compose + Makefile** | Deterministic, reproducible 3-container environment (`mysql-oltp`, `mysql-dw`, `redis`) with explicit `my.cnf` and `redis.conf` tuning files. |

---

## 4. Key Decisions We Made — And Why

Every structural choice in TokenLedger was made intentionally to maximize real-world realism and interview depth:

### Decision 1: Two Separate MySQL 8 Containers (`mysql-oltp` & `mysql-dw`) Instead of One Instance
- **Alternative**: Put `tl_oltp` and `tl_dw` as two schemas on one MySQL container and run `INSERT INTO tl_dw.fact_requests SELECT ... FROM tl_oltp.llm_requests`.
- **Why we chose two containers**:
  1. **Realistic network boundary**: In real companies, your warehouse cannot run cross-schema joins against production OLTP. Separate containers force a real **ELT staging pattern** (thin Python extracts delta slices → `LOAD DATA LOCAL INFILE` into `tl_dw.stg_*` → pure SQL transforms inside `tl_dw`).
  2. **Resource isolation & fair benchmarks**: Each container gets its own `my.cnf` and InnoDB buffer pool (tuned for OLTP durability on `:3306` vs. DW hash joins/temp tables on `:3307`, with identical buffer pool sizes for fair benchmarking).

### Decision 2: SQL-First ETL, Thin Python Orchestration
- **Alternative**: Pull millions of rows into Pandas DataFrames, compute SCD2 diffs in Python, and write back row-by-row.
- **Why SQL-first**: Databases execute set-based joins, `SHA2` hashing, and aggregations orders of magnitude faster with far less memory than Python loops. Python handles *only* what SQL cannot (cross-container transport, Redis locking, cache version bumping, and logging).

### Decision 3: Modeling All Three Kimball Fact Table Types
Most portfolio projects only build one transaction fact table. TokenLedger deliberately covers **all three**:
1. **`fact_requests` (Transaction Fact)** — Grain: 1 LLM request. Append/dedup pattern. Measures: tokens, cost, latency, cache hit.
2. **`fact_org_budget_daily` (Periodic Snapshot Fact)** — Grain: 1 org × 1 day. Daily upsert pattern. Introduces **semi-additive measures** (`daily_budget_usd` can be summed across orgs on a single day, never across days for one org).
3. **`fact_invoice_lifecycle` (Accumulating Snapshot Fact)** — Grain: 1 monthly invoice, **updated in place** as it moves `Created → Issued → Paid`. Introduces **role-playing date dimensions** (4 keys pointing to `dim_date`, using a `0` sentinel for not-yet-occurred milestones) and lifecycle lag measures (`days_to_issue`, `days_to_pay`).

### Decision 4: SCD Type 2 via Hash-Diff (`dim_model`, `dim_org`)
- **Why**: Model prices drop and orgs change plan tiers or parent departments. Overwriting dimensions (Type 1) corrupts historical revenue and plan-tier analysis.
- **How**: Compute a `SHA2(CONCAT_WS('|', ...), 256)` hash of tracked attributes (with explicit `COALESCE` for NULLs), run a transactional 2-step `UPDATE` (expire old current row) + `INSERT` (new active row) since MySQL 8 has no `MERGE` statement, and join facts using half-open `[effective_from, effective_to)` intervals to prevent boundary double-counting.
- **Bonus benefit**: Replaces expensive OLTP temporal range-joins (`requested_at >= effective_from AND ...`) with instant integer equi-joins on `model_sk` / `org_sk`!

### Decision 5: Monthly `RANGE COLUMNS` Partitioning + Automated SQL Data Quality Gate
- **The MySQL 8 constraint**: Partitioned tables in MySQL **cannot have Foreign Keys** (`Error 1506`) and **every Primary/Unique Key must include the partition column** (`Error 1503`).
- **Our design**: Partition `fact_requests` monthly by `RANGE COLUMNS(request_date)` with composite PK `(request_id, request_date)` — giving dramatic partition pruning on date-filtered queries — and build an automated **8-check SQL Data Quality gate** (`sql/dw/07_data_quality_checks.sql`) that enforces orphan-key integrity, cross-partition duplicate detection, SCD2 interval continuity, and OLTP-vs-DW revenue reconciliation *before* advancing watermarks or invalidating caches.

### Decision 6: Pre-Aggregated Summary Table (`agg_daily_org_model`) as MySQL's Materialized View Substitute
- **The MySQL 8 constraint**: MySQL 8 has no native Materialized Views.
- **Our design**: Maintain `agg_daily_org_model` at `(date_key, org_sk, model_sk, status_sk)` grain, refreshed atomically via **delete-and-reinsert ONLY for touched dates** inside a single transaction (zero blank dashboards, 100% idempotent). Store additive `total_latency_ms` + `request_count` (never `avg_latency_ms` alone) so multi-day rollups compute exact weighted averages.

### Decision 7: High-Water Mark + 5-Minute Lookback Overlap Window
- **The subtle bug**: Extracting strictly `created_at > last_watermark` silently drops in-flight OLTP transactions that got a timestamp at `10:00:00` but committed at `10:00:04` (after a `10:00:02` extract ran).
- **Our design**: Always step back `overlap_minutes` (5 minutes) from `last_watermark_ts`, pair with idempotent `INSERT IGNORE` / upsert loads in `tl_dw`, and guard ETL concurrency with a Redis `SET NX PX` + atomic Lua compare-and-delete lock (`etl/lock.py`).

### Decision 8: Versioned Redis Cache-Aside (Replacing MySQL 8's Removed Query Cache)
- **Why MySQL 8 removed its Query Cache**: A global mutex + table-level invalidation on every write crippled concurrency.
- **Our design**: Cache dashboard queries in Redis under keys embedding an integer version (`tl:dw:v{ver}:{endpoint}:{params_hash}`) with TTL + jitter. After each ETL run passes all DQ checks, execute a single O(1) `INCR tl:dw:cache_version` — instantly invalidating every stale dashboard query without ever running blocking `KEYS *` or `FLUSHDB`!

### Decision 9: Right Queue for the Right Job (Streams vs. `SKIP LOCKED` vs. Pub/Sub)
TokenLedger intentionally uses **three different async mechanisms** so you master when to pick each:
- **Redis Streams + Consumer Groups** (`workers/stream_consumer.py`): High-throughput firehose buffer for LLM usage events (`XADD` → `XREADGROUP` → MySQL batch `INSERT` → `XACK` + `XAUTOCLAIM` crash recovery).
- **MySQL `FOR UPDATE SKIP LOCKED`** (`workers/invoice_worker.py`): Lower-volume, strictly transactional monthly invoicing where job state must commit atomically alongside relational billing records.
- **Redis Pub/Sub** (`workers/alert_subscriber.py`): Ultra-low-latency, best-effort fan-out for 80%/100% budget-threshold alerts (deduped with `SET NX`), explicitly contrasted against Streams' durability.

### Decision 10: Redis Persistence & Eviction Strategy
- **Local single-Redis choice**: Hybrid **RDB + AOF (`appendfsync everysec`)** so unconsumed Stream usage events survive crashes, paired with `maxmemory-policy volatile-lru` so non-TTL keys (the Stream and `cache_version`) are never evicted under memory pressure.
- **Documented production rule**: In production, split into two Redis instances — a **State/Queue Redis** (`noeviction` + AOF) and an **Ephemeral Cache Redis** (`allkeys-lru`, persistence off).

### Decision 11: Benchmark Proof Across 4 Setups at 5–10M Rows
- **Why**: Saying "I built a data warehouse" is common; **proving** a 30x–500x `p95` latency reduction on 5–10M rows with apples-to-apples result verification, identical InnoDB buffer pools, and real `EXPLAIN ANALYZE` plans makes a portfolio stand out immediately.
- **The 4 Setups**:
  1. Raw OLTP (`tl_oltp`)
  2. Star Schema (`tl_dw.fact_requests` partitioned + dims)
  3. Star Schema + Summary Tables (`tl_dw.agg_daily_org_model`)
  4. Star Schema + Summary Tables + Versioned Redis Cache-Aside

### Decision 12: Strictly Zero-Code Deep Workbook Format
- **Why we left all 57 files with detailed instructions and zero runnable code**: Reading generated SQL or Python gives an *illusion* of mastery. Writing every DDL, index, locking experiment, hash-diff SCD2 merge, Lua script, and benchmark harness yourself from a senior-level spec builds true muscle memory and lets you defend every single line in an interview.

---

## 5. Your 6-Week Learning Curve

TokenLedger is paced as a smooth ramp from SQL fundamentals to distributed systems & performance engineering:

```mermaid
flowchart LR
    P0["Phase 0\n(Days 1–2)\nDocker, my.cnf,\nredis.conf"]
    W1["Week 1\nOLTP 3NF DDL,\n5-10M Gen, Bulk Load,\nBasic SQL"]
    W2["Week 2\nCTEs, Views/RLS,\nCovering & JSON Indexes,\nACID, Triggers/Procs"]
    W3["Week 3\nWindows, Recursive CTE,\nGap/Next-Key Locks,\nSKIP LOCKED, EXPLAIN"]
    W4["Weeks 4–5\nStar Schema, 3 Facts,\nSCD2 Hash-Diff, Partitioning,\nCross-Container ELT & DQ"]
    W5["Week 5\nAnalytical SQL:\nROLLUP, Cohorts, MoM/YoY,\nGaps & Islands, Percentiles"]
    W6["Weeks 5–6\nAll 7 Redis Features,\nFastAPI, Workers,\n4-Setup Benchmark & Case Study"]

    P0 --> W1 --> W2 --> W3 --> W4 --> W5 --> W6
```

### Week-by-Week Skills & Difficulty Progression

| Phase | Core Skills Unlocked | Difficulty | "Aha!" Moment You Will Experience |
|---|---|---|---|
| **Phase 0** | Docker networking, OLTP vs. DW `my.cnf` tuning, Redis AOF/RDB & eviction trade-offs | Beginner | Seeing why OLTP (`flush_log=1`) and DW (`flush_log=2`, `temptable_max_ram`) are tuned oppositely. |
| **Week 1** | 3NF normalization, `DECIMAL(12,6)` money safety, vectorized NumPy CSV gen, `LOAD DATA LOCAL INFILE`, joins, sargability | Beginner → Early Int. | Loading 5M+ rows in ~60 seconds instead of hours, and watching `YEAR(col)` kill an index. |
| **Week 2** | Composite/covering indexes, JSON `VIRTUAL` generated columns, MySQL 8 row-alias upserts, view-based pseudo-RLS, triggers/procs/events | Intermediate | Seeing `Extra: Using index` (zero base-table lookups) and indexing JSON fields with zero base-table storage cost. |
| **Week 3** | Recursive org-tree CTEs, `ROWS` vs. `RANGE INTERVAL` frames, InnoDB gap/next-key locks, deadlocks, `SKIP LOCKED` queue, `EXPLAIN ANALYZE` | Intermediate → Advanced | Watching Session B's `INSERT` of a *non-existent* row block on a MySQL `REPEATABLE READ` gap lock in `performance_schema.data_locks`! |
| **Weeks 4–5** | Kimball modeling (all 3 fact types), hash-diff SCD2 without `MERGE`, `RANGE COLUMNS` partitioning, watermark overlap windows, SQL DQ firewall | Advanced | Watching historical revenue stay exact across a mid-year model price cut AND running the ETL twice with zero duplicate rows. |
| **Week 5** | `WITH ROLLUP` + `GROUPING()`, `UNION ALL` for `CUBE`/`GROUPING SETS`, cohort NDR (avoiding the `org_sk` vs. `org_id` trap!), gaps-and-islands, `CUME_DIST` percentiles | Advanced | Catching how grouping retention by SCD2 `org_sk` falsely reports upgrading customers as churned! |
| **Weeks 5–6** | Atomic Lua token bucket, Redis Streams + `XAUTOCLAIM`, `HINCRBYFLOAT` + reconciliation, ZSet/HLL/Bitmap, `SET NX PX` lock, Pub/Sub, versioned cache invalidation, `p50/p95/p99` benchmarking | Advanced / Systems | Stopping `mysql-oltp` mid-traffic while `POST /v1/usage` keeps accepting events into Redis Streams, then watching `p95` dashboard latency collapse from seconds to ~1ms! |

---

## 6. Repository Structure & Deliverables Map

Every directory maps cleanly to a layer of the system:

- **Root**: `README.md` (final case study), `ROADMAP.md` (6-week checklist), `PROJECT_OVERVIEW.md` (this guide), `docker-compose.yml`, `Makefile`, `pyproject.toml`, `.env.example`, `.gitignore`.
- **`infra/`**: Custom tuning configs for `mysql_oltp/my.cnf`, `mysql_dw/my.cnf`, and `redis/redis.conf`.
- **`scripts/`**: `generate_data.py` — vectorized synthetic generator producing 5M–10M skewed requests + org trees, price changes, budgets, and invoices.
- **`sql/oltp/`** (`01`–`12`): Weeks 1–3 operational SQL workbooks (DDL → Bulk Load → Basic → Intermediate → Advanced Locks/Queues/Tuning).
- **`sql/dw/`** (`01`–`07`): Weeks 4–5 star schema, staging tables, recursive `dim_date`, hash-diff SCD2, 3 fact loads, summary table refresh, and 8-check DQ suite.
- **`sql/analytics/`** (`01`–`04`): Week 5 analytical SQL suite (`ROLLUP`, cohorts/NDR, MoM/YoY/running totals, top-N/gaps-and-islands/pivots/percentiles).
- **`etl/`**: Thin Python cross-container orchestrator (`config.py`, `db.py`, `lock.py`, `extract.py`, `runner.py`).
- **`redis/lua/`**: Atomic Lua scripts (`token_bucket.lua`, `release_lock.lua`).
- **`app/`**: Thin FastAPI gateway & cached dashboards (`config.py`, `redis_client.py`, `main.py`, `routes/ingest.py`, `routes/dashboard.py`).
- **`workers/`**: Background consumers (`stream_consumer.py`, `alert_subscriber.py`, `invoice_worker.py`).
- **`benchmarks/`**: Apples-to-apples query suite (`queries.sql`) and automated `p50/p95/p99` + `EXPLAIN ANALYZE` runner (`run_benchmark.py`).
- **`docs/`**: Your 5 portfolio deliverables:
  1. `docs/architecture_and_diagrams.md` — ER, Star-Schema, and End-to-End Flow diagrams
  2. `docs/data_dictionary.md` — Complete `tl_oltp` + `tl_dw` data dictionary
  3. `docs/query_catalog.md` — 60-query SQL catalog tagged Basic / Intermediate / Advanced / Analytical
  4. `docs/benchmark_report.md` — 4-setup `p50/p95/p99` report + `EXPLAIN ANALYZE` wins
  5. `docs/mysql_vs_postgres_notes.md` & `docs/redis_operations_guide.md` — Deep engineering trade-off notes feeding your `README.md` case study

---

## 7. How to Work Through TokenLedger

1. **Follow `ROADMAP.md` strictly in order** — each phase builds the data, indexes, or tables the next phase relies on.
2. **Read each file's full comment header before writing a single line** — every file tells you exact table/function specs, MySQL 8 / Redis traps to avoid, and how to prove your implementation works.
3. **Never skip the "Try Breaking It" experiments** — intentionally triggering a gap lock, a failed DQ check, a Redis Stream worker crash, or a cache version bump is where real engineering judgment is built.
4. **Update `docs/` as you go** — log queries in `docs/query_catalog.md` at the end of each week instead of waiting until Week 6!
