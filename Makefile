# ==============================================================================
# FILE: Makefile
# PHASE: Phase 0 — Developer Workflow Automation
# LAYER: Root / Tooling
# DEPENDENCIES: docker-compose.yml, .env, sql/, scripts/, etl/, app/, workers/, benchmarks/
# ==============================================================================
#
# GOAL
# ----
# Provide short, repeatable, self-documenting commands so anyone (including you
# during demos and benchmarks) can reproduce the entire TokenLedger stack from
# scratch without remembering long CLI flags.
#
# EXACT SPECIFICATION — TARGETS TO IMPLEMENT
# ------------------------------------------
# Include `.PHONY` declarations and load variables from `.env` (or document
# passing them cleanly). Implement these targets:
#
# 1. Infrastructure lifecycle:
#    - `up`: Start mysql-oltp, mysql-dw, and redis in detached mode; wait for healthy.
#    - `down`: Stop containers (keep volumes).
#    - `nuke`: Stop containers AND remove volumes (`-v`) for a clean rebuild.
#    - `ps` / `logs`: Inspect container status and tail logs.
#    - `psql-oltp` -> name it `mysql-oltp`: Open interactive mysql CLI into tl_oltp (:3306) with `--local-infile=1`.
#    - `mysql-dw`: Open interactive mysql CLI into tl_dw (:3307) with `--local-infile=1`.
#    - `redis-cli`: Open interactive redis-cli against the Redis container.
#
# 2. Week 1 — OLTP Initialization & Bulk Data Load:
#    - `init-oltp`: Execute `sql/oltp/01_schema_ddl.sql` and `02_seed_reference_data.sql` against mysql-oltp.
#    - `generate-data`: Run `python -m scripts.generate_data` to produce CSV files in `data/generated/`.
#    - `load-oltp`: Execute `sql/oltp/03_bulk_load_infile.sql` with `--local-infile=1` enabled on client.
#
# 3. Weeks 4–5 — DW Initialization & ETL:
#    - `init-dw`: Execute `sql/dw/01_dw_schema_ddl.sql`, `02_staging_tables_ddl.sql`, and `03_load_dim_date.sql` against mysql-dw.
#    - `run-etl`: Run `python -m etl.runner` to execute one incremental ETL cycle.
#    - `dq-check`: Run `sql/dw/07_data_quality_checks.sql` standalone against mysql-dw.
#
# 4. Weeks 5–6 — Application & Workers:
#    - `run-api`: Launch FastAPI via uvicorn (`app.main:app --reload`).
#    - `run-consumer`: Launch `python -m workers.stream_consumer`.
#    - `run-alerts`: Launch `python -m workers.alert_subscriber`.
#    - `run-invoicer`: Launch `python -m workers.invoice_worker`.
#
# 5. Week 6 — Proof & Benchmarks:
#    - `benchmark`: Run `python -m benchmarks.run_benchmark` across all 4 setups.
#
# GOTCHAS
# -------
# - Makefile recipes MUST use literal TAB indentation, not spaces.
# - When invoking `mysql` for `LOAD DATA LOCAL INFILE`, BOTH the MySQL server
#   (`local_infile=1` in my.cnf) AND the client (`--local-infile=1` CLI flag or
#   `local_infile=True` in pymysql) must explicitly enable it.
#
# VERIFICATION CHECKLIST
# ----------------------
# - Run `make up` and verify all 3 services report healthy.
# - Run `make mysql-oltp` and `make mysql-dw` and confirm `SELECT @@hostname, DATABASE();`
#   shows two distinct containers and schemas.
# ==============================================================================
