-- ============================================================================
-- FILE: sql/oltp/01_schema_ddl.sql
-- PHASE: Week 1 — Basic SQL on OLTP
-- LAYER: MySQL 8 OLTP (`tl_oltp` on mysql-oltp :3306)
-- DEPENDENCIES: Phase 0 containers running (`make up`)
-- ============================================================================
--
-- GOAL
-- ----
-- Design and create the normalized (3NF) operational database `tl_oltp` that
-- serves live LLM usage metering, organization hierarchy management, API key
-- auth, daily budget tracking, and monthly invoicing.
--
-- DESIGN PRINCIPLES TO APPLY
-- --------------------------
-- 1. Strict 3NF: No repeating groups, no transitive dependencies (e.g., plan
--    features live in `plans`, not duplicated on every `organizations` row;
--    model pricing history lives in `model_pricing_history`, not overwritten
--    blindly on `models`).
-- 2. Financial precision: ALWAYS use `DECIMAL(12,6)` (or `DECIMAL(14,6)`) for
--    per-token costs and `DECIMAL(14,2)` for invoice totals. NEVER use FLOAT
--    or DOUBLE for money!
-- 3. ETL readiness: Include `created_at` and `updated_at` (with automatic
--    update on change) on mutable tables so Week 4 incremental ETL watermarks
--    can detect changed rows cleanly.
-- 4. Consistent engine & charset: InnoDB + `utf8mb4` + `utf8mb4_0900_ai_ci`.
--
-- EXACT SPECIFICATION — TABLES TO CREATE IN `tl_oltp`
-- ---------------------------------------------------
-- Ensure you create/select schema `tl_oltp` first. Create tables in dependency
-- order (parents before children):

CREATE TABLE tl-oltp(
    plan_id SMALLINT UNSIGNED NOT NULL PRIMARY KEY AUTO_INCREMENT,
    plan_code VARCHAR(32) NOT NULL UNIQUE,
    plan_name VARCHAR(32) NOT NULL,
    monthly_base_fee_inr DECIMAL(10,2) NOT NULL CHECK(monthly_base_fee_inr >=0 ),
    default_daily_budget_inr DECIMAL(10,2) NOT NULL CHECK(default_daily_budget_inr >=0 ),
    rpm_limit INT UNSIGNED NOT NULL,
    tpm_limit INT UNSIGNED NOT NULL,
    created_at DATETIME(3)
);

-- 1. `plans`
--    - Purpose: Subscription tiers (Free, Pro, Team, Enterprise).
--    - Columns:
--      * `plan_id` (SMALLINT UNSIGNED, PK, AUTO_INCREMENT)
--      * `plan_code` (VARCHAR(32), NOT NULL, UNIQUE — e.g., 'free', 'pro', 'team', 'enterprise')
--      * `plan_name` (VARCHAR(64), NOT NULL)
--      * `monthly_base_fee_usd` (DECIMAL(10,2), NOT NULL, CHECK >= 0)
--      * `default_daily_budget_usd` (DECIMAL(12,2), NOT NULL, CHECK >= 0)
--      * `rpm_limit` (INT UNSIGNED, NOT NULL — requests per minute cap)
--      * `tpm_limit` (INT UNSIGNED, NOT NULL — tokens per minute cap)
--      * `created_at`, `updated_at` (DATETIME(3))

CREATE TABLE organizations (
    org_id BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
    parent_org_id BIGINT UNSIGNED NULL, 
    org_slug VARCHAR(80) NOT NULL UNIQUE,
    org_name VARCHAR(120) NOT NULL,
    plan_id  SMALLINT UNSIGNED NOT NULL,
    billing_email VARCHAR(255) NOT NULL,
    industry VARCHAR(64) NULL,
    country_code CHAR(2) NOT NULL DEFAULT("IN"),
    monthly_budget_inr DECIMAL(12,2) NOT NULL CHECK(monthly_budget_inr >=0),
    is_active BOOLEAN NOT NULL DEFAULT(1),
    created_at DATETIME(3)
);

