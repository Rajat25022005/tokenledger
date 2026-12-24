# TokenLedger — 60-Query SQL Catalog Workbook

> **Deliverable 3 of 5**: A curated portfolio catalog of **60 production-grade SQL queries** tagged across **Basic (15)**, **Intermediate (15)**, **Advanced (15)**, and **Analytical (15)**.
>
> **How to fill each entry**: As you write and verify each query in `sql/oltp/` or `sql/analytics/`, paste the final SQL under its prompt below along with:
> - **Target Schema**: `tl_oltp` or `tl_dw`
> - **Key SQL Concept(s)** demonstrated
> - **Verified Runtime / Plan Note** (at 5M–10M rows)

---

## Tier 1: Basic SQL on OLTP — `tl_oltp` (Week 1 — Q01 to Q15)

- [ ] **Q01 `[Basic]`** — Onboard a new sub-team org under an existing parent org, add a developer user, and insert an active API key.
- [ ] **Q02 `[Basic]`** — Update an organization's `monthly_budget_usd` and revoke a compromised API key safely by `key_prefix`.
- [ ] **Q03 `[Basic]`** — Soft-delete an inactive user and demonstrate FK protection when attempting to delete an org with billed requests.
- [ ] **Q04 `[Basic]`** — List all active production API keys joined with owner email, organization name, and plan name (4-table `INNER JOIN`).
- [ ] **Q05 `[Basic]`** — Find registered organizations with ZERO requests in the last 30 days (`LEFT JOIN` anti-join).
- [ ] **Q06 `[Basic]`** — List all invoices for a target billing month with org name, plan tier, and payment status (including drafts).
- [ ] **Q07 `[Basic]`** — Audit `models` active prices against open (`effective_to IS NULL`) rows in `model_pricing_history`.
- [ ] **Q08 `[Basic]`** — Retrieve the 50 most recent error requests (`is_error = 1`) for one org using a sargable half-open date range.
- [ ] **Q09 `[Basic]`** — Rewrite a slow non-sargable `YEAR(requested_at) = 2026 AND MONTH(requested_at) = 1` filter into an index-friendly range predicate.
- [ ] **Q10 `[Basic]`** — Keyset (cursor) pagination over `llm_requests` vs. naive `OFFSET` pagination.
- [ ] **Q11 `[Basic]`** — 30-day total spend, request count, input/output tokens, and cache hit rate grouped by `model_code`.
- [ ] **Q12 `[Basic]`** — Top 20 spending organizations over the last 30 days exceeding $500 total spend (`GROUP BY` + `HAVING`).
- [ ] **Q13 `[Basic]`** — Request error rate breakdown by `provider` and `status_code` as a percentage of provider traffic.
- [ ] **Q14 `[Basic]`** — Average, min, and max latency per `model_family` comparing `cache_hit = 0` vs. `cache_hit = 1`.
- [ ] **Q15 `[Basic]`** — Find organizations that exceeded their daily budget limit more than 3 times in a calendar month (`HAVING COUNT(*) > 3`).

---

## Tier 2: Intermediate SQL on OLTP — `tl_oltp` (Week 2 — Q16 to Q30)

