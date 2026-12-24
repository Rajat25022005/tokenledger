# TokenLedger — Architecture & Diagrams Workbook

> **Deliverable 1 of 5**: Author three clean, readable architecture diagrams (in **Mermaid** directly inside this file so GitHub renders them natively, or export high-DPI SVGs/PNGs from draw.io / dbdiagram.io and embed them here).

---

## Diagram 1: OLTP 3NF Entity-Relationship Diagram (`tl_oltp` — Container 1)

**When to complete**: End of Week 1 (update in Week 2 after adding `meta_region` generated column and `db_user_tenant_map`).

### Checklist of Elements to Draw
- [ ] All 13 core tables in `tl_oltp`:
  - `plans`, `organizations` (show self-referencing `parent_org_id -> org_id` crow's-foot loop!), `users`, `api_keys`, `models`, `model_pricing_history`, `request_statuses`, `llm_requests`, `org_daily_budgets`, `invoices`, `invoice_line_items`, `invoice_jobs`, `audit_events`.
- [ ] Mark **PK**, **FK**, **UK** on every relationship, with exact cardinality (`1:N`, `1:0..N`, self-reference).
- [ ] Highlight `llm_requests` as the 5M–10M row high-volume table with its JSON `metadata` column + indexed `VIRTUAL` generated column `meta_region`.
- [ ] Add a brief 3–5 bullet narrative explaining **why this schema is 3NF** and how it prevents update anomalies.

### Your ER Diagram Slot
*(Insert your Mermaid `erDiagram` block or exported diagram image here.)*

---

## Diagram 2: Data Warehouse Star-Schema Diagram (`tl_dw` — Container 2)

**When to complete**: End of Week 4.

### Checklist of Elements to Draw
- [ ] Clearly separate and label all **3 Kimball Fact Table Types**:
  1. `fact_requests` (*Transaction Fact* — annotate `RANGE COLUMNS(request_date)` monthly partitioning and **"No DB FKs — enforced via SQL DQ"**!)
  2. `fact_org_budget_daily` (*Periodic Snapshot Fact*)
  3. `fact_invoice_lifecycle` (*Accumulating Snapshot Fact* — show **4 role-playing arrows** to `dim_date`: billing month, created, issued, due, paid!)
- [ ] Clearly badge the **2 SCD Type 2 Dimensions** (`dim_model`, `dim_org` — showing `effective_from`, `effective_to`, `is_current`, `row_hash`) vs. the **4 Conformed Dimensions** (`dim_date`, `dim_user`, `dim_api_key`, `dim_status`).
- [ ] Show `agg_daily_org_model` derived from `fact_requests` (annotated as MySQL's materialized-view substitute).
- [ ] Show `etl_watermarks` and `etl_run_log` off to the side as operational metadata tables.

### Your Star-Schema Diagram Slot
*(Insert your Mermaid `erDiagram` or `flowchart` block / image here.)*

---

## Diagram 3: End-to-End Ingestion, Cross-Container ETL & Redis Flow

**When to complete**: End of Week 6.

### Checklist of Elements to Draw
- [ ] **Write Path (Left-to-Right)**:
  - Client → FastAPI (`POST /v1/usage`) → Redis Lua Token Bucket → Exact-Match LLM Cache → Live Spend Hash (`HINCRBYFLOAT`) + Pub/Sub Alert (`alert_subscriber.py`) + Real-time ZSet/HLL/Bitmap → Redis Stream (`XADD`) → Consumer Group Workers (`XREADGROUP` + batch `INSERT` + `XACK`) → `mysql-oltp` (`:3306`, `tl_oltp`).
- [ ] **Async Billing Path**:
  - `tl_oltp.invoice_jobs` → Multiple `invoice_worker.py` processes (`FOR UPDATE SKIP LOCKED`) → `sp_generate_org_invoice` → `tl_oltp.invoices`.
- [ ] **Cross-Container Incremental ETL Path (Center)**:
  - Redis Lock (`SET NX PX` + Lua release) → `etl/runner.py` reads `etl_watermarks` → `etl/extract.py` streams delta slices (`overlap_minutes` lookback) across the container boundary → `tl_dw.stg_*` (`LOAD DATA LOCAL INFILE`) → Pure SQL (`04` SCD2 → `05` 3 Facts → `06` Summary Refresh → `07` DQ Gate) → Advance watermarks → `INCR tl:dw:cache_version` + Live Spend Reconciliation!
- [ ] **Read Path (Bottom/Right)**:
  - Dashboard Client → FastAPI (`GET /v1/dashboard/*`) → Redis Versioned Cache-Aside (`tl:dw:v{ver}:...`) → on miss, queries `mysql-dw` (`:3307`, `agg_daily_org_model` / star schema) → caches with TTL + jitter.

### Your End-to-End Flow Diagram Slot
*(Insert your Mermaid `flowchart` or `sequenceDiagram` block / image here.)*

---

## Verification Checklist
- [ ] All table names, ports (`:3306`, `:3307`, `:6379`), and Redis key prefixes match your actual code 100%.
- [ ] Diagrams render cleanly in Markdown preview / GitHub with zero syntax errors.
