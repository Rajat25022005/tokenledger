# ==============================================================================
# FILE: app/redis_client.py
# PHASE: Weeks 5–6 — Unified Redis Data-Structure & Caching Service
# LAYER: Redis Integration (Write Protection + Read Acceleration + Real-Time Analytics)
# DEPENDENCIES: app/config.py, redis/lua/token_bucket.lua
# ==============================================================================
#
# GOAL
# ----
# Encapsulate ALL 7 Redis patterns required by TokenLedger inside one clean,
# well-documented `TokenLedgerRedis` wrapper class with consistent key naming
# conventions, connection pooling, and zero `KEYS *` anti-patterns.
#
# KEY NAMING CONVENTION (DOCUMENT THIS IN `docs/redis_operations_guide.md`!)
# --------------------------------------------------------------------------
# Prefix every key with `tl:` and structure hierarchically:
#   - Rate limiter bucket:     `tl:rl:key:{api_key_id}`                (Hash + TTL)
#   - Usage ingestion stream:  `tl:stream:usage_events`                (Stream)
#   - Dashboard cache version: `tl:dw:cache_version`                   (String int, NO TTL)
#   - Dashboard cached query:  `tl:dw:v{ver}:{endpoint}:{params_hash}` (String JSON + TTL)
#   - Exact-match LLM cache:   `tl:llm:exact:{model_code}:{sha256}`    (String JSON + TTL)
#   - Live daily org spend:    `tl:live_spend:{YYYY-MM-DD}`            (Hash: org_id -> float)
#   - Alert dedup guard:       `tl:alert_sent:{YYYY-MM-DD}:{org_id}:{80|100}` (String + 26h TTL)
#   - Top-spender leaderboard: `tl:zset:top_spenders:{YYYY-MM}`        (Sorted Set)
#   - Approx unique users:     `tl:hll:unique_users:{YYYY-MM-DD}`      (HyperLogLog)
#   - Daily active users:      `tl:bitmap:dau:{YYYY-MM-DD}`            (Bitmap, bit = user_id)
#   - Budget alert channel:    `tl:alerts:budget:{org_id}`             (Pub/Sub channel)
#
# EXACT SPECIFICATION — METHODS TO IMPLEMENT ON `TokenLedgerRedis`
# ----------------------------------------------------------------
# 1. Connection Pool & Lua Registration (`__init__`):
#    - Initialize `redis.ConnectionPool` (`decode_responses=True`, timeouts set).
#    - Pre-register `redis/lua/token_bucket.lua` via `client.register_script(...)`
#      so calls automatically use `EVALSHA`!
#
# 2. Atomic Rate Limiter (`check_rate_limit(api_key_id, capacity, refill_per_sec, tokens=1)`):
#    - Calls the registered Lua script and returns a typed result
#      `(allowed: bool, remaining: int, retry_after_ms: int)`.
#
# 3. Redis Streams Producer (`enqueue_usage_event(event_dict: dict) -> str`):
#    - Calls `XADD tl:stream:usage_events MAXLEN ~ <stream_maxlen> * <fields>`.
#    - Returns the generated Stream entry ID (e.g., `"1735000000123-0"`).
#    - Note: Redis Streams store flat string key-value pairs; serialize nested
#      `metadata` dict to a compact JSON string before `XADD`!
#
# 4. Versioned Cache-Aside for Warehouse Queries:
#    - `get_cache_version() -> int`: reads `tl:dw:cache_version` (default `1` if unset).
#    - `bump_cache_version() -> int`: `INCR tl:dw:cache_version` (called by ETL!).
#    - `build_dashboard_cache_key(endpoint: str, params: dict) -> str`:
#      canonicalizes sorted JSON of `params`, hashes with SHA-256 (16 hex chars),
#      embeds current `v{ver}`.
#    - `get_cached_dashboard(endpoint, params) -> dict | None`
#    - `set_cached_dashboard(endpoint, params, payload, ttl_sec) -> None`:
#      stores JSON string with `EX ttl_sec` (+ small random jitter ±10% to prevent
#      synchronized TTL cache stampedes!).
#
# 5. Exact-Match LLM Response Cache (`String + TTL`):
#    - `compute_prompt_hash(model_code: str, prompt: str, temperature: float) -> str`:
#      ONLY cache deterministic requests (e.g., `temperature == 0` or normalized prompt).
#    - `get_llm_cached_response(model_code, prompt_hash) -> dict | None`
#    - `set_llm_cached_response(model_code, prompt_hash, response_payload, ttl_sec)`
#
# 6. Live Spend Counters (`HINCRBYFLOAT`) & Budget Alert Pub/Sub (`PUBLISH`):
#    - `increment_live_spend(org_id: int, date_str: str, cost_usd: float) -> float`:
#      * Calls `HINCRBYFLOAT tl:live_spend:{date_str} {org_id} {cost_usd}`.
#      * Returns the updated live daily spend float.
#    - `get_live_spend(org_id: int, date_str: str) -> float`: `HGET` (default `0.0`).
#    - `reconcile_live_spend(date_str: str, authoritative_map: dict[int, float]) -> dict`:
#      * Compares Redis live spend against `tl_dw` / `tl_oltp` ground truth,
#        returns drift report, and overwrites drifted fields via `HSET` pipeline!
#    - `publish_budget_alert(org_id: int, date_str: str, threshold_pct: int, spend: float, limit: float) -> bool`:
#      * First guard against alert storms using `SET tl:alert_sent:{date}:{org}:{threshold} 1 NX EX 93600`!
#      * ONLY if `SET NX` succeeds (first time crossing 80% or 100% today!),
#        `PUBLISH` a JSON event to `tl:alerts:budget:{org_id}` (and global
#        `tl:alerts:budget:all` so `workers/alert_subscriber.py` can subscribe cleanly!).
#
# 7. Real-Time Analytics Structures (Pipeline all 3 in ONE round-trip!):
#    - `record_realtime_metrics(org_id: int, user_id: int, cost_usd: float, dt: date)`:
#      Use `redis.pipeline(transaction=False)` to batch:
#      a) **Sorted Set** (`ZINCRBY tl:zset:top_spenders:{YYYY-MM} {cost_usd} {org_id}`)
#      b) **HyperLogLog** (`PFADD tl:hll:unique_users:{YYYY-MM-DD} {user_id}`)
#      c) **Bitmap** (`SETBIT tl:bitmap:dau:{YYYY-MM-DD} {user_id} 1`)
#    - Read helpers:
#      * `get_top_spenders(year_month: str, top_n: int = 10)` -> `ZREVRANGE ... WITHSCORES`
#      * `get_approx_unique_users(date_strs: list[str]) -> int` -> `PFCOUNT` (note:
#        `PFCOUNT` accepts MULTIPLE daily HLL keys to compute multi-day union
#        unique users in O(1) memory with ~0.81% standard error!)
#      * `get_dau_bitmap_count(date_str: str) -> int` -> `BITCOUNT`
#      * `get_retained_users_bitmap(day1: str, day2: str) -> int` -> `BITOP AND`
#        into a short-TTL temp key + `BITCOUNT` (exact 2-day user retention in <1ms!).
#
# REDIS GOTCHAS
# -------------
# - **Bitmap memory trap**: `SETBIT key offset 1` allocates memory proportional
#   to the LARGEST `user_id` offset (`user_id = 1,000,000,000` allocates 125 MB
#   even for 1 user!). Our `user_id`s are compact auto-increment integers (1..10,000),
#   so a daily bitmap takes only ~1.25 KB! Document this exact trade-off vs. HLL
#   (always fixed 12 KB regardless of ID sparsity or cardinality!).
# - **`HINCRBYFLOAT` IEEE-754 floating-point drift**: Tiny binary float rounding
#   errors accumulate over millions of micro-dollar increments (`0.000015`). That's
#   precisely WHY Redis live spend is for *fast approximate real-time guardrails*
#   and gets reconciled against MySQL `DECIMAL(12,6)` after each ETL run!
# - **Pub/Sub is fire-and-forget**: If `workers/alert_subscriber.py` is offline
#   when `PUBLISH` runs, that alert message is lost forever! Contrast this with
#   Redis Streams (durable consumer groups + PEL) in your README & Redis guide!
#
# VERIFICATION CHECKLIST
# ----------------------
# - Unit-test each of the 7 Redis features against your live Redis container.
# - Verify `PFCOUNT` across 7 days matches `COUNT(DISTINCT user_id)` within ~1–2%.
# - Verify `SET NX` alert dedup prevents firing 500 Pub/Sub alerts when an org
#   makes 500 requests after crossing 80% budget.
#
# INTERVIEW TALKING POINT
# -----------------------
# Comparing exact Bitmaps (1 bit/user, supports `BITOP AND/OR` for exact D1/D7
# retention, requires dense integer IDs) vs. HyperLogLog (fixed 12 KB for
# billions of arbitrary string UUIDs, 0.81% error, supports `PFMERGE`/`PFCOUNT`
# union but NOT intersection!).
# ==============================================================================