- [ ] **Q16 `[Intermediate]`** — Orgs whose monthly spend exceeded the average spend of peers on the *same* `plan_id` (correlated subquery).
- [ ] **Q17 `[Intermediate]`** — Rewrite Q16 as a CTE + `JOIN` and compare `EXPLAIN` cost/runtime.
- [ ] **Q18 `[Intermediate]`** — Active users with at least one `prod` API key AND billable traffic in the last 7 days (`EXISTS` vs. `IN`).
- [ ] **Q19 `[Intermediate]`** — Each org's single highest-cost LLM request using a derived table join.
- [ ] **Q20 `[Intermediate]`** — Multi-CTE monthly billing preview combining per-model usage + `plans.monthly_base_fee_usd` vs. `monthly_budget_usd`.
- [ ] **Q21 `[Intermediate]`** — Multi-CTE model cost-efficiency report (cost per 1K output tokens + estimated exact-match cache savings).
- [ ] **Q22 `[Intermediate]`** — Create reporting view `v_org_monthly_spend_summary` excluding sensitive key hashes.
- [ ] **Q23 `[Intermediate]`** — Implement tenant-isolated view `v_tenant_llm_requests` (`SQL SECURITY DEFINER` + `USER()` mapping) & least-privilege `GRANT` (MySQL RLS workaround).
- [ ] **Q24 `[Intermediate]`** — Query leveraging composite index `idx_req_org_time (org_id, requested_at)` (prove leftmost prefix behavior).
- [ ] **Q25 `[Intermediate]`** — Index-only scan query hitting covering index `idx_req_org_time_model_cover` (`Extra: Using index`).
- [ ] **Q26 `[Intermediate]`** — Query filtering and aggregating by JSON `metadata->>'$.region'` accelerated via indexed `VIRTUAL` generated column `meta_region`.
- [ ] **Q27 `[Intermediate]`** — Atomic usage insert + `org_daily_budgets` upsert using MySQL 8 row-alias syntax (`AS new_row ON DUPLICATE KEY UPDATE`).
- [ ] **Q28 `[Intermediate]`** — Idempotent batch upsert with `request_uuid` dedup preventing double-billing on consumer retries.
- [ ] **Q29 `[Intermediate]`** — Audit trigger (`trg_organizations_after_update_audit`) + model pricing trigger (`trg_models_after_update_pricing`) using NULL-safe `<=>`.
- [ ] **Q30 `[Intermediate]`** — Atomic stored procedure `sp_generate_org_invoice` + MySQL Event Scheduler job `evt_reclaim_stale_invoice_jobs`.

---

## Tier 3: Advanced SQL on OLTP — `tl_oltp` (Week 3 — Q31 to Q45)

