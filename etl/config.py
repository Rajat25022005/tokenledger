# ==============================================================================
# FILE: etl/config.py
# PHASE: Week 4 — Cross-Container ETL Configuration
# LAYER: ETL Orchestration (Thin Python)
# DEPENDENCIES: .env, pyproject.toml (`pydantic-settings`)
# ==============================================================================
#
# GOAL
# ----
# Centralize all typed configuration settings for the ETL pipeline: OLTP MySQL
# connection (:3306), DW MySQL connection (:3307), Redis connection (:6379),
# distributed lock TTL, overlap window minutes, batch sizes, and SQL script paths.
#
# EXACT SPECIFICATION — CONFIG CONTRACT TO IMPLEMENT
# --------------------------------------------------
# 1. Define an `ETLSettings` class (e.g., subclassing `pydantic_settings.BaseSettings`
#    or a frozen `dataclass` reading `os.environ` via `python-dotenv`):
#    - OLTP MySQL fields: `oltp_host`, `oltp_port`, `oltp_db`, `oltp_user`, `oltp_password`
#    - DW MySQL fields: `dw_host`, `dw_port`, `dw_db`, `dw_user`, `dw_password`
#    - Redis fields: `redis_host`, `redis_port`, `redis_db`, `redis_password`
#    - ETL tuning fields:
#      * `lock_key` (default `"tl:lock:etl"`)
#      * `lock_ttl_ms` (default `300_000`)
#      * `overlap_minutes` (default `5` — lookback window to catch late commits)
#      * `extract_batch_size` (default `50_000`)
#      * `staging_dir` (`Path("./data/staging")`)
#      * `sql_dw_dir` (`Path("./sql/dw")`)
#      * `cache_version_key` (default `"tl:dw:cache_version"`)
#
# 2. Add a sanity validator ensuring:
#    - `(oltp_host, oltp_port, oltp_db) != (dw_host, dw_port, dw_db)` so a
#      misconfigured `.env` can NEVER truncate staging tables on OLTP!
#    - `overlap_minutes >= 0` and `lock_ttl_ms >= 10_000`.
#
# 3. Expose a `load_etl_settings() -> ETLSettings` helper function.
#
# VERIFICATION CHECKLIST
# ----------------------
# - Confirm calling `load_etl_settings()` loads ports `3306` (OLTP) and `3307` (DW).
# - Confirm intentionally setting both ports to `3306` raises a clear validation error.
# ==============================================================================
