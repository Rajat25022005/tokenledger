# TokenLedger — Data Dictionary Workbook

> **Deliverable 2 of 5**: Document every table in BOTH schemas (`tl_oltp` and `tl_dw`) as you build them. A thorough data dictionary proves intentional schema design (grain, precision, nullability, SCD policy, and indexing strategy).

---

## Part 1: OLTP Schema (`tl_oltp` on `mysql-oltp :3306`)

Fill in one compact section/table per OLTP entity after completing `sql/oltp/01_schema_ddl.sql` and `06_indexes_and_json_generated_cols.sql`.

### Tables to Document (13 Core + 1 Security Mapping)
- [ ] `plans` — Plan tiers, monthly fees, default budgets, RPM/TPM limits
- [ ] `organizations` — Customer accounts & self-referencing `parent_org_id` org tree
- [ ] `users` — Organization members and roles
- [ ] `api_keys` — Hashed API credentials (`key_hash` SHA-256, never raw key)
- [ ] `models` — LLM catalog and active pricing
- [ ] `model_pricing_history` — Historical effective windows of model pricing
- [ ] `request_statuses` — Billable & error flags per request status
- [ ] `llm_requests` — 5M–10M row usage event table (document `DECIMAL(12,6)`, `metadata` JSON schema, `meta_region` VIRTUAL generated column, and all composite/covering indexes!)
- [ ] `org_daily_budgets` — Operational daily spend & budget tracker (`PK (org_id, budget_date)`)
- [ ] `invoices` — Monthly billing headers with `created_at`, `issued_at`, `due_at`, `paid_at`
- [ ] `invoice_line_items` — Per-model & base-fee invoice line breakdown
- [ ] `invoice_jobs` — `SKIP LOCKED` transactional billing queue
- [ ] `audit_events` — Trigger-populated JSON change log
- [ ] `db_user_tenant_map` + `v_tenant_llm_requests` — MySQL view-based tenant isolation objects

### Required Column Template (Repeat per Table)
For each table above, document:
1. **Business Purpose & Grain** (what one row represents)
2. **Primary Key / Unique Keys / Foreign Keys / CHECK Constraints**
3. **Key Indexes & Why Each Exists**
4. **Column Table**: `Column Name | Data Type | Nullable | Default | Business Definition & Notes`

*(Fill in your OLTP tables below as you finish Week 1 & Week 2.)*

---

## Part 2: Data Warehouse Schema (`tl_dw` on `mysql-dw :3307`)

Fill in after completing `sql/dw/01_dw_schema_ddl.sql` through `06_etl_summary_tables.sql`.

### Dimensions to Document (6)
- [ ] `dim_date` — Conformed; smart integer PK (`YYYYMMDD` + `0` sentinel); document ISO week & day-of-week conventions
- [ ] `dim_status` — Conformed; natural key `status_id` -> `status_sk`
- [ ] `dim_user` — Type 1 Conformed; hash-guarded upsert; `user_created_date` for user cohorts
- [ ] `dim_api_key` — Type 1 Conformed; hash-guarded upsert
- [ ] `dim_model` — **SCD Type 2**; list exact columns included in `row_hash`, `[effective_from, effective_to)` half-open semantics, and why price changes MUST create new surrogate keys
- [ ] `dim_org` — **SCD Type 2**; list exact columns included in `row_hash` (`plan_code`, `parent_org_id`, `org_path`, `monthly_budget_usd`), denormalized org tree columns, and remind analysts to group cohorts by `org_id` (not `org_sk`)!

### Fact Tables to Document (All 3 Kimball Types)
- [ ] `fact_requests` (**Transaction Fact**)
  - Grain: 1 LLM API request
  - Composite PK: `(request_id, request_date)` — explain MySQL partitioning requirement
  - Partitioning: `RANGE COLUMNS(request_date)` monthly partitions (`p_2025_01`..`p_max`)
  - Foreign Keys: None enforced at DB level (MySQL limitation) → enforced in `07_data_quality_checks.sql`
  - Measures: classify each as **Additive** (`prompt_tokens`, `completion_tokens`, `cached_tokens`, `total_tokens`, `cost_usd`), **Semi-Additive**, or **Non-Additive** (`latency_ms` — use `SUM`/`COUNT` or `CUME_DIST` percentiles)
- [ ] `fact_org_budget_daily` (**Periodic Snapshot Fact**)
  - Grain: 1 organization × 1 calendar day
  - Classify `daily_budget_usd` and `remaining_budget_usd` as **Semi-Additive** (can sum across orgs on one day, NEVER sum across days for one org!)
- [ ] `fact_invoice_lifecycle` (**Accumulating Snapshot Fact**)
  - Grain: 1 monthly invoice (updated in place as milestones occur)
  - Document all **role-playing date keys** (`billing_month_date_key`, `created_date_key`, `issued_date_key`, `due_date_key`, `paid_date_key` using `0` sentinel) and lag measures (`days_to_issue`, `days_to_pay`, `is_paid_late`)

### Summary, Staging & ETL Control Tables to Document
- [ ] `agg_daily_org_model` — Grain `(date_key, org_sk, model_sk, status_sk)`; document why `total_latency_ms` + `request_count` are stored instead of `avg_latency_ms`
- [ ] `stg_*` (8 staging tables) — Purpose in two-container cross-instance ELT
- [ ] `etl_watermarks` & `etl_run_log` — Pipeline observability & incremental state

*(Fill in your DW tables below as you finish Week 4 & Week 5.)*
