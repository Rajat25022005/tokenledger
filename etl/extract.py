# ==============================================================================
# FILE: etl/extract.py
# PHASE: Week 4 — High-Water-Mark Cross-Container Extractor (OLTP -> DW Staging)
# LAYER: ETL Orchestration (Thin Python)
# DEPENDENCIES: etl/config.py, etl/db.py, sql/dw/02_staging_tables_ddl.sql
# ==============================================================================
#
# GOAL
# ----
# Read current watermarks from `tl_dw.etl_watermarks`, extract ONLY changed/new
# rows from `tl_oltp` (Container 1, `:3306`) using an overlap safety window,
# write temporary delimited staging files to `data/staging/`, and bulk-load them
# into `tl_dw.stg_*` (Container 2, `:3307`) via `LOAD DATA LOCAL INFILE`.
#
# KEEP PYTHON THIN: Zero business transformations, zero SCD2 comparisons, and
# zero aggregations here — Python ONLY moves raw/minimally-flattened slices
# across the container boundary!
#
# EXACT SPECIFICATION — EXTRACT FUNCTIONS TO IMPLEMENT
# ----------------------------------------------------
# 1. `get_watermark(dw_conn, pipeline_name: str) -> tuple[datetime, int]`:
#    - Reads `(last_watermark_ts, last_watermark_id)` from `tl_dw.etl_watermarks`.
#    - If no row exists yet (first-ever run / initial backfill), returns
#      `(datetime(1970, 1, 1), 0)`.
#
# 2. `compute_extract_window(last_wm_ts: datetime, upper_bound_ts: datetime, overlap_minutes: int) -> tuple[datetime, datetime]`:
#    - Computes `window_start = max(1970-01-01, last_wm_ts - timedelta(minutes=overlap_minutes))`.
#    - Sets explicit `window_end = upper_bound_ts` (captured ONCE from OLTP
#      `SELECT NOW(3)` at batch start so every table in the run shares a
#      consistent upper cut-off!).
#    - WHY the overlap window? Suppose Transaction A got `created_at = 10:00:00`
#      and committed at `10:00:04`, while the ETL queried `created_at <= 10:00:02`
#      at `10:00:02` (so A wasn't visible yet!). Without a 5-minute lookback, A
#      would be skipped forever! With the lookback + idempotent SQL loads in `tl_dw`,
#      A is caught cleanly on the next run and duplicates are safely ignored!
#
# 3. `truncate_staging_tables(dw_conn) -> None`:
#    - Truncates all 8 `stg_*` tables in `tl_dw` at the start of each batch.
#
# 4. Dimension Extracts (small tables — fast full-or-delta extract):
#    - `extract_request_statuses(oltp_conn, dw_conn, staging_dir)`: full tiny lookup.
#    - `extract_organizations(oltp_conn, dw_conn, staging_dir)`:
#      * Run the Recursive CTE on `tl_oltp.organizations` joined with `plans` to
#        compute `root_org_id`, `org_depth`, `org_path` alongside org attributes!
#        (Because org count is ~500–5,000, extracting the full flattened org tree
#        takes < 50ms and automatically propagates parent moves to ALL children!)
#    - `extract_models(oltp_conn, dw_conn, staging_dir, is_initial_load: bool)`:
#      * On initial load: extract from `models` JOIN `model_pricing_history` so
#        `dim_model` receives EVERY historical price slice!
#      * On incremental load: extract from `models` (hash-diff SQL detects any
#        new price change automatically!).
#    - `extract_users(...)` & `extract_api_keys(...)`: extract rows where
#      `updated_at >= window_start AND updated_at <= window_end`.
#
# 5. Fact Extracts (HIGH-VOLUME — MUST STREAM / CHUNK!):
#    - `extract_llm_requests(oltp_conn, dw_conn, staging_dir, window_start, window_end, batch_size)`:
#      * Extract from `tl_oltp.llm_requests` where `created_at >= window_start AND
#        created_at <= window_end` (hits `idx_req_created_id`!).
#      * Extract `COALESCE(meta_region, 'unknown')` directly from the generated
#        column so `stg_llm_requests` gets clean scalar `region`!
#      * Stream via `SSCursor` (or chunk by `request_id` ranges of `batch_size`
#        e.g., 250,000 rows) writing chunk CSVs with `\N` for NULLs and loading
#        each chunk into `stg_llm_requests` (or loading directly per chunk and
#        calling `05_etl_fact_loads.sql` per 1M-row backfill chunk so initial 10M
#        backfill never blows disk or InnoDB undo!).
#      * Return `(rows_extracted, max_created_at, max_request_id)`.
#    - `extract_org_daily_budgets(...)`: extract rows where `updated_at BETWEEN
#      window_start AND window_end`.
#    - `extract_invoices(...)`: extract rows where `updated_at BETWEEN
#      window_start AND window_end` (automatically catches draft -> issued -> paid
#      transitions!).
#
# 6. `cleanup_staging_files(staging_dir)` — delete temp CSVs after load (optional
#    flag `--keep-staging-files` for debugging).
#
# GOTCHAS
# -------
# - **Clock skew between containers / host**: Always take `upper_bound_ts` from
#   `SELECT NOW(3)` on `mysql-oltp` (NEVER `datetime.now()` on your laptop!), so
#   your watermark clock matches the OLTP `created_at`/`updated_at` clock!
# - **Child orgs when a parent org moves**: If a Level-1 department changes its
#   `parent_org_id`, its Level-2 child teams' `updated_at` didn't change, yet
#   their `org_path` and `root_org_id` DID change! Extracting the full org tree
#   (via recursive CTE) solves this cleanly without stale hierarchy paths!
#
# VERIFICATION CHECKLIST
# ----------------------
# - Test incremental extract after inserting 10 new requests in `tl_oltp` ->
#   verify ONLY the recent overlap slice (not all 5M rows!) is extracted into
#   `stg_llm_requests`.
# - Verify peak Python RSS memory stays low (< 200 MB) even during initial 5–10M
#   row backfill.
#
# INTERVIEW TALKING POINT
# -----------------------
# Explaining the **uncommitted-transaction watermark hole** (why strict
# `created_at > last_watermark` silently loses in-flight rows that committed
# out-of-order) and solving it with a **lookback overlap window + idempotent
# destination load** is a classic Staff Data Engineer interview question!
# ==============================================================================
