# APMS Automated Test Suite

Comprehensive Pytest suite verifying functional correctness, edge cases, system invariants, concurrency safety, adversarial compliance bypass protection, and full API/workflow integration.

## Structure

```text
backend/tests/
├── conftest.py                                  # Isolated SQLite WAL DBs, env cleanup, factories
├── unit/
│   ├── test_financial_engine.py                 # Valuation, Sharpe, MDD, costs, market seed, risk
│   ├── test_models.py                           # ORM relationships, enums, UNIQUE/CHECK constraints
│   ├── test_services.py                         # Rebalancer, covariance, execution cost basis, reporting
│   └── test_utils.py                            # Decimal math, SHA-256 hashing, logging, session_scope
├── edge_cases/
│   ├── test_invalid_inputs.py                   # Missing/contradictory profiles, stale prices, 422s
│   ├── test_boundary_conditions.py              # Zero NAV, 20-day cutoff, concentration/cash bounds
│   └── test_failure_scenarios.py                # Missing records, DB 503 outage, LangGraph halt paths
├── invariants/
│   ├── test_system_invariants.py                # 50-client simulation invariants & seed reproducibility
│   ├── test_data_consistency.py                 # Rollback atomicity, cross-client isolation, FK chain
│   └── test_business_rules.py                   # Order state transitions & batch cash-reserve rule
├── concurrency/
│   └── test_concurrency_and_idempotency.py      # 8-thread concurrent duplicate-execution prevention
├── adversarial/
│   └── test_compliance_and_bypass.py            # Bypass, tampering, policy drift, expiry, outage
└── integration/
    └── test_api_integration.py                  # Full REST API lifecycle, governance, 404/409/202
```

## Execution Commands

Run from the repository root (using `.\venv\Scripts\pytest.exe` on Windows or `pytest` inside an activated virtual environment):

- **All tests:**
  ```bash
  pytest backend/tests
  ```
- **Unit tests only:**
  ```bash
  pytest backend/tests/unit
  ```
- **Edge-case tests only:**
  ```bash
  pytest backend/tests/edge_cases
  ```
- **Invariant tests only:**
  ```bash
  pytest backend/tests/invariants
  ```
- **Integration tests only:**
  ```bash
  pytest backend/tests/integration
  ```
- **Concurrency & Adversarial tests:**
  ```bash
  pytest backend/tests/concurrency backend/tests/adversarial
  ```
- **Full suite with statement & branch coverage report:**
  ```bash
  pytest backend/tests --cov=backend/src --cov-branch --cov-report=term-missing
  ```

See [TEST_EXECUTION_REPORT.md](TEST_EXECUTION_REPORT.md) for the latest verified execution metrics and coverage analysis.
