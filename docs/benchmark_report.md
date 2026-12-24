# TokenLedger — Performance Benchmark Report (The Proof)

> **Deliverable 4 of 5**: The quantitative centerpiece of your resume and README case study. Populate every number below directly from `benchmarks/run_benchmark.py` at **5M–10M fact rows**. Never estimate or fabricate a latency number.

---

## 1. Test Environment & Dataset Specification

Fill in from `benchmarks/results/benchmark_latest.json`:

- **Machine**: *(e.g., MacBook Pro M3 Pro, 18 GB RAM, Docker Desktop / OrbStack allocated X CPU / Y GB RAM)*
- **Software Versions**: MySQL `8.0.xx` (OLTP & DW containers), Redis `7.x`, Python `3.11+`
- **Memory Parity**:
  - `mysql-oltp` `innodb_buffer_pool_size`: *(e.g., 2 GB)*
  - `mysql-dw` `innodb_buffer_pool_size`: *(e.g., 2 GB — IDENTICAL to OLTP for fairness!)*
  - `redis` `maxmemory` & policy: *(e.g., 256 MB, `volatile-lru`)*
- **Dataset Scale**:
  - `tl_oltp.llm_requests`: *(e.g., 5,000,000 or 10,000,000 rows, X.X GB data + Y.Y GB indexes)*
  - `tl_dw.fact_requests`: *(exact match row count across N monthly partitions)*
  - `tl_dw.agg_daily_org_model`: *(e.g., ~250,000 rows — Nx compression ratio!)*
- **Methodology**:
  - Equivalence verification: All 4 setups verified to return identical business totals before timing.
  - Warmup runs: *(e.g., 3)* | Timed iterations per query/setup: *(e.g., 30)* | Buffer pool state: Warm.
  - Clock: `time.perf_counter()`, measuring full execute + `fetchall()` round-trip.

---

## 2. Headline Results Table — p50 / p95 / p99 Latency (ms) Across All 4 Setups

*(Replace placeholders with your measured output from `benchmarks/results/benchmark_summary.md`.)*

| Query | Setup 1: Raw OLTP (`tl_oltp`) p50 / p95 / p99 (ms) | Setup 2: Star Schema (`fact_requests`) p50 / p95 / p99 (ms) | Setup 3: Star + Summary (`agg_daily_org_model`) p50 / p95 / p99 (ms) | Setup 4: Star + Summary + Redis Cache p50 / p95 / p99 (ms) | Speedup (Setup 1 → Setup 3 p95) | Speedup (Setup 1 → Setup 4 p95) |
|---|---|---|---|---|---|---|
| **Q1** 90-Day Org Daily Spend Trend | `— / — / —` | `— / — / —` | `— / — / —` | `— / — / —` | `—x` | `—x` |
| **Q2** 12-Month Revenue by Plan & Provider | `— / — / —` | `— / — / —` | `— / — / —` | `— / — / —` | `—x` | `—x` |
| **Q3** Top 20 Orgs (30d) w/ Error & Cache % | `— / — / —` | `— / — / —` | `— / — / —` | `— / — / —` | `—x` | `—x` |
| **Q4** Model Efficiency Matrix (`WITH ROLLUP`) | `— / — / —` | `— / — / —` | `— / — / —` | `— / — / —` | `—x` | `—x` |
| **Q5** 12-Month Org Cohort Retention | `— / — / —` | `— / — / —` | `— / — / —` | `— / — / —` | `—x` | `—x` |
| **Q6** Historical Revenue Across Price Cut (SCD2) | `— / — / —` | `— / — / —` | `— / — / —` | `— / — / —` | `—x` | `—x` |

*(Optional bonus row: Add Setup 4 at 90% Cache Hit / 10% Cache Miss mixed load to show realistic production p95/p99!)*

---

## 3. `EXPLAIN ANALYZE` Before / After Deep Dives (Biggest Wins)

Pick your **top 3 most dramatic wins** (recommended: **Q2**, **Q5**, and **Q6** — plus **Q1/Q3** partition pruning) and paste verbatim `EXPLAIN ANALYZE` excerpts from `benchmarks/results/explain_plans.txt`.

### Win 1: Q2 — 12-Month Executive Overview (5-Table OLTP Scan vs. Summary Table)
- [ ] Paste Setup 1 (`tl_oltp`) `EXPLAIN ANALYZE` (highlight actual rows scanned: 5M–10M, total actual time).
- [ ] Paste Setup 2 (`tl_dw.fact_requests`) `EXPLAIN ANALYZE` (highlight hash join + star schema reduction).
- [ ] Paste Setup 3 (`tl_dw.agg_daily_org_model`) `EXPLAIN ANALYZE` (highlight ~20x–50x fewer rows scanned).
- [ ] Explain in 2–3 sentences WHY the speedup happened.

### Win 2: Q3 — 30-Day Top Orgs (`RANGE COLUMNS` Partition Pruning)
- [ ] Paste Setup 1 vs. Setup 2 `EXPLAIN` / `EXPLAIN ANALYZE` highlighting `partitions: p_2026_xx` pruning 17 out of 18 partitions.
- [ ] Contrast with Setup 3 (`agg_daily_org_model`).

### Win 3: Q6 — Historical Price-Cut Revenue (Temporal Range Join vs. SCD2 Integer Equi-Join)
- [ ] Paste Setup 1 (`tl_oltp` joining `llm_requests` to `model_pricing_history` on `requested_at >= effective_from AND ...`).
- [ ] Paste Setup 2 & Setup 3 (`fact_requests`/`agg_daily_org_model` equi-joining `dim_model` on `model_sk`).
- [ ] Highlight how SCD Type 2 delivers BOTH financial accuracy AND massive query-plan simplification!

---

## 4. Write-Path Throughput Benchmark (Optional Bonus Proof!)

- [ ] Compare direct synchronous single-row `INSERT`s into `tl_oltp` vs. FastAPI → Redis Stream (`XADD`) → `workers/stream_consumer.py` (500-row batch `INSERT`s):
  - Record API p95 latency (ms) and sustained events/sec throughput!
- [ ] Record ETL incremental batch duration (seconds for a 100K-row delta batch + DQ checks + cache version bump).

---

## 5. Key Engineering Takeaways

- [ ] Write 4–5 crisp takeaways summarizing when OLTP indexing is enough, when partitioning helps (and when it doesn't!), why pre-aggregated summary tables dominate dashboard latency, and how versioned Redis cache-aside delivers sub-2ms p99 reads without MySQL's defunct query cache.
