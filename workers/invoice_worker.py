# ==============================================================================
# FILE: workers/invoice_worker.py
# PHASE: Week 3 & Week 6 — Concurrent `FOR UPDATE SKIP LOCKED` Invoice Worker
# LAYER: Relational Job Queue Worker (`tl_oltp.invoice_jobs`)
# DEPENDENCIES: sql/oltp/08_triggers_procs_events.sql (`sp_generate_org_invoice`),
#               sql/oltp/11_skip_locked_invoice_queue.sql
# ==============================================================================
#
# GOAL
# ----
# Provide a multi-process / multi-worker Python runner that executes your
# Week 3 `SELECT ... FOR UPDATE SKIP LOCKED` queue pattern against
# `tl_oltp.invoice_jobs`, proving that N parallel workers drain hundreds of
# monthly invoicing jobs concurrently with ZERO lock contention and ZERO
# duplicate invoices.
#
# EXACT SPECIFICATION — WORKER IMPLEMENTATION
# -------------------------------------------
# Accept CLI arguments:
#   --worker-id (default `f"invoicer-{os.getpid()}"`)
#   --poll-interval-sec (default `1.0`)
#   --max-attempts (default `5`)
#   --exit-when-empty (flag for automated concurrency tests!)
#
# 1. `claim_next_job(oltp_conn, worker_id: str) -> dict | None`:
#    - Inside a SHORT transaction (`START TRANSACTION; ... COMMIT;`):
#      * Execute `SELECT job_id, org_id, billing_month, attempts FROM invoice_jobs
#        WHERE status = 'pending' AND run_after <= NOW(3)
#        ORDER BY run_after ASC, job_id ASC LIMIT 1 FOR UPDATE SKIP LOCKED`.
#      * If no row returned: `COMMIT` and return `None`.
#      * Update that `job_id` to `status = 'processing'`, `locked_by = worker_id`,
#        `locked_at = NOW(3)`, `attempts = attempts + 1`, `updated_at = NOW(3)`.
#      * `COMMIT;` and return the job dict!
#
# 2. `process_job(oltp_conn, job: dict, worker_id: str) -> None`:
#    - Call `CALL sp_generate_org_invoice(%s, %s, @out_invoice_id);` (from Week 2!).
#    - On success:
#      * Mark `invoice_jobs SET status = 'done', updated_at = NOW(3) WHERE job_id = %s AND locked_by = %s`.
#      * Commit and log `job_id`, `org_id`, `invoice_id`, duration ms.
#    - On exception (e.g., simulated transient failure or duplicate invoice):
#      * Rollback open work, then update `invoice_jobs`:
#        - If `job["attempts"] < max_attempts`: set `status = 'pending'`,
#          exponential backoff `run_after = NOW(3) + INTERVAL (2^attempts) MINUTE`,
#          `locked_by = NULL`, `locked_at = NULL`, `last_error = str(exc)`.
#        - Else: set `status = 'failed'`, `last_error = str(exc)`.
#      * Commit!
#
# 3. Concurrency Stress-Test Script/Mode (`--spawn 4`):
#    - Optionally support spawning 4 parallel worker processes (`multiprocessing`)
#      against 500 pending `invoice_jobs` and reporting:
#      * Total elapsed time vs. 1 worker (parallel speedup!)
#      * Jobs processed per worker (even distribution)
#      * Duplicate invoices created (`0`!)
#      * Lock wait timeouts / deadlocks (`0`!)
#
# VERIFICATION CHECKLIST
# ----------------------
# - Enqueue 200–500 pending jobs for a fresh billing month.
# - Run 4 concurrent workers (`--spawn 4 --exit-when-empty`).
# - Verify `SELECT status, COUNT(*) FROM invoice_jobs GROUP BY status;` shows
#   100% `'done'`, and `SELECT COUNT(*) FROM invoices WHERE billing_period_start = ...`
#   equals the exact number of jobs!
# ==============================================================================
