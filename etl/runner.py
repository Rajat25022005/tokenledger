# ==============================================================================
# FILE: etl/runner.py
# PHASE: Weeks 4–6 — End-to-End SQL-First ETL Orchestrator
# LAYER: ETL Orchestration (Thin Python CLI Entrypoint)
# DEPENDENCIES: etl/config.py, etl/db.py, etl/lock.py, etl/extract.py,
#               sql/dw/04_etl_scd2_dimensions.sql .. 07_data_quality_checks.sql
# ==============================================================================
#
# GOAL
# ----
# Orchestrate one complete, atomic-feeling, observable, idempotent incremental
# ETL cycle from `tl_oltp` (Container 1) to `tl_dw` (Container 2), guarded by
# a Redis distributed lock, verified by automated SQL DQ checks, followed by
# versioned Redis cache invalidation and live-counter reconciliation.
#
# EXACT SPECIFICATION — ORCHESTRATION LIFECYCLE (9 STEPS)
# -------------------------------------------------------
# Expose a CLI entrypoint (`python -m etl.runner [--full-backfill] [--dry-run]`):
#
# Step 1: Load Config & Acquire Distributed Lock (`etl/lock.py`)
#   - Wrap the entire run in `with RedisDistributedLock(redis, settings.lock_key, settings.lock_ttl_ms):`.
#   - If lock contention occurs, log cleanly and exit with non-zero (or distinct) code.
#
# Step 2: Open `etl_run_log` Entry (`status = 'running'`)
#   - Insert a new row into `tl_dw.etl_run_log (started_at, status)` and commit
#     immediately so monitoring can see an in-progress run even if the process dies!
#   - Capture `run_id`.
#
# Step 3: Capture OLTP Consistent Upper Watermark
#   - Query `SELECT NOW(3)` from `mysql-oltp` as `batch_ts`.
#
# Step 4: Extract Delta Slices from OLTP -> `tl_dw.stg_*` (`etl/extract.py`)
#   - Truncate staging tables.
#   - Extract all 5 dimensions + 3 fact sources (for initial 5M–10M backfill,
#     loop in clean monthly or 1M-row chunks through Steps 4 & 5 so memory and
#     InnoDB undo stay tiny!).
#   - Record `rows_extracted_requests`.
#
# Step 5: Execute Pure-SQL Warehouse Transformations (`etl/db.py`)
#   - Pass `session_vars={"batch_ts": batch_ts}` and execute in strict order:
#     1. `sql/dw/04_etl_scd2_dimensions.sql` (dims MUST run before facts!)
#     2. `sql/dw/05_etl_fact_loads.sql` (transaction, periodic, accumulating facts)
#     3. `sql/dw/06_etl_summary_tables.sql` (incremental refresh of `agg_daily_org_model`)
#   - Capture counts of newly added `dim_org` / `dim_model` versions and loaded facts.
#
# Step 6: Run Automated Data Quality Gate (`sql/dw/07_data_quality_checks.sql`)
#   - Fetch OLTP reconciliation totals `(COUNT(*), SUM(cost_usd))` up to `batch_ts`
#     from `tl_oltp.llm_requests`.
#   - Execute all 8 DQ checks against `tl_dw` and print a clean pass/fail summary table.
#   - **FAIL CLOSED**: If ANY DQ check returns `FAIL`:
#     * Do NOT advance `etl_watermarks`!
#     * Do NOT bump the Redis cache version key!
#     * Update `etl_run_log` (`status = 'dq_failed'`, `dq_passed = 0`, `error_message = ...`).
#     * Raise / exit non-zero!
#
# Step 7: Advance `tl_dw.etl_watermarks`
#   - Upsert new `(last_watermark_ts = batch_ts, last_watermark_id = max_id)` for
#     each pipeline (`fact_requests`, `dim_org`, `dim_model`, `fact_budgets`, `fact_invoices`).
#
# Step 8: Post-ETL Redis Hooks (Week 6 Integration!)
#   - **Versioned Cache Invalidation**: Execute `new_ver = redis.incr(settings.cache_version_key)`.
#     Because every dashboard cache key embeds `v{cache_version}` (e.g.,
#     `tl:dw:v14:org_spend:...`), bumping this single integer instantly invalidates
#     ALL stale dashboard entries in O(1) — zero `KEYS *` scans! Old keys simply
#     expire via their TTL!
#   - **Live Spend Counter Reconciliation**: Compare Redis live spend hash
#     (`tl:live_spend:{today}`) against authoritative `tl_dw.fact_org_budget_daily`
#     (or `tl_oltp.org_daily_budgets`), log any drift > $0.01, and reconcile/reset
#     drifted counters so near-real-time Redis budget enforcement stays accurate!
#
# Step 9: Finalize `etl_run_log` & Release Lock
#   - Update `etl_run_log` (`finished_at = NOW(3)`, `status = 'success'`,
#     `dq_passed = 1`, `cache_version_bumped_to = new_ver`, row counts).
#   - On any unhandled exception in Steps 3–8, catch it, update `etl_run_log`
#     with `status = 'failed'` and truncated traceback, and re-raise (lock still
#     releases cleanly via context manager `__exit__`!).
#
# VERIFICATION & "TRY BREAKING IT" EXPERIMENTS
# --------------------------------------------
# 1. Run `python -m etl.runner` on initial 5M–10M rows -> inspect `etl_run_log`
#    and confirm `status = 'success'`, `dq_passed = 1`.
# 2. Immediately run `python -m etl.runner` a SECOND time -> confirm 0 duplicate
#    rows, 0 spurious SCD2 versions, `cache_version` bumped cleanly, runtime < 2s!
# 3. Run two `python -m etl.runner` terminals simultaneously -> confirm one
#    succeeds and the other aborts immediately due to Redis `SET NX PX` lock!
#
# INTERVIEW TALKING POINT
# -----------------------
# Explain the **versioned-key O(1) cache invalidation pattern**: calling `KEYS *`
# + `DEL` in Redis blocks the single-threaded event loop in production; bumping
# a single integer key (`INCR tl:dw:cache_version`) after DQ passes gives atomic,
# instantaneous, lock-free cache invalidation across thousands of cached queries!
# ==============================================================================
