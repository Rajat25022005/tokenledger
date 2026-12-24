# ==============================================================================
# FILE: app/routes/ingest.py
# PHASE: Weeks 5–6 — Usage Ingestion Endpoint (Redis-Protected Write Path)
# LAYER: Thin FastAPI Layer -> Redis Write Path
# DEPENDENCIES: app/redis_client.py, redis/lua/token_bucket.lua
# ==============================================================================
#
# GOAL
# ----
# Implement `POST /v1/usage` — the live API metering gateway that protects
# MySQL OLTP from burst writes, enforces per-API-key rate limits atomically,
# checks exact-match LLM cache, enforces near-real-time org budgets with Pub/Sub
# alerting, updates real-time Redis counters, and buffers durable writes into a
# Redis Stream (`202 Accepted`).
#
# EXACT SPECIFICATION — REQUEST/RESPONSE MODELS & 7-STEP PIPELINE
# ---------------------------------------------------------------
# 1. Pydantic Request Schema `UsageEventRequest`:
#    - `request_uuid` (str, optional — auto-generate UUIDv4 if omitted for idempotency)
#    - `org_id` (int), `user_id` (int), `api_key_id` (int), `model_id` (int)
#    - `model_code` (str — e.g., 'gpt-4o-mini')
#    - `prompt_text` (str, optional — used to test exact-match LLM cache!)
#    - `temperature` (float, default 0.0)
#    - `prompt_tokens` (int >= 0), `completion_tokens` (int >= 0), `cached_tokens` (int >= 0)
#    - `cost_usd` (Decimal >= 0 — or compute from cached model pricing table!)
#    - `latency_ms` (int >= 0)
#    - `daily_budget_limit_usd` (float — or look up from cached org metadata!)
#    - `metadata` (dict — e.g., `{"region": "us-east-1", "sdk": "python-1.4"}`)
#
# 2. Exact 7-Step Ingestion Flow inside `POST /v1/usage`:
#    - **Step 1 — Atomic Rate Limit (Lua Token Bucket)**:
#      * Call `redis.check_rate_limit(api_key_id, capacity, refill_per_sec)`.
#      * Attach standard headers `X-RateLimit-Remaining`, `Retry-After`.
#      * If `allowed == False`:
#        - Still optionally log a `status_id = 2 ('rate_limited')` event (cost=0)
#          to the Stream for observability, AND return **HTTP 429 Too Many Requests**!
#
#    - **Step 2 — Exact-Match LLM Response Cache Lookup (`String + TTL`)**:
#      * If `prompt_text` is provided and `temperature == 0`:
#        - Check `redis.get_llm_cached_response(model_code, prompt_hash)`.
#        - If **CACHE HIT**: set `cache_hit = 1`, `cost_usd = 0`, `latency_ms = ~5`,
#          skip upstream cost, still enqueue the usage event (with `cache_hit = 1`)
#          to the Stream so analytics accurately track cache-hit savings!
#        - If **CACHE MISS**: simulate/record response and store in Redis with
#          `CACHE_LLM_EXACT_TTL_SEC`.
#
#    - **Step 3 — Near-Real-Time Budget Guard (`INCRBYFLOAT` / Hash)**:
#      * Read current live daily spend `current_spend = redis.get_live_spend(org_id, today)`.
#      * If `current_spend >= daily_budget_limit_usd` (hard cap reached!):
#        - Publish 100% alert via `redis.publish_budget_alert(...)` (deduped via `SET NX`).
#        - Enqueue a `status_id = 3 ('budget_exceeded')` event (cost=0) to the Stream.
#        - Return **HTTP 402 Payment Required** (or `429` with clear budget error JSON).
#
#    - **Step 4 — Increment Live Spend & Trigger 80% / 100% Pub/Sub Alerts**:
#      * If billable (`cache_hit == 0` and `cost_usd > 0`):
#        - `new_spend = redis.increment_live_spend(org_id, today, float(cost_usd))`
#        - If `new_spend >= 0.80 * daily_budget_limit_usd`:
#          call `redis.publish_budget_alert(org_id, today, 80, new_spend, limit)`.
#        - If `new_spend >= 1.00 * daily_budget_limit_usd`:
#          call `redis.publish_budget_alert(org_id, today, 100, new_spend, limit)`.
#
#    - **Step 5 — Update Real-Time Redis Analytics (Pipelined)**:
#      * Call `redis.record_realtime_metrics(org_id, user_id, cost_usd, today)`
#        (updates Sorted Set leaderboard, HyperLogLog unique users, and DAU Bitmap).
#
#    - **Step 6 — Buffer Durable Usage Event into Redis Stream (`XADD`)**:
#      * Call `stream_id = redis.enqueue_usage_event(event_payload)`.
#      * Notice: MySQL OLTP was NEVER touched synchronously during this request!
#
#    - **Step 7 — Return `202 Accepted`**:
#      * Return JSON: `{status: "accepted", request_uuid, stream_id, cache_hit,
#        live_daily_spend_usd, rate_limit_remaining}`.
#
# GOTCHAS
# -------
# - **Race condition note on Step 3 + 4**: Under extreme concurrency on the same
#   org right at the $100.00 budget boundary, two concurrent calls can both pass
#   Step 3 and push spend to $100.04 (soft overage of a few cents). Document this
#   deliberate trade-off (vs. wrapping budget check+increment in a second Lua
#   script if strict hard-cap enforcement is required)!
# - Keep `POST /v1/usage` completely non-blocking of MySQL OLTP: even if
#   `mysql-oltp` is temporarily paused for maintenance, `POST /v1/usage` MUST
#   keep returning `202 Accepted` while events safely queue in Redis Streams!
#
# VERIFICATION & "TRY BREAKING IT" EXPERIMENTS
# --------------------------------------------
# 1. Stop `mysql-oltp` (`docker compose stop mysql-oltp`), send 20 requests to
#    `POST /v1/usage` -> ALL 20 succeed with `202 Accepted` and queue in Redis!
# 2. Restart `mysql-oltp` -> `workers/stream_consumer.py` drains all 20 events
#    into `tl_oltp.llm_requests` with ZERO lost usage! (Killer demo!)
# 3. Send the exact same prompt twice with `temperature=0` -> second call returns
#    `cache_hit: true` and `cost_usd: 0`.
# 4. Push an org over 80% budget -> observe `workers/alert_subscriber.py` print
#    the Pub/Sub alert live!
# ==============================================================================
