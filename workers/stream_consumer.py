# ==============================================================================
# FILE: workers/stream_consumer.py
# PHASE: Weeks 5–6 — Redis Streams Consumer Group -> MySQL OLTP Batch Writer
# LAYER: Write-Path Worker (Redis Streams -> `tl_oltp`)
# DEPENDENCIES: app/config.py, app/routes/ingest.py, sql/oltp/07_transactions_and_upsert.sql
# ==============================================================================
#
# GOAL
# ----
# Consume buffered LLM usage events from Redis Stream `tl:stream:usage_events`
# using a **Consumer Group** (`XREADGROUP`), batch-insert them into
# `tl_oltp.llm_requests` (and atomically upsert `tl_oltp.org_daily_budgets`),
# acknowledge (`XACK`) ONLY AFTER MySQL commits, and recover abandoned messages
# from crashed sibling workers via `XAUTOCLAIM`.
#
# WHY THIS WORKER EXISTS
# ----------------------
# Writing 500 events in ONE MySQL multi-row `INSERT` inside ONE transaction
# pays the InnoDB redo-log `fsync` (`innodb_flush_log_at_trx_commit = 1`) ONCE
# per 500 events instead of 500 times — boosting OLTP write throughput by 20–50x
# while decoupling API latency from database I/O spikes!
#
# EXACT SPECIFICATION — WORKER LOOP TO IMPLEMENT
# ----------------------------------------------
# Accept CLI arg `--consumer-name` (default `f"worker-{socket.gethostname()}-{os.getpid()}"`)
# so you can run 2–4 concurrent consumers in the SAME consumer group!
#
# 1. Consumer Group Bootstrap (`ensure_consumer_group`):
#    - Call `XGROUP CREATE tl:stream:usage_events tl_oltp_writers 0 MKSTREAM`.
#    - Catch `ResponseError` containing `"BUSYGROUP"` (group already exists — normal!).
#
# 2. Graceful Shutdown Signals (`SIGINT`, `SIGTERM`):
#    - Set a `running = False` flag so the worker finishes committing & `XACK`ing
#      its current batch before exiting cleanly (never half-commit on Ctrl-C!).
#
# 3. Main Polling Loop:
#    - Periodically (e.g., every 10th loop or 30 seconds), run **Pending Entry
#      List (PEL) Recovery**:
#      * Call `XAUTOCLAIM tl:stream:usage_events tl_oltp_writers <consumer_name>
#        min_idle_time=30000 start_id="0-0" count=100` to reclaim messages held
#        by dead/crashed workers!
#      * Check delivery count (`XPENDING` / `XCLAIM` metadata): if a poison-pill
#        message failed > 5 times, move it to a Dead-Letter Stream
#        (`tl:stream:usage_events:dlq`) and `XACK` it so it doesn't loop forever!
#    - Read new messages:
#      * Call `XREADGROUP GROUP tl_oltp_writers <consumer_name> COUNT <batch_size>
#        BLOCK <block_ms> STREAMS tl:stream:usage_events >`.
#      * Notice the `>` ID: tells Redis "give me ONLY brand-new undelivered
#        messages not yet assigned to any consumer in this group!"
#
# 4. Atomic Idempotent MySQL Batch Write (`flush_batch_to_oltp(oltp_conn, entries)`):
#    - Parse each Stream entry's fields into typed tuples.
#    - Inside ONE `START TRANSACTION; ... COMMIT;` on `tl_oltp`:
#      a) Deduplicate / insert into `llm_requests` using `INSERT IGNORE INTO
#         llm_requests (...) VALUES (...)` (guarded by `UNIQUE KEY (request_uuid)`!).
#      b) **AVOID DOUBLE-BILLING ON RETRY**:
#         Before incrementing `org_daily_budgets`, know which `request_uuid`s were
#         truly NEW (either check existing UUIDs in a single `SELECT request_uuid
#         FROM llm_requests WHERE request_uuid IN (...)` before inserting, OR
#         aggregate only the newly inserted UUIDs!).
#      c) Batch-upsert the newly inserted billable spend per `(org_id, budget_date)`
#         into `org_daily_budgets` using MySQL 8 `AS new_row ON DUPLICATE KEY UPDATE`!
#      d) `COMMIT;`!
#    - **ONLY AFTER `COMMIT` SUCCEEDS**:
#      * Call `XACK tl:stream:usage_events tl_oltp_writers <entry_id_1> <entry_id_2> ...`!
#    - If MySQL is temporarily down (`OperationalError`):
#      * Do NOT `XACK`! Roll back, log warning, sleep with exponential backoff
#        (1s -> 2s -> 4s ... max 30s), and retry — messages stay safely buffered
#        in Redis Streams & PEL until `mysql-oltp` returns!
#
# REDIS STREAMS GOTCHAS
# ---------------------
# - **At-least-once delivery**: If the worker commits to MySQL and crashes
#   milliseconds BEFORE `XACK` reaches Redis, `XAUTOCLAIM` will redeliver that
#   batch to another worker! That's WHY `UNIQUE KEY (request_uuid)` + idempotent
#   budget accounting turns at-least-once delivery into **effectively-once billing**!
# - **`XACK` does NOT delete messages from the Stream!** It only removes them
#   from the Consumer Group's PEL. That's why the producer uses `MAXLEN ~ 1000000`
#   (approximate trimming) to bound Stream memory over time!
#
# VERIFICATION & "TRY BREAKING IT" EXPERIMENTS
# --------------------------------------------
# 1. Run 2 instances of `workers/stream_consumer.py` simultaneously while sending
#    2,000 requests to `POST /v1/usage`:
#    - Confirm BOTH workers share load (`XINFO CONSUMERS tl:stream:usage_events tl_oltp_writers`).
#    - Confirm `tl_oltp.llm_requests` gains EXACTLY 2,000 rows (0 lost, 0 duplicates).
#    - Confirm `XPENDING` drops to `0` once drained.
# 2. Crash test: `kill -9` a consumer right after `XREADGROUP` (before `XACK`)
#    and verify the surviving consumer reclaims & processes the PEL entries via
#    `XAUTOCLAIM` after `min_idle_time`!
#
# INTERVIEW TALKING POINT
# -----------------------
# Explaining why `XREADGROUP` + commit-before-`XACK` + `XAUTOCLAIM` + MySQL
# `UNIQUE(request_uuid)` achieves end-to-end effectively-once persistence under
# worker crashes and DB outages — without needing Kafka for a single-region stack.
# ==============================================================================
