# ==============================================================================
# FILE: app/main.py
# PHASE: Weeks 5–6 — Thin FastAPI Application Entrypoint
# LAYER: Thin FastAPI Layer (Ingestion + Dashboards + Health)
# DEPENDENCIES: app/config.py, app/redis_client.py, app/routes/ingest.py,
#               app/routes/dashboard.py
# ==============================================================================
#
# GOAL
# ----
# Wire up a clean, minimal FastAPI service that demonstrates both sides of the
# TokenLedger architecture:
#   - Write path (`/v1/usage`) protected by Redis (Lua rate limit, live budget
#     check, exact-match LLM cache, Redis Streams buffer)
#   - Read path (`/v1/dashboard/*`) accelerated by versioned Redis cache-aside
#     in front of `tl_dw` (`agg_daily_org_model` & star schema) + real-time Redis
#     analytics endpoints.
#
# EXACT SPECIFICATION — COMPONENTS TO IMPLEMENT
# ---------------------------------------------
# 1. FastAPI `lifespan` async context manager:
#    - Startup:
#      * Load `AppSettings` (`app/config.py`)
#      * Instantiate `TokenLedgerRedis` and verify `PING`
#      * Initialize lightweight DB connection helpers/pools for `mysql-dw`
#        (and `mysql-oltp` read-only lookup)
#      * Store handles on `app.state` so route dependencies inject them cleanly.
#    - Shutdown:
#      * Gracefully close Redis connection pool and MySQL pools.
#
# 2. Routers to include:
#    - `app.include_router(ingest_router, prefix="/v1", tags=["ingestion"])`
#    - `app.include_router(dashboard_router, prefix="/v1/dashboard", tags=["dashboards"])`
#
# 3. Health & Readiness Endpoint (`GET /health`):
#    - Pings Redis, `mysql-oltp`, and `mysql-dw`, returning component status JSON
#      plus the current `dw_cache_version` and `stream_length` (`XLEN`).
#
# 4. Response Timing Header Middleware (Super helpful for demos!):
#    - Add a tiny HTTP middleware measuring request latency in ms and attaching
#      `X-Process-Time-Ms` (and let dashboard routes attach `X-Cache: HIT|MISS`
#      and `X-Cache-Version: v{N}`) so you can visually watch responses drop from
#      180ms (`MISS`) to 1.5ms (`HIT`) in `curl -i`!
#
# VERIFICATION CHECKLIST
# ----------------------
# - Start via `uvicorn app.main:app --reload`.
# - Call `GET /health` and confirm all 3 backends report `ok`.
# - Open `/docs` (Swagger UI) and inspect all ingestion & dashboard schemas.
# ==============================================================================
