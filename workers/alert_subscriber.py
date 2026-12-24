# ==============================================================================
# FILE: workers/alert_subscriber.py
# PHASE: Weeks 5–6 — Budget-Threshold Alert Subscriber (Redis Pub/Sub)
# LAYER: Real-Time Alerting Worker (Redis Pub/Sub)
# DEPENDENCIES: app/config.py, app/redis_client.py, app/routes/ingest.py
# ==============================================================================
#
# GOAL
# ----
# Subscribe to Redis Pub/Sub budget-threshold channels (`tl:alerts:budget:*`)
# so when any organization crosses 80% (warning) or 100% (hard cap) of its
# daily budget during live ingestion, alerts are received in < 5ms and logged /
# dispatched (e.g., to stdout, webhook stub, or `tl_oltp.audit_events`).
#
# EXACT SPECIFICATION — SUBSCRIBER WORKER TO IMPLEMENT
# ----------------------------------------------------
# 1. Connect to Redis with `pubsub = redis_client.pubsub(ignore_subscribe_messages=True)`.
# 2. Pattern-subscribe via `pubsub.psubscribe(f"{settings.budget_alert_channel_prefix}:*")`
#    so one subscriber receives alerts for ALL organizations without needing to
#    know every `org_id` upfront!
# 3. Graceful shutdown (`SIGINT` / `SIGTERM`): unsubscribe cleanly and close.
# 4. Message loop (`for message in pubsub.listen():` or `get_message(timeout=1.0)`):
#    - Parse `channel` and JSON `data`:
#      `{org_id, date, threshold_pct, live_spend_usd, budget_limit_usd, triggered_at}`
#    - Format and print a clear alert banner (color-coded warning for 80%,
#      critical for 100%).
#    - Optional extension: also persist the alert event into `tl_oltp.audit_events`
#      with `event_action = 'budget_threshold_alert'` so ops teams have a durable
#      audit trail!
#
# REDIS PUB/SUB vs. STREAMS — CRITICAL ARCHITECTURE CONTRAST
# ----------------------------------------------------------
# Document this explicitly in `docs/redis_operations_guide.md`:
# - **Why Pub/Sub fits best-effort real-time UI/Slack notifications**: ultra-low
#   latency fan-out to N listeners (e.g., WebSocket dashboard + Slack bot + logger)
#   with zero storage overhead.
# - **What Pub/Sub CANNOT do**: if `alert_subscriber.py` is restarted for 3
#   seconds while an alert is published, that message is GONE (no persistence,
#   no replay, no consumer groups, no ACKs).
# - **When to upgrade alerts to Redis Streams**: if downstream billing suspension
#   or legal/compliance notifications MUST be guaranteed-delivery, switch from
#   `PUBLISH` to a dedicated Redis Stream (`tl:stream:budget_alerts`)!
#
# VERIFICATION & "TRY BREAKING IT" EXPERIMENTS
# --------------------------------------------
# 1. Start `python -m workers.alert_subscriber` in Terminal 1.
# 2. Send `POST /v1/usage` calls in Terminal 2 pushing Org #1 past 80% then 100%
#    of its daily budget -> observe EXACTLY ONE 80% alert and ONE 100% alert
#    appear instantly in Terminal 1 (proving your `SET NX` dedup works!).
# 3. Stop Terminal 1, trigger another org's alert, restart Terminal 1 -> observe
#    the missed alert is NOT replayed (directly demonstrating Pub/Sub's
#    ephemeral fire-and-forget semantics vs. `stream_consumer.py`!).
# ==============================================================================
