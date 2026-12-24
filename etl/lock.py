# ==============================================================================
# FILE: etl/lock.py
# PHASE: Week 4 & Week 6 — Distributed ETL Lock (Redis `SET NX PX` + Lua)
# LAYER: ETL Orchestration + Redis Coordination
# DEPENDENCIES: etl/config.py, redis/lua/release_lock.lua
# ==============================================================================
#
# GOAL
# ----
# Prevent two ETL runs (e.g., an overlapping cron schedule or accidental manual
# trigger) from ever running simultaneously and racing on `stg_*` truncates,
# SCD2 version closures, or watermark advances — using Redis `SET key token NX PX ttl`
# paired with an atomic Lua compare-and-delete release script.
#
# EXACT SPECIFICATION — `RedisDistributedLock` CONTEXT MANAGER
# ------------------------------------------------------------
# Implement a reusable class / context manager `RedisDistributedLock`:
#
# 1. `__init__(self, redis_client, key: str, ttl_ms: int)`:
#    - Generates a globally unique owner token per lock instance (e.g.,
#      `f"{socket.gethostname()}:{os.getpid()}:{uuid.uuid4().hex}"`).
#    - Loads `redis/lua/release_lock.lua` once via `redis_client.register_script(...)`.
#
# 2. `acquire(self) -> bool`:
#    - Executes atomic `redis_client.set(self.key, self.token, nx=True, px=self.ttl_ms)`.
#    - Returns `True` if Redis returned truthy (lock acquired), `False` if
#      another ETL run already holds the lock.
#
# 3. `extend(self, extra_ttl_ms: int) -> bool` (Optional but GREAT engineering!):
#    - If an initial 10M-row backfill runs longer than `ttl_ms`, renew the TTL
#      atomically via Lua ONLY if `GET key == self.token` (prevents extending
#      someone else's lock!).
#
# 4. `release(self) -> bool`:
#    - NEVER run a plain `DEL key`!
#    - Execute `redis/lua/release_lock.lua` with `keys=[self.key]`, `args=[self.token]`.
#    - Returns `True` if our token matched and key was deleted, `False` if lock
#      had already expired (log a loud WARNING if this happens — it means your
#      ETL ran longer than `lock_ttl_ms`!).
#
# 5. `__enter__` / `__exit__`:
#    - `__enter__`: calls `acquire()`; if `False`, raises a custom
#      `ETLLockContentionError` (so `etl/runner.py` exits cleanly with a clear
#      log instead of corrupting staging tables!).
#    - `__exit__`: ALWAYS calls `release()` in a `finally`-safe manner so crashes
#      don't leave the lock dangling for 5 minutes.
#
# REDIS GOTCHAS
# -------------
# - Why is a non-atomic Python `if r.get(k) == token: r.delete(k)` BROKEN?
#   Because between `GET` and `DELETE`, a GC pause or network hiccup can allow
#   the TTL to expire and Worker B to acquire the lock — then Worker A's `DELETE`
#   deletes Worker B's live lock! Lua runs atomically single-threaded inside Redis,
#   eliminating that race condition completely.
# - Remember `infra/redis/redis.conf` eviction note: under severe memory pressure
#   on a shared Redis with `volatile-lru`, a TTL'd lock could be evicted. Note
#   this in `docs/redis_operations_guide.md`!
#
# VERIFICATION & "TRY BREAKING IT" EXPERIMENTS
# --------------------------------------------
# 1. Start ETL Process 1 (pause it mid-run or hold lock for 10s). While held,
#    start ETL Process 2 -> Process 2 MUST immediately abort with
#    `ETLLockContentionError` and touch ZERO DW tables.
# 2. Simulate an expired lock: acquire with `ttl_ms=1000`, sleep 1.5s, let a
#    second token acquire the key, then call Process 1's `release()` -> verify
#    Process 1 returns `False` and Process 2's lock is STILL intact in Redis!
#
# INTERVIEW TALKING POINT
# -----------------------
# Walk through all 3 failure modes of naive distributed locks:
#   (1) Missing `PX` TTL -> crashed process locks ETL forever.
#   (2) Missing unique owner token + Lua compare-and-delete -> slow process
#       deletes the next worker's lock.
#   (3) GC/network pause exceeding TTL -> fencing tokens (or idempotent SQL!)
#       as the final safety net.
# ==============================================================================