- [ ] **Q31 `[Advanced]`** — Recursive CTE traversing `organizations.parent_org_id` to build `root_org_id`, `depth`, and `org_path` with cycle protection.
- [ ] **Q32 `[Advanced]`** — Hierarchical spend rollup computing BOTH direct spend and full subtree spend for every parent/root organization.
- [ ] **Q33 `[Advanced]`** — Bottom-up recursive lineage lookup climbing from any leaf team up to its root enterprise billing account.
- [ ] **Q34 `[Advanced]`** — Per-org model spend ranking contrasting `ROW_NUMBER()`, `RANK()`, and `DENSE_RANK()` on ties.
- [ ] **Q35 `[Advanced]`** — Running MTD spend per org identifying the exact calendar date each org breached its monthly budget.
- [ ] **Q36 `[Advanced]`** — Request inter-arrival gap (`LAG(requested_at)`) and sudden latency anomaly detection (> 3x trailing 10-request moving average).
- [ ] **Q37 `[Advanced]`** — Multi-metric query refactored cleanly with a named `WINDOW w AS (...)` clause.
- [ ] **Q38 `[Advanced]`** — `ROWS BETWEEN 6 PRECEDING` vs. `RANGE BETWEEN INTERVAL 6 DAY PRECEDING` demonstrating missing-date accuracy.
- [ ] **Q39 `[Advanced]`** — Two-session `REPEATABLE READ` MVCC consistent snapshot vs. locking current read (`FOR UPDATE`).
- [ ] **Q40 `[Advanced]`** — Two-session InnoDB **Gap Lock & Next-Key Lock** reproduction inspected via `performance_schema.data_locks`.
- [ ] **Q41 `[Advanced]`** — Contrast Q40 under `READ COMMITTED` proving gap locks disappear for non-FK range scans.
- [ ] **Q42 `[Advanced]`** — Intentional InnoDB deadlock reproduction & `SHOW ENGINE INNODB STATUS` forensic diagnosis.
- [ ] **Q43 `[Advanced]`** — Concurrent invoice job claim transaction using `SELECT ... FOR UPDATE SKIP LOCKED` with retry backoff.
- [ ] **Q44 `[Advanced]`** — Deep pagination optimization comparing `OFFSET 200000` vs. Deferred Join vs. Keyset Cursor via `EXPLAIN ANALYZE`.
- [ ] **Q45 `[Advanced]`** — Heavy 5-table 12-month platform dashboard query on `tl_oltp` with `EXPLAIN ANALYZE` (baseline Setup #1 motivating the DW!).

---

## Tier 4: Analytical SQL on Star-Schema Warehouse — `tl_dw` (Weeks 4–5 — Q46 to Q60)

- [ ] **Q46 `[Analytical]`** — Executive revenue & token hierarchy using `GROUP BY ... WITH ROLLUP` + `GROUPING()` to disambiguate real NULLs from subtotals.
- [ ] **Q47 `[Analytical]`** — Emulating PostgreSQL `GROUPING SETS` (`(month, plan)`, `(month, provider)`, `(month)`) via shared CTE + `UNION ALL`.
- [ ] **Q48 `[Analytical]`** — Emulating a 2D `CUBE(plan_code, model_family)` in MySQL 8 via `UNION ALL`.
- [ ] **Q49 `[Analytical]`** — Historical revenue attribution across a mid-year model price cut using `fact_requests` + SCD2 `dim_model` equi-join.
- [ ] **Q50 `[Analytical]`** — Monthly organization logo retention cohort triangle (grouping safely by natural key `dim_org.org_id`, NOT `org_sk`!).
- [ ] **Q51 `[Analytical]`** — Monthly Net Dollar Retention (NDR / NRR) matrix + expansion/contraction/churn decomposition.
- [ ] **Q52 `[Analytical]`** — Weekly Active User (WAU) cohort retention over 90-day partition-pruned `fact_requests` + `dim_user`.
- [ ] **Q53 `[Analytical]`** — Platform MoM & YoY revenue and token growth using a complete `dim_date` month spine + `LAG(..., 1)` / `LAG(..., 12)`.
- [ ] **Q54 `[Analytical]`** — Daily spend running MTD total, 7-day / 28-day moving averages, and daily provider market share %.
- [ ] **Q55 `[Analytical]`** — End-of-month budget burn-rate projection from `fact_org_budget_daily` flagging orgs trending > 110% of monthly budget.
- [ ] **Q56 `[Analytical]`** — Invoice cash-collection velocity & AR aging from `fact_invoice_lifecycle` using **role-playing `dim_date` joins** (`billing_month`, `issued`, `paid`).
- [ ] **Q57 `[Analytical]`** — Top 3 highest-spend models per plan tier (`DENSE_RANK` + CTE wrapper) AND Pareto 80/20 org revenue concentration curve.
- [ ] **Q58 `[Analytical]`** — Gaps-and-Islands: consecutive multi-day budget-breach streaks (`DATE_SUB(full_date, INTERVAL rn DAY)`) + enterprise silence/outage gaps.
- [ ] **Q59 `[Analytical]`** — Conditional-aggregation pivots (`SUM(CASE WHEN ...)`) for Monthly Revenue by Provider AND Plan Tier × Request Status matrix.
- [ ] **Q60 `[Analytical]`** — Model latency `p50` / `p95` / `p99` via `CUME_DIST()` / `PERCENT_RANK()` vs. `NTILE(100)` (MySQL's workaround for missing `PERCENTILE_CONT`) + org spend deciles (`NTILE(10)`).

---

## Catalog Completion Tracker
- Basic (Q01–Q15): `0 / 15`
- Intermediate (Q16–Q30): `0 / 15`
- Advanced (Q31–Q45): `0 / 15`
- Analytical (Q46–Q60): `0 / 15`
- **Total**: `0 / 60`
