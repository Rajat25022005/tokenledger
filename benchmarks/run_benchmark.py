# ==============================================================================
# FILE: benchmarks/run_benchmark.py
# PHASE: Week 6 — Automated 4-Setup Benchmark Harness (p50 / p95 / p99 + EXPLAIN ANALYZE)
# LAYER: Proof & Performance Engineering
# DEPENDENCIES: benchmarks/queries.sql, app/redis_client.py, etl/db.py,
#               5M–10M rows loaded in BOTH `tl_oltp` and `tl_dw`
# ==============================================================================
#
# GOAL
# ----
# Execute the 6 dashboard queries from `benchmarks/queries.sql` systematically
# across all 4 setups, assert semantic result equivalence first, compute exact
# **p50 / p95 / p99** latency percentiles (in milliseconds), capture before/after
# `EXPLAIN ANALYZE` execution plans, and export clean Markdown & JSON artifacts
# ready to drop straight into `docs/benchmark_report.md` and `README.md`!
#
# THE 4 BENCHMARK SETUPS
# ----------------------
# 1. `raw_oltp`:       Direct SQL against `mysql-oltp` (:3306, `tl_oltp`)
# 2. `star_schema`:    Direct SQL against `mysql-dw` (:3307, `tl_dw.fact_requests` + dims)
# 3. `star_plus_agg`:  Direct SQL against `mysql-dw` (:3307, `tl_dw.agg_daily_org_model` + dims)
# 4. `star_agg_redis`: Versioned Redis Cache-Aside in front of Setup 3
#                      (measure BOTH 100% warm-cache hit path AND realistic 90%
#                      hit / 10% miss mixed workload!)
#
# EXACT SPECIFICATION — HARNESS FEATURES TO IMPLEMENT
# ---------------------------------------------------
# Accept CLI arguments:
#   --iterations (default `30` per query per setup — enough for meaningful p95/p99;
#                 use `50`–`100` for fast setups 3 & 4, and `10`–`20` if Setup 1
#                 takes > 5s/query!)
#   --warmup (default `3` unrecorded warmup executions per query/setup so InnoDB
#             buffer pools are in a consistent warm state — also consider an
#             optional `--cold` note documenting container-restart cold runs!)
#   --output-dir (default `./benchmarks/results`)
#   --capture-explain (flag to run `EXPLAIN ANALYZE` once per query/setup and save
#                      raw trees into `benchmarks/results/explain_plans.txt`)
#
# Step-by-Step Benchmark Execution Flow:
#   1. **Environment Fingerprint**:
#      - Record exact dataset size (`SELECT COUNT(*) FROM tl_oltp.llm_requests`,
#        `tl_dw.fact_requests`, `tl_dw.agg_daily_org_model`), MySQL versions,
#        `innodb_buffer_pool_size` on BOTH containers, Redis memory & version,
#        CPU core count, and host RAM (`platform`, `os.cpu_count()`).
#
#   2. **Result Equivalence Verification Gate (RUN FIRST!)**:
#      - For each Q1–Q6, execute Setup 1, Setup 2, and Setup 3 once and compare
#        row counts + aggregate sums (`SUM(cost_usd)` within tolerance `0.01`).
#      - Abort loudly if any setup disagrees with `tl_oltp`!
#
#   3. **Timed Measurement Loop**:
#      - Use `time.perf_counter()` (high-resolution monotonic clock — NEVER `time.time()`!).
#      - Measure full round-trip latency including fetching all result rows
#        (`cursor.fetchall()`) — stopping the timer before `fetchall()` cheats!
#      - For Setup 4 (`star_agg_redis`):
#        * Prime cache on warmup, then measure full JSON `GET` + `json.loads()`
#          (AND optionally measure full HTTP round-trip via `httpx` to FastAPI
#          `/v1/dashboard/...` separately so you know pure Redis latency vs. HTTP!).
#      - Store raw millisecond lists per `(query_id, setup)`.
#
#   4. **Percentile Calculation & Summary Table**:
#      - Compute `p50`, `p95`, `p99`, `min`, `max`, `mean` using `numpy.percentile`
#        (or `statistics.quantiles`).
#      - Compute speedup multiplier columns:
#        * `Star vs. OLTP` (Setup 1 p95 / Setup 2 p95)
#        * `Agg vs. OLTP` (Setup 1 p95 / Setup 3 p95)
#        * `Redis vs. OLTP` (Setup 1 p95 / Setup 4 p95)
#      - Print a formatted Markdown table directly to stdout AND write:
#        * `benchmarks/results/benchmark_latest.json` (raw latencies + env metadata)
#        * `benchmarks/results/benchmark_summary.md` (paste-ready table!)
#        * `benchmarks/results/explain_plans.txt` (verbatim `EXPLAIN ANALYZE` trees!)
#
# BENCHMARKING GOTCHAS (HOW TO AVOID AMATEUR MISTAKES)
# ----------------------------------------------------
# - **Remember MySQL 8 has NO Query Cache**, so repeated identical queries still
#   execute the full SQL plan — ONLY InnoDB data pages stay warm in the buffer
#   pool! Document clearly that your numbers reflect **warm buffer pool** (which
#   is realistic for steady-state production DBs).
# - **Close or don't starve Docker CPU**: Run benchmarks sequentially (one setup
#   at a time, no background data generator or ETL running) so CPU contention
#   doesn't add random noise to p99!
# - **Never cite only mean/average latency**: Tail latency (`p95`/`p99`) is what
#   users actually feel and what interviewers ask about!
#
# VERIFICATION CHECKLIST
# ----------------------
# - Run with `--iterations 5` on a small dataset first to verify the harness
#   end-to-end (equivalence check + JSON/Markdown export + `EXPLAIN ANALYZE`).
# - Run the final benchmark at **5,000,000–10,000,000 fact rows** and copy the
#   verified numbers & `EXPLAIN ANALYZE` excerpts into `docs/benchmark_report.md`
#   and `README.md`!
# ==============================================================================
