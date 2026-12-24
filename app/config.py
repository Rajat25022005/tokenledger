# ==============================================================================
# FILE: app/config.py
# PHASE: Weeks 5–6 — FastAPI & Redis Runtime Configuration
# LAYER: Thin FastAPI Application Layer
# DEPENDENCIES: .env, pyproject.toml (`pydantic-settings`)
# ==============================================================================
#
# GOAL
# ----
# Provide typed runtime configuration for the FastAPI application, connecting to:
#   - `redis` (:6379) for rate limiting, live counters, Streams, caching, Pub/Sub
#   - `mysql-dw` (:3307) for analytical dashboard queries (read-only path!)
#   - `mysql-oltp` (:3306) ONLY for API-key auth/metadata lookup (or cache it!)
#     and raw-OLTP comparison routes if exposed for benchmarking.
#
# EXACT SPECIFICATION — `AppSettings` FIELDS
# ------------------------------------------
# Define `AppSettings(BaseSettings)` loading from `.env`:
#   - OLTP DB settings (`oltp_host`, `oltp_port`, `oltp_db`, `oltp_user`, `oltp_password`)
#   - DW DB settings (`dw_host`, `dw_port`, `dw_db`, `dw_user`, `dw_password`)
#   - Redis settings (`redis_host`, `redis_port`, `redis_db`, `redis_password`)
#   - Stream settings (`stream_key`, `stream_consumer_group`, `stream_maxlen` —
#     e.g., `MAXLEN ~ 1000000` so the Stream never grows infinitely if consumers stall!)
#   - Rate-limit defaults (`rate_limit_default_capacity`, `rate_limit_default_refill_per_sec`)
#   - Cache settings (`cache_version_key`, `cache_dashboard_ttl_sec`, `cache_llm_exact_ttl_sec`)
#   - Budget alert settings (`budget_alert_channel_prefix`, `budget_warn_pct = 0.80`,
#     `budget_hard_stop_pct = 1.00`)
#   - Path to `redis/lua/token_bucket.lua`.
#
# Provide a cached singleton getter `@lru_cache def get_settings() -> AppSettings`.
#
# ARCHITECTURAL NOTE
# ------------------
# Notice the clean separation: `app/routes/ingest.py` NEVER writes directly to
# `mysql-oltp`! It validates & rate-limits via Redis, then pushes to the Redis
# Stream (`XADD`) so MySQL OLTP is completely insulated from sudden traffic spikes!
# ==============================================================================
