# ==============================================================================
# FILE: scripts/generate_data.py
# PHASE: Week 1 — Synthetic Data Generator (5M–10M Rows)
# LAYER: Data Generation (Python -> CSV -> LOAD DATA LOCAL INFILE)
# DEPENDENCIES: .env, sql/oltp/01_schema_ddl.sql, sql/oltp/02_seed_reference_data.sql
# ==============================================================================
#
# GOAL
# ----
# Generate realistic, statistically skewed, referentially intact CSV datasets
# at scale (5,000,000 to 10,000,000 rows in `llm_requests`) that make EVERY
# downstream phase meaningful:
#   - Week 2/3 indexes & EXPLAIN ANALYZE actually show real latency differences
#   - Week 3 Recursive CTE has real 3–4 level org hierarchies
#   - Week 4 SCD2 has real org plan upgrades/team moves & model price cuts
#   - Week 4/5 Accumulating Snapshot (`fact_invoice_lifecycle`) has invoices in
#     draft, issued, overdue, and paid stages with realistic lag days
#   - Week 5 Analytical SQL has real cohort drop-offs, seasonal growth, and
#     budget breach streaks (gaps-and-islands)
#   - Week 6 Benchmarks run on authentic multi-million-row distributions
#
# WHY PYTHON + CSV + LOAD DATA INFILE (AND NOT ROW-BY-ROW INSERTS)?
# -----------------------------------------------------------------
# Inserting 5M–10M rows row-by-row via Python takes hours. Writing chunked CSVs
# with NumPy + `LOAD DATA LOCAL INFILE` loads 5M rows in ~30–90 seconds!
#
# EXACT SPECIFICATION — CLI & GENERATION PIPELINE
# -----------------------------------------------
# Accept CLI arguments (via `argparse` or env defaults):
#   --requests (default from GEN_NUM_REQUESTS; support 100_000 for quick dev and
#               5_000_000 to 10_000_000 for final benchmarks)
#   --orgs (e.g., 500)
#   --users (e.g., 10_000)
#   --months (e.g., 12 to 18 months spanning e.g. 2025-01-01 to 2026-06-30 —
#             spanning >= 14 months ensures YoY & MoM queries in Week 5 work!)
#   --seed (default 42 for reproducibility)
#   --output-dir (default ./data/generated)
#
# OUTPUT CSV FILES TO GENERATE (IN FK LOAD ORDER)
# -----------------------------------------------
# 1. `organizations.csv`:
#    - 500 orgs forming a realistic forest: ~60% root orgs (`parent_org_id = \N`),
#      ~30% level-2 departments, ~10% level-3 sub-teams (NEVER create cycles!).
#    - Skewed plan distribution (e.g., 45% free, 30% pro, 18% team, 7% enterprise).
#    - Spread `created_at` across the 18-month window so Week 5 Cohort Retention
#      has distinct monthly acquisition cohorts!
#
# 2. `users.csv`:
#    - ~10,000 users distributed across orgs (enterprise orgs get more users).
#    - Unique emails, realistic roles, `created_at >= org.created_at`.
#
# 3. `api_keys.csv`:
#    - ~20,000 API keys (1–4 per active user, split across prod/staging/dev).
#    - Deterministic SHA-256 `key_hash` and `key_prefix`.
#
# 4. `llm_requests.csv` (OR split into monthly/1M-row shards like `llm_requests_01.csv`):
#    - 5M–10M rows generated in vectorized NumPy chunks (e.g., 250,000 rows per
#      chunk) so peak Python RAM stays under ~300 MB!
#    - Realistic skew (CRITICAL — uniform random data hides real DB behavior!):
#      * Org activity: Zipf / power-law (top 5% of orgs generate ~50% of traffic).
#      * Model choice: weighted (e.g., mini/flash models get 65% of volume;
#        flagship models get 25%; reasoning models get 10% with higher latency).
#      * Timestamps: upward monthly growth trend (~8–12% MoM) + weekday/business-hour
#        wave + slight `created_at = requested_at + jitter(0..3000ms)`.
#      * Token counts: log-normal distribution (most prompts 200–2000 tokens;
#        long tail up to 32k tokens).
#      * Statuses: ~94% 'ok', ~2.5% 'rate_limited', ~1.5% 'timeout', ~1%
#        'budget_exceeded', ~1% 'upstream_error'/'invalid_request'.
#      * `cache_hit`: ~10–15% on 'ok' requests (cost = 0 or heavily discounted,
#        latency_ms = 5–25ms!).
#      * `cost_usd`: MUST be computed using the EXACT historical price from
#        `model_pricing_history` active at `requested_at`! (0 for non-billable
#        statuses and cache hits).
#      * `metadata`: valid compact JSON string containing `region` (e.g.,
#        us-east-1, eu-west-1, ap-south-1), `sdk`, `prompt_template`, `stream`.
#
# 5. `org_daily_budgets.csv`:
#    - Aggregate actual generated `llm_requests` spend per `(org_id, DATE(requested_at))`
#      as you stream chunks (accumulate in a Python dict `(org_id, date) -> [spend, count]`),
#      pair with each org's daily budget limit, and emit so some orgs intentionally
#      breach budget for 2–5 consecutive days (creating great Gaps-and-Islands data!).
#
# 6. `invoices.csv` & `invoice_line_items.csv`:
#    - Aggregate monthly billable spend per `(org_id, month)` and `(org_id, month, model_id)`.
#    - Assign realistic lifecycle timestamps:
#      * Older months: mostly `paid` (`issued_at` = month_end + 1–2 days, `paid_at` = issued_at + 1–25 days).
#      * Recent month: mix of `issued`, `overdue`, and `paid`.
#      * Current incomplete month: `draft` (`issued_at = \N`, `paid_at = \N`).
#
# 7. `invoice_jobs.csv`:
#    - Generate ~200–500 `pending` jobs for the latest billing month so Week 3
#      `SKIP LOCKED` and Week 6 `workers/invoice_worker.py` have work ready!
#
# 8. `audit_events.csv` (Optional initial history or change-simulation script):
#    - Also include a `--simulate-changes` mode (or helper function) that you can
#      run in Week 4 to mutate ~20 org plan tiers and 2 model prices in `tl_oltp`
#      so you can watch your incremental ETL create brand-new SCD2 versions live!
#
# PERFORMANCE & MYSQL CSV GOTCHAS
# -------------------------------
# - Represent SQL NULL in CSV as `\N` (MySQL's default NULL escape sequence in
#   `LOAD DATA INFILE`), NOT empty string `""` (empty string fails on INT/DATETIME
#   under strict `sql_mode`!).
# - Escape double quotes inside the `metadata` JSON column properly! Easiest
#   clean approach: use TAB (`\t`) as field delimiter or pipe (`|`), OR use
#   standard CSV with `FIELDS TERMINATED BY ',' OPTIONALLY ENCLOSED BY '"'`
#   and `ESCAPED BY '\\'` (test 100 rows before generating 10M!).
# - NEVER call `faker` inside the 10M-row loop. Pre-generate lookup arrays once,
#   then index them with NumPy integer arrays. Aim for >= 150,000 rows/sec.
#
# VERIFICATION CHECKLIST
# ----------------------
# - Run with `--requests 100000` first; verify all CSVs parse cleanly and load
#   into `tl_oltp` with zero warnings (`SHOW WARNINGS;`).
# - Confirm total `SUM(cost_usd)` in `llm_requests.csv` reconciles with
#   `org_daily_budgets.csv` and `invoices.csv`.
# - Scale up to 5,000,000–10,000,000 rows and record generation time & CSV disk size.
#
# INTERVIEW TALKING POINT
# -----------------------
# Uniformly random synthetic data produces unrealistic query plans (every org
# has identical selectivity). Modeling Zipfian org skew, temporal growth, and
# historical price changes reproduces real-world data skew and optimizer challenges.
# ==============================================================================
