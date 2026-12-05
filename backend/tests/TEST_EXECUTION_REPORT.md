# APMS Automated Test Execution Report

**Execution Date:** 2026-12-05  
**Environment:** Windows 11, Python 3.13.1, Pytest 8.4.2, pytest-cov 6.3.0, SQLite WAL (isolated per-test DBs)  
**Target Codebase:** `backend/src/` (`2,641` statements, `514` branches)

---

## Summary Metrics

| Metric | Actual Result |
|---|---|
| Total tests | 52 |
| Passed | 52 |
| Failed | 0 |
| Skipped | 0 |
| Errors | 0 |
| Statement coverage | 95.76% (2,529 / 2,641 statements; reported 96%) |
| Branch coverage | 78.60% branches (404 / 514 full branches); 93% combined Stmts+Branch |
| Execution time (Run 1, with `--cov-branch`) | 41.41s |
| Execution time (Run 2, repeatability check) | 22.38s |

---

## 1. Results by Test Category

| Category | Directory | Total | Passed | Failed | Skipped | Duration |
|---|---|---:|---:|---:|---:|---:|
| Unit | `backend/tests/unit` | 22 | 22 | 0 | 0 | 0.76s |
| Edge Cases | `backend/tests/edge_cases` | 14 | 14 | 0 | 0 | 2.00s |
| Concurrency | `backend/tests/concurrency` | 1 | 1 | 0 | 0 | 0.25s |
| Adversarial | `backend/tests/adversarial` | 7 | 7 | 0 | 0 | 0.47s |
| Integration | `backend/tests/integration` | 1 | 1 | 0 | 0 | 4.80s |
| Invariants | `backend/tests/invariants` | 7 | 7 | 0 | 0 | 15.39s |
| **Complete Suite (Run 1 w/ cov)** | `backend/tests` | **52** | **52** | **0** | **0** | **41.41s** |
| **Complete Suite (Run 2 repeatability)** | `backend/tests` | **52** | **52** | **0** | **0** | **22.38s** |

---

## 2. Failures Encountered & Resolutions

1. **SQLite Concurrency Lock-Upgrade Deadlock (`test_concurrent_duplicate_execution_prevented`)**
   - **Symptom:** Failed under `pytest --cov` instrumentation with `sqlite3.OperationalError: database is locked` inside `ExecutionEngine.execute_order` (`db.flush()`).
   - **Root Cause:** On SQLite, `select()` prior to `savepoint = db.begin_nested()` implicitly started a `SHARED` read transaction. When 8 worker threads simultaneously attempted to upgrade `SHARED -> RESERVED` write locks, SQLite aborted immediately without honoring `busy_timeout`.
   - **Resolution:** Updated `backend/src/database/session.py` (`_set_sqlite_pragmas` & `_sqlite_begin_immediate`) to set `dbapi_conn.isolation_level = None` and issue `BEGIN IMMEDIATE` on SQLite `begin` events, serializing concurrent write transactions cleanly without altering PostgreSQL paths.
   - **Verification:** `test_concurrent_duplicate_execution_prevented` passed (`0.25s` standalone, `0.93s` under `--cov`, and in both full runs).

2. **Test Flush Ordering Before Assertion (`test_failed_execution_leaves_no_partial_state`)**
   - **Symptom:** Asserted `db_session.query(AuditLog).count() == initial_audit_count`, yielding `1 == 0`.
   - **Root Cause:** `session_factory` sets `autoflush=False`; `initial_audit_count` was read before `db_session.commit()` flushed the `COMPLIANCE_APPROVED` audit log created by `validate_and_authorize`.
   - **Resolution:** Added `db_session.commit()` after `validate_and_authorize` and before recording `initial_audit_count` so only the failed execution's rollback is measured.
   - **Verification:** Passed in both full runs and standalone invariant run.

---

## 3. Application Bugs Discovered
- **SQLite Concurrent Write Lock-Upgrade Failure (`backend/src/database/session.py`):** Fixed as documented above so concurrent `ExecutionEngine` submissions against SQLite serialize cleanly instead of raising `OperationalError: database is locked`.
- **Docker Startup 502 Race (identified & resolved prior to final test cycle):** Blocking `bootstrap_and_run.py` prevented Uvicorn from binding port `8000` for ~134s while Nginx started immediately; resolved via background bootstrap in `main.py` `lifespan` and `depends_on: backend: condition: service_healthy` in `docker-compose.yml`.

---

## 4. Coverage Gaps in Critical Modules (from `--cov-branch`)
- **`backend/src/portfolio/rebalancer.py` (81% combined; 18 missed lines, 18 partial branches):** Defensive skip branches for inactive/zero-price assets during SELL/BUY loops, `sell_budget < min_trade_notional`, and `total_cash_out > available_cash_to_spend` edge branches.
- **`backend/src/risk/metrics.py` (83% combined; 9 missed lines, 9 partial branches):** `proj_nav <= 0`, non-finite metric circuit breaker, and single-asset 1D `cov.ndim == 0` scalar reshape path.
- **`backend/src/orchestration/graph.py` (84% combined; 6 missed lines, 6 partial branches):** `halt_reason` early-exit shortcut branches in conditional router predicates.
- **`backend/src/api/routes_governance.py` (84%) & `routes_simulations.py` (88%):** `auto_start=True` endpoint path (`67-70`), `409` duplicate start path (`84, 92`), `pause`/`resume` HTTP wrapper lines (`108, 113`), and optional filter branches.
- **`backend/src/database/session.py` (89%):** PostgreSQL `pool_size` / `max_overflow` branch (`23-24`, skipped on SQLite test DBs; exercised in Docker PostgreSQL runtime).
- **`backend/src/main.py` (97%):** `AUTO_BOOTSTRAP_SIMULATION=true` branch (`line 50`; verified via Docker Compose, disabled in isolated Pytest fixtures).
- **Frontend (`frontend/src/`):** Covered by TypeScript + Vite production build (`tsc -b && vite build`), but has no automated Vitest/RTL component tests (BLOCKED/not configured).

---

## 5. Remaining Unresolved Issues
- None within the Python backend test scope (`52/52` passing, `0` failures, `0` skips, `0` errors across two consecutive full runs).
- Live PostgreSQL `SELECT ... FOR UPDATE` row-locking contention is not exercised inside the SQLite-backed Pytest suite (PostgreSQL execution was validated end-to-end via `docker compose up --build`).

---

## 6. Exact Execution Commands

```bash
# Separate categories
.\venv\Scripts\pytest.exe backend/tests/unit
.\venv\Scripts\pytest.exe backend/tests/edge_cases
.\venv\Scripts\pytest.exe backend/tests/concurrency
.\venv\Scripts\pytest.exe backend/tests/adversarial
.\venv\Scripts\pytest.exe backend/tests/integration
.\venv\Scripts\pytest.exe backend/tests/invariants

# Full suite with statement and branch coverage
.\venv\Scripts\pytest.exe backend/tests --cov=backend/src --cov-branch --cov-report=term-missing

# Repeatability regression run
.\venv\Scripts\pytest.exe backend/tests -q
```
