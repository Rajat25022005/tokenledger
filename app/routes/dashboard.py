# ==============================================================================
# FILE: app/routes/dashboard.py
# PHASE: Weeks 5–6 — Analytics Dashboard API (Versioned Cache-Aside + Live Redis)
# LAYER: Thin FastAPI Layer -> Redis Cache-Aside -> MySQL DW (`tl_dw`)
# DEPENDENCIES: app/redis_client.py, sql/dw/06_etl_summary_tables.sql,
#               benchmarks/queries.sql
# ==============================================================================
#
# GOAL
# ----
# Expose fast customer & internal analytics dashboard endpoints backed by:
#   1. **Versioned Redis Cache-Aside** (`String + TTL`, keyed with `tl:dw:cache_version`)
#      in front of `tl_dw` (`agg_daily_org_model`, `fact_org_budget_daily`,
#      `fact_invoice_lifecycle`), filling the gap left by MySQL 8 removing its
#      built-in query cache!
#   2. **Live Redis Data Structures** (Sorted Set top-spender leaderboard,
#      HyperLogLog approximate unique users, Bitmap DAU & D1 retention).
#
# EXACT SPECIFICATION — ENDPOINTS TO IMPLEMENT
# --------------------------------------------
# Helper decorator/function `cached_dw_query(endpoint_name, params, sql_runner, ttl_sec)`:
#   1. Check `redis.get_cached_dashboard(endpoint_name, params)`.
#   2. On **HIT**: set response headers `X-Cache: HIT`, `X-Cache-Version: v{ver}`,
#      return cached payload immediately (zero MySQL queries!).
#   3. On **MISS**: execute parameterized read-only SQL against `mysql-dw` (:3307),
#      serialize JSON (converting `Decimal` -> `float`/`str` and `date` -> ISO str!),
#      write to Redis via `set_cached_dashboard(...)`, set `X-Cache: MISS`, return.
#
# Warehouse-Backed Cached Endpoints (all validate query params via Pydantic/FastAPI):
#   1. `GET /v1/dashboard/spend/daily`
#      - Params: `start_date`, `end_date`, optional `org_id`, optional `plan_code`.
#      - Queries `tl_dw.agg_daily_org_model` joined to `dim_date`, `dim_org`, `dim_model`.
#      - Returns daily spend, request count, token totals, cache hit rate, weighted avg latency.
#
#   2. `GET /v1/dashboard/models/breakdown`
#      - Params: `start_date`, `end_date`, optional `org_id`.
#      - Queries `agg_daily_org_model` + `dim_model` for spend & token share per model/provider.
#
#   3. `GET /v1/dashboard/budgets/status`
#      - Params: `budget_date` (or date range), `only_over_budget: bool = False`.
#      - Queries `tl_dw.fact_org_budget_daily` + `dim_org` + `dim_date`.
#
#   4. `GET /v1/dashboard/invoices/lifecycle`
#      - Params: `billing_month` (e.g., `'2026-01'`).
#      - Queries `tl_dw.fact_invoice_lifecycle` + `dim_org` returning stage counts
#        (draft/issued/overdue/paid), total invoiced vs. collected, avg `days_to_pay`.
#
#   5. `GET /v1/dashboard/cohorts/retention`
#      - Queries the monthly org retention & NDR matrix against `tl_dw` (expensive
#        query — huge benefit from versioned cache-aside!).
#
# Real-Time Redis Endpoints (Zero MySQL Queries — Sub-Millisecond!):
#   6. `GET /v1/dashboard/realtime/top-spenders`
#      - Params: `year_month` (default current month), `limit = 10`.
#      - Reads `redis.get_top_spenders(year_month, limit)` (Sorted Set `ZREVRANGE`).
#
#   7. `GET /v1/dashboard/realtime/active-users`
#      - Params: `start_date`, `end_date`.
#      - Returns BOTH:
#        * Exact daily active users per day from **Bitmap** (`BITCOUNT`)
#        * Multi-day union approximate unique users from **HyperLogLog** (`PFCOUNT`)
#        * Optional D1 retention count (`BITOP AND` between two consecutive days).
#
# GOTCHAS
# -------
# - **JSON serialization of MySQL types**: `pymysql` returns `Decimal` and
#   `datetime.date` objects, which `json.dumps` rejects with `TypeError`! Write
#   a clean custom JSON encoder (convert `Decimal` to string or `float` consistently,
#   and `date`/`datetime` to `.isoformat()`).
# - **Why MySQL 8 removed its Query Cache** (great talking point for this file!):
#   MySQL's old query cache held a single global mutex and invalidated EVERY
#   cached query touching a table on ANY single-row `INSERT` — causing brutal
#   contention on multi-core servers. Application-level versioned Redis cache-aside
#   in front of an ETL-refreshed DW avoids invalidation storms completely because
#   `tl_dw` only mutates at controlled ETL boundaries!
#
# VERIFICATION CHECKLIST
# ----------------------
# 1. Call `GET /v1/dashboard/spend/daily?start_date=2026-01-01&end_date=2026-03-31`
#    twice with `curl -i`:
#    - Call 1: `X-Cache: MISS`, `X-Cache-Version: v1`, ~10–40ms.
#    - Call 2: `X-Cache: HIT`, `X-Cache-Version: v1`, ~1–2ms.
# 2. Run `python -m etl.runner` (which bumps `tl:dw:cache_version` to `2`).
# 3. Call the exact same URL again -> `X-Cache: MISS`, `X-Cache-Version: v2`
#    (fresh warehouse data served immediately without ever calling `FLUSHDB` or `KEYS *`!).
# ==============================================================================
