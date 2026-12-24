# TokenLedger — Redis Operations, Persistence & Reconciliation Guide

> **Deliverable Companion**: Document your operational Redis 7 decisions from `infra/redis/redis.conf`, `app/redis_client.py`, `etl/lock.py`, and `workers/`.

---

## 1. Keyspace & Data-Structure Inventory

Fill in exact observed memory usage (`redis-cli MEMORY USAGE <key>` and `INFO memory`) once populated:

| Feature | Key Pattern | Redis Type | TTL Policy | Purpose | Observed Memory |
|---|---|---|---|---|---|
| Ingestion Buffer | `tl:stream:usage_events` | Stream | None (`MAXLEN ~`) | Decouple API bursts from MySQL OLTP | *(measure)* |
| Rate Limiter | `tl:rl:key:{api_key_id}` | Hash + Lua | Auto-expire (`2x refill`) | Atomic token bucket per API key | *(measure)* |
| Dashboard Cache Version | `tl:dw:cache_version` | String (int) | None | O(1) global invalidation post-ETL | *(measure)* |
| Dashboard Cache | `tl:dw:v{ver}:{ep}:{hash}` | String (JSON) | 300s ± 10% jitter | Cache-aside for `tl_dw` queries | *(measure)* |
| Exact-Match LLM Cache | `tl:llm:exact:{model}:{sha}` | String (JSON) | 3600s | Avoid duplicate LLM cost on `temp=0` | *(measure)* |
| Live Spend Counters | `tl:live_spend:{YYYY-MM-DD}` | Hash (`HINCRBYFLOAT`) | None / 48h | Near-real-time budget guardrails | *(measure)* |
| Top Spenders | `tl:zset:top_spenders:{YYYY-MM}` | Sorted Set | 45d | Real-time top-N spender leaderboard | *(measure)* |
| Approx Unique Users | `tl:hll:unique_users:{YYYY-MM-DD}` | HyperLogLog | 90d | Fixed 12 KB multi-day union uniques | *(measure)* |
| Daily Active Users | `tl:bitmap:dau:{YYYY-MM-DD}` | Bitmap | 90d | Exact DAU & `BITOP AND` D1 retention | *(measure)* |
| Distributed ETL Lock | `tl:lock:etl` | String (`SET NX PX`) | 300s + Lua release | Prevent overlapping ETL runs | *(measure)* |
| Budget Alerts | `tl:alerts:budget:{org_id}` | Pub/Sub | Ephemeral | Real-time 80%/100% threshold fan-out | N/A |

---

## 2. Persistence Strategy: RDB vs. AOF vs. Hybrid (`infra/redis/redis.conf`)

- [ ] Explain **RDB** (compact point-in-time forks, fast restarts, risks losing minutes of writes between snapshots).
- [ ] Explain **AOF** (`appendonly yes`, `appendfsync everysec` vs. `always` vs. `no`, Redis 7 multi-part AOF in `appendonlydir/`).
- [ ] Justify why TokenLedger enables **Hybrid (RDB + AOF `everysec`)**: because `tl:stream:usage_events` temporarily holds unpersisted billable events before `stream_consumer.py` commits them to MySQL OLTP.
- [ ] Record your crash-recovery test: `docker kill tl-redis` -> restart -> verify unconsumed Stream entries and `tl:dw:cache_version` survived!

---

## 3. Eviction Policy (`maxmemory-policy`) & The Shared-Redis Hazard

- [ ] Contrast `noeviction`, `allkeys-lru`, `volatile-lru`, and `volatile-lfu`.
- [ ] Document **why `allkeys-lru` is dangerous on a single shared Redis**: evicting `tl:stream:usage_events` drops billable data; evicting `tl:dw:cache_version` silently resets version to `1` and serves stale old keys!
- [ ] Document why local TokenLedger uses `volatile-lru` (protecting non-TTL Streams & `cache_version`), AND note the remaining risk for TTL'd keys like `tl:lock:etl`.
- [ ] Document your **production architecture recommendation**: run two separate Redis clusters — a **Durable State Redis** (`noeviction` + AOF) for Streams/Locks/Rate-Limits/Counters, and an **Ephemeral Cache Redis** (`allkeys-lru` + persistence disabled) for Dashboard & LLM caches.

---

## 4. Cache Invalidation Strategy (Versioned Keys vs. `KEYS *` / `SCAN`)

- [ ] Trace the exact lifecycle of a cache miss → cache hit → ETL run → DQ pass → `INCR tl:dw:cache_version` → instant miss on new version `v{N+1}` → natural TTL expiration of old `v{N}` keys.
- [ ] Explain why **TTL jitter** (±10%) prevents synchronized stampedes, and how **fail-closed DQ** ensures bad warehouse data never triggers a version bump.

---

## 5. Live Spend Counter Reconciliation Against the Warehouse

- [ ] Explain the two sources of drift in `tl:live_spend:{YYYY-MM-DD}`:
  1. IEEE-754 binary float drift in `HINCRBYFLOAT` vs. MySQL `DECIMAL(12,6)`.
  2. Edge cases where an API call incremented Redis spend before a downstream failure or partial outage.
- [ ] Document how `etl/runner.py` reconciles Redis live spend against `tl_dw.fact_org_budget_daily` (or `tl_oltp.org_daily_budgets`), logs drift magnitude, and corrects counters.

---

## 6. Pub/Sub vs. Streams vs. MySQL `SKIP LOCKED` (When to Pick Each)

- [ ] Write a crisp 3-row decision table comparing **Redis Pub/Sub** (alerts), **Redis Streams** (high-throughput ingestion buffer), and **MySQL `FOR UPDATE SKIP LOCKED`** (transactional monthly invoicing) across: Durability, Delivery Guarantee, Throughput, Ordering, and Coupling to Relational ACID Transactions.
