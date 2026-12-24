# ==============================================================================
# FILE: etl/db.py
# PHASE: Week 4 — Dual-Container MySQL Connection & SQL Execution Helper
# LAYER: ETL Orchestration (Thin Python)
# DEPENDENCIES: etl/config.py, pyproject.toml (`pymysql` or `mysql-connector-python`)
# ==============================================================================
#
# GOAL
# ----
# Provide clean context-managed connections to BOTH `mysql-oltp` (:3306) and
# `mysql-dw` (:3307), plus thin helpers to execute `.sql` transformation scripts
# and fast `LOAD DATA LOCAL INFILE` staging loads — keeping ALL transformation
# logic inside SQL files rather than Python!
#
# EXACT SPECIFICATION — FUNCTIONS / CLASSES TO IMPLEMENT
# ------------------------------------------------------
# 1. `get_oltp_connection(settings: ETLSettings)` (context manager):
#    - Connects to `mysql-oltp` with `autocommit=False`, `charset="utf8mb4"`,
#      and an optional server-side streaming cursor (`pymysql.cursors.SSCursor`)
#      for extracting millions of rows without blowing up Python RAM!
#
# 2. `get_dw_connection(settings: ETLSettings)` (context manager):
#    - Connects to `mysql-dw` with `local_infile=True` (CRITICAL for loading
#      staging CSVs!), `autocommit=False`, `charset="utf8mb4"`, and
#      `client_flag=CLIENT.MULTI_STATEMENTS` (ONLY if running multi-statement SQL
#      files — or parse & execute statements cleanly one by one for better error
#      line reporting!).
#
# 3. `execute_sql_file(conn, sql_path: Path, session_vars: dict | None = None) -> None`:
#    - Optionally sets MySQL session variables (e.g., `SET @batch_ts = %s;`)
#      BEFORE executing the `.sql` file so `04_etl_scd2_dimensions.sql` and
#      `05_etl_fact_loads.sql` share the exact same `@batch_ts`!
#    - Strips comments / splits statements safely (watch out for semicolons
#      inside string literals or `DELIMITER $$` blocks if you use stored procs!).
#    - Logs each step's execution time and `cursor.rowcount`.
#    - Rolls back on any exception and re-raises with the failing filename and
#      statement preview.
#
# 4. `bulk_load_csv_to_staging(dw_conn, table_name: str, csv_path: Path, columns: list[str]) -> int`:
#    - Executes `LOAD DATA LOCAL INFILE %s INTO TABLE <table_name> ...` using
#      the exact delimiter/null-escape format written by `etl/extract.py`.
#    - Immediately checks `SHOW WARNINGS;` and raises an error if warning count > 0!
#    - Returns total rows loaded.
#
# MYSQL 8 / PYTHON GOTCHAS
# ------------------------
# - **SSCursor (Unbuffered Streaming Cursor)**: When doing the initial backfill
#   of 5M–10M rows from `tl_oltp.llm_requests`, a normal client-buffered cursor
#   tries to fetch ALL 10M rows into Python RAM before returning row 1 (OOM!).
#   Use `SSCursor` (or chunk by `request_id` / `created_at` ranges of 250K rows)
#   to keep Python memory flat under ~50 MB!
# - **PyMySQL `local_infile=True`**: Even when `my.cnf` has `local_infile=1`,
#   PyMySQL disables client-side local infile by default for security — you MUST
#   pass `local_infile=True` in `pymysql.connect(...)`!
# - **Never f-string untrusted values into SQL**: Validate `table_name` and
#   `columns` against an explicit allowlist of staging tables before formatting
#   identifiers; always bind data values with `%s` parameters.
#
# VERIFICATION CHECKLIST
# ----------------------
# - Write a quick smoke check verifying `SELECT @@hostname, DATABASE()` returns
#   two different container hostnames and schemas (`tl_oltp` vs. `tl_dw`).
# - Confirm `bulk_load_csv_to_staging` loads a 10-row test CSV into a staging
#   table with 0 warnings.
# ==============================================================================