-- 2. `organizations`
--    - Purpose: Customer companies and nested teams/departments (self-referencing
--      tree for Week 3 Recursive CTE and Week 4 `dim_org` SCD2!).
--    - Columns:
--      * `org_id` (BIGINT UNSIGNED, PK, AUTO_INCREMENT-    * `parent_org_id` (BIGINT UNSIGNED, NULL, self-referencing FK -> organizations.org_id)
--      * `org_slug` (VARCHAR(80), NOT NULL, UNIQUE)
--      * `org_name` (VARCHAR(120), NOT NULL)
--      * `plan_id` (SMALLINT UNSIGNED, NOT NULL, FK -> plans.plan_id)
--      * `billing_email` (VARCHAR(255), NOT NULL)
--      * `industry` (VARCHAR(64), NULL)
--      * `country_code` (CHAR(2), NOT NULL, DEFAULT 'US')
--      * `monthly_budget_usd` (DECIMAL(12,2), NOT NULL, CHECK >= 0)
--      * `is_active` (TINYINT(1), NOT NULL, DEFAULT 1)
--      * `created_at`, `updated_at` (DATETIME(3))

CREATE TABLE  users (
    user_id BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
    org_id BIGINT UNSIGNED NOT NULL,
    email VARCHAR(255) NOT NULL UNIQUE,
    full_name VARCHAR(120) NOT NULL,
    role ENUM('owner','admin','developer','viewer'),
    is_active BOOLEAN NOT NULL DEFAULT(1),
    created_at DATETIME(3)
);

-- 3. `users`
--    - Purpose: Individual developers/members belonging to an organization.
--    - Columns:
--      * `user_id` (BIGINT UNSIGNED, PK, AUTO_INCREMENT)
--      * `org_id` (BIGINT UNSIGNED, NOT NULL, FK -> organizations.org_id)
--      * `email` (VARCHAR(255), NOT NULL, UNIQUE)
--      * `full_name` (VARCHAR(120), NOT NULL)
--      * `role` (ENUM('owner','admin','developer','viewer') or VARCHAR(24) + CHECK)
--      * `is_active` (TINYINT(1), NOT NULL, DEFAULT 1)
--      * `created_at`, `updated_at` (DATETIME(3))

CREATE TABLE api_keys (
    api_key_id BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
    org_id BIGINT UNSIGNED NOT NULL,
    user_id BIGINT UNSIGNED NOT NULL,
    key_prefix CHAR(12) NOT NULL,
    key_hash CHAR(64) NOT NULL UNIQUE
    label VARCHAR(80) NOT NULL,
    env VARCHAR(16) NOT NULL ENUM('prod','dev','staging'),
    rpm_override INT UNSIGNED NULL,
    is_revoked BOOLEAN NOT NULL DEFAULT(0),
    last_used_at DATETIME(3) NULL,
    created_at DATETIME(3)
);

-- 4. `api_keys`
--    - Purpose: Scoped credentials used to call LLM endpoints & enforce rate limits.
--    - Columns:
--      * `api_key_id` (BIGINT UNSIGNED, PK, AUTO_INCREMENT)
--      * `org_id` (BIGINT UNSIGNED, NOT NULL, FK -> organizations.org_id)
--      * `user_id` (BIGINT UNSIGNED, NOT NULL, FK -> users.user_id)
--      * `key_prefix` (CHAR(12), NOT NULL — safe display prefix like 'tl_live_ab12')
--      * `key_hash` (CHAR(64), NOT NULL, UNIQUE — SHA-256 hex digest; never store raw key!)
--      * `label` (VARCHAR(80), NOT NULL)
--      * `environment` (VARCHAR(16), NOT NULL, CHECK IN ('prod','staging','dev'))
--      * `rpm_override` (INT UNSIGNED, NULL — optional custom rate limit)
--      * `is_revoked` (TINYINT(1), NOT NULL, DEFAULT 0)
--      * `last_used_at` (DATETIME(3), NULL)
--      * `created_at`, `updated_at` (DATETIME(3))



-- 5. `models`
--    - Purpose: Catalog of supported LLM models & current active pricing.
--    - Columns:
--      * `model_id` (SMALLINT UNSIGNED, PK, AUTO_INCREMENT)
--      * `provider` (VARCHAR(40), NOT NULL — e.g., 'openai', 'anthropic', 'google', 'meta')
--      * `model_code` (VARCHAR(80), NOT NULL, UNIQUE — e.g., 'gpt-4o', 'claude-3-7-sonnet')
--      * `model_family` (VARCHAR(40), NOT NULL — e.g., 'flagship', 'mini', 'reasoning')
--      * `context_window` (INT UNSIGNED, NOT NULL)
--      * `input_price_per_1m_usd` (DECIMAL(10,4), NOT NULL, CHECK >= 0)
--      * `output_price_per_1m_usd` (DECIMAL(10,4), NOT NULL, CHECK >= 0)
--      * `cached_input_price_per_1m_usd` (DECIMAL(10,4), NOT NULL, CHECK >= 0)
--      * `is_active` (TINYINT(1), NOT NULL, DEFAULT 1)
--      * `created_at`, `updated_at` (DATETIME(3))
--
-- 6. `model_pricing_history`
--    - Purpose: Explicit OLTP history of model price revisions (useful for audit
--      and verifying that `tl_dw.dim_model` SCD2 captures price changes accurately).
--    - Columns:
--      * `pricing_id` (BIGINT UNSIGNED, PK, AUTO_INCREMENT)
--      * `model_id` (SMALLINT UNSIGNED, NOT NULL, FK -> models.model_id)
--      * `input_price_per_1m_usd` (DECIMAL(10,4), NOT NULL)
--      * `output_price_per_1m_usd` (DECIMAL(10,4), NOT NULL)
--      * `cached_input_price_per_1m_usd` (DECIMAL(10,4), NOT NULL)
--      * `effective_from` (DATETIME(3), NOT NULL)
--      * `effective_to` (DATETIME(3), NULL — NULL means currently active)
--      * `created_at` (DATETIME(3))
--
-- 7. `request_statuses`
--    - Purpose: Normalized lookup table of request outcome statuses.
--    - Columns:
--      * `status_id` (TINYINT UNSIGNED, PK)
--      * `status_code` (VARCHAR(32), NOT NULL, UNIQUE — 'ok', 'rate_limited',
--        'budget_exceeded', 'timeout', 'upstream_error', 'invalid_request')
--      * `is_billable` (TINYINT(1), NOT NULL)
--      * `is_error` (TINYINT(1), NOT NULL)
--
-- 8. `llm_requests` (THE HIGH-VOLUME TABLE: 5M–10M ROWS)
--    - Purpose: Raw operational event log of every LLM API call.
--    - Columns:
--      * `request_id` (BIGINT UNSIGNED, PK, AUTO_INCREMENT)
--      * `request_uuid` (CHAR(36), NOT NULL, UNIQUE — idempotency key from caller)
--      * `org_id` (BIGINT UNSIGNED, NOT NULL, FK -> organizations.org_id)
--      * `user_id` (BIGINT UNSIGNED, NOT NULL, FK -> users.user_id)
--      * `api_key_id` (BIGINT UNSIGNED, NOT NULL, FK -> api_keys.api_key_id)
--      * `model_id` (SMALLINT UNSIGNED, NOT NULL, FK -> models.model_id)
--      * `status_id` (TINYINT UNSIGNED, NOT NULL, FK -> request_statuses.status_id)
--      * `prompt_tokens` (INT UNSIGNED, NOT NULL, DEFAULT 0)
--      * `completion_tokens` (INT UNSIGNED, NOT NULL, DEFAULT 0)
--      * `cached_tokens` (INT UNSIGNED, NOT NULL, DEFAULT 0)
--      * `cost_usd` (DECIMAL(12,6), NOT NULL, DEFAULT 0.000000, CHECK >= 0)
--      * `latency_ms` (INT UNSIGNED, NOT NULL)
--      * `cache_hit` (TINYINT(1), NOT NULL, DEFAULT 0 — exact-match Redis LLM cache hit)
--      * `metadata` (JSON, NULL — e.g., {"region":"us-east-1","sdk":"python-1.4","prompt_template":"rag_qa","stream":true})
--      * `requested_at` (DATETIME(3), NOT NULL — business timestamp of API call)
--      * `created_at` (DATETIME(3), NOT NULL — DB insertion timestamp for ETL watermark!)
--    - NOTE: Defer adding heavy secondary indexes on `llm_requests` until Week 2
--      (`06_indexes_and_json_generated_cols.sql`) OR keep only minimal indexes
--      before Week 1 bulk load so you can measure bulk-load speed AND later
--      capture dramatic Week 2/3 `EXPLAIN ANALYZE` before/after wins!
--
-- 9. `org_daily_budgets`
--    - Purpose: Operational daily budget & running spend per org per calendar day
--      (feeds `fact_org_budget_daily` and Week 2 upsert exercises).
--    - Columns:
--      * `org_id` (BIGINT UNSIGNED, NOT NULL, FK -> organizations.org_id)
--      * `budget_date` (DATE, NOT NULL)
--      * `budget_limit_usd` (DECIMAL(12,2), NOT NULL, CHECK >= 0)
--      * `spend_usd` (DECIMAL(12,6), NOT NULL, DEFAULT 0.000000, CHECK >= 0)
--      * `request_count` (INT UNSIGNED, NOT NULL, DEFAULT 0)
--      * `updated_at` (DATETIME(3), NOT NULL)
--      * Composite PRIMARY KEY (`org_id`, `budget_date`)
--
-- 10. `invoices`
--     - Purpose: Monthly billing invoices with explicit lifecycle timestamps
--       (feeds `fact_invoice_lifecycle` accumulating snapshot!).
--     - Columns:
--       * `invoice_id` (BIGINT UNSIGNED, PK, AUTO_INCREMENT)
--       * `invoice_number` (VARCHAR(40), NOT NULL, UNIQUE — e.g., 'INV-2026-01-000123')
--       * `org_id` (BIGINT UNSIGNED, NOT NULL, FK -> organizations.org_id)
--       * `billing_period_start` (DATE, NOT NULL)
--       * `billing_period_end` (DATE, NOT NULL)
--       * `status` (VARCHAR(16), NOT NULL, CHECK IN ('draft','issued','paid','void','overdue'))
--       * `subtotal_usd` (DECIMAL(14,2), NOT NULL, DEFAULT 0.00)
--       * `tax_usd` (DECIMAL(14,2), NOT NULL, DEFAULT 0.00)
--       * `total_usd` (DECIMAL(14,2), NOT NULL, DEFAULT 0.00)
--       * `created_at` (DATETIME(3), NOT NULL — lifecycle stage 1)
--       * `issued_at` (DATETIME(3), NULL — lifecycle stage 2)
--       * `due_at` (DATETIME(3), NULL)
--       * `paid_at` (DATETIME(3), NULL — lifecycle stage 3)
--       * `updated_at` (DATETIME(3), NOT NULL)
--       * UNIQUE KEY (`org_id`, `billing_period_start`, `billing_period_end`)
--
-- 11. `invoice_line_items`
--     - Purpose: Per-model usage breakdown lines on each invoice.
--     - Columns:
--       * `line_item_id` (BIGINT UNSIGNED, PK, AUTO_INCREMENT)
--       * `invoice_id` (BIGINT UNSIGNED, NOT NULL, FK -> invoices.invoice_id)
--       * `model_id` (SMALLINT UNSIGNED, NULL, FK -> models.model_id — NULL for base plan fee)
--       * `description` (VARCHAR(200), NOT NULL)
--       * `quantity_tokens` (BIGINT UNSIGNED, NOT NULL, DEFAULT 0)
--       * `unit_price_usd` (DECIMAL(12,6), NOT NULL, DEFAULT 0)
--       * `amount_usd` (DECIMAL(14,2), NOT NULL)
--
-- 12. `invoice_jobs`
--     - Purpose: Persistent transactional job queue for Week 3 `FOR UPDATE SKIP LOCKED`.
--     - Columns:
--       * `job_id` (BIGINT UNSIGNED, PK, AUTO_INCREMENT)
--       * `org_id` (BIGINT UNSIGNED, NOT NULL, FK -> organizations.org_id)
--       * `billing_month` (DATE, NOT NULL — first day of month, e.g., '2026-01-01')
--       * `status` (VARCHAR(16), NOT NULL, DEFAULT 'pending', CHECK IN ('pending','processing','done','failed'))
--       * `attempts` (TINYINT UNSIGNED, NOT NULL, DEFAULT 0)
--       * `locked_by` (VARCHAR(64), NULL — worker ID)
--       * `locked_at` (DATETIME(3), NULL)
--       * `run_after` (DATETIME(3), NOT NULL — enables exponential backoff on retry)
--       * `last_error` (TEXT, NULL)
--       * `created_at`, `updated_at` (DATETIME(3))
--       * UNIQUE KEY (`org_id`, `billing_month`)
--
-- 13. `audit_events`
--     - Purpose: Append-only operational audit log populated by Week 2 triggers
--       whenever org plan tiers, parent orgs, or model prices change.
--     - Columns:
--       * `audit_id` (BIGINT UNSIGNED, PK, AUTO_INCREMENT)
--       * `entity_type` (VARCHAR(32), NOT NULL — 'organization', 'model', 'invoice')
--       * `entity_id` (BIGINT UNSIGNED, NOT NULL)
--       * `event_action` (VARCHAR(32), NOT NULL — 'plan_changed', 'parent_changed', 'price_changed')
--       * `old_payload` (JSON, NULL)
--       * `new_payload` (JSON, NOT NULL)
--       * `changed_at` (DATETIME(3), NOT NULL)
--
-- STEP-BY-STEP CHECKLIST
-- ----------------------
-- [ ] Create database `tl_oltp` with utf8mb4 charset/collation and `USE tl_oltp;`.
-- [ ] Create all 13 tables in valid FK dependency order.
-- [ ] Add explicit named constraints (`CONSTRAINT fk_...`, `CONSTRAINT chk_...`,
--     `CONSTRAINT uq_...`) so error messages and ER diagrams are crystal clear.
-- [ ] Keep `llm_requests` secondary indexes minimal initially (just PK, `uq_request_uuid`,
--     and the indexes InnoDB auto-creates for FKs).
--
-- MYSQL 8 GOTCHAS
-- ---------------
-- - MySQL 8.0.16+ actually ENFORCES `CHECK` constraints (older MySQL 5.7 parsed
--   and silently ignored them!). Test one by trying to insert negative `cost_usd`.
-- - InnoDB requires an index on every Foreign Key column; if you don't create one,
--   InnoDB auto-creates a single-column index for each FK. On 10M rows, those 5
--   FK indexes affect bulk insert speed—keep this in mind for `03_bulk_load_infile.sql`!
-- - `TIMESTAMP` has a 2038 limit and converts timezones; `DATETIME(3)` stores UTC
--   cleanly with millisecond precision and no 2038 cliff (always store UTC!).
-- - Distinguish `requested_at` (business event time) from `created_at` (DB write
--   time): ETL watermarks should track `created_at` / `updated_at` so late-arriving
--   buffered events from Redis Streams are never skipped!
--
-- VERIFICATION & "TRY BREAKING IT" EXPERIMENTS
-- --------------------------------------------
-- 1. Run `SHOW TABLES;` and verify all 13 tables exist with `Engine = InnoDB`.
-- 2. Try inserting a row into `llm_requests` with `cost_usd = -1.00` -> must fail
--    with a CHECK constraint violation (Error 3819).
-- 3. Try inserting an `organizations` row referencing a non-existent `plan_id`
--    -> must fail with FK violation (Error 1452).
--
-- INTERVIEW TALKING POINTS
-- ------------------------
-- - Why `DECIMAL(12,6)` for LLM requests? A single short prompt on a mini model
--   can cost $0.000015 — rounding to 2 decimal places per request would lose huge
--   revenue across millions of micro-calls!
-- - Why separate `requested_at` vs. `created_at`? Decoupling event time from
--   ingestion time is essential for watermark-based incremental ETL when writes
--   arrive asynchronously via a Redis Stream buffer.
-- ============================================================================
