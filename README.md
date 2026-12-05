# Autonomous Portfolio Management System (APMS)

A deterministic, reproducible multi-agent portfolio management platform engineered to autonomously manage **50 independent client accounts** across a simulated **two-year (504-trading-day) horizon** with **zero compliance breaches** and **zero unsuitable trades**.

---

## Core Features

- **50 Heterogeneous Client Portfolios:** Distinct initial capital, risk tolerance (`CONSERVATIVE`, `MODERATE`, `AGGRESSIVE`), investment horizons, liquidity needs, target category allocations, concentration caps, volatility ceilings, cash reserves, and restricted asset lists.
- **Seeded Synthetic Market Engine:** 18 instruments across Equities, Government Bonds, Corporate Bonds, ETFs, Money Market, and Cash Equivalents driven by a seeded `PCG64` Markov-switching regime simulator (`BULL`, `SIDEWAYS`, `BEAR`, `VOLATILITY_SHOCK`), Vasicek risk-free rate path, and Cholesky-correlated asset returns.
- **7-Agent LangGraph Workflow:** Typed shared state (`APMSState`) orchestrating:
  1. `ClientProfilingAgent` → 2. `MarketIntelligenceAgent` → 3. `PortfolioStrategyAgent` → 4. `RiskManagementAgent` → 5. `ComplianceSuitabilityAgent` → 6. `TradeExecutionAgent` → 7. `PortfolioMonitoringReportingAgent`.
- **Non-Bypassable Compliance Boundary:** Centralized deterministic 12-rule `ComplianceEngine` with versioned policies (`InvestmentPolicy`), SHA-256 order-to-approval payload binding, approval expiry, and fail-closed defaults. `ExecutionEngine` re-verifies every approval inside a row-locked (`SELECT ... FOR UPDATE`) database transaction.
- **Wealth Management Dashboard:** React + TypeScript + Vite + Tailwind CSS + Recharts UI for AUM overview, 50-account drilldowns, agent pipeline monitoring, compliance center, simulation controls, and system/client reports.

---

## Architecture Overview

```text
React Dashboard (Vite / Tailwind / Recharts)
        │  REST (Axios)
        ▼
FastAPI Backend (Pydantic v2 / OpenAPI)
        ├── SimulationCoordinator (50 clients × 504 days)
        ├── MarketSimulator (Seeded PCG64 + Cholesky + Regimes)
        ├── LangGraph StateGraph (7 bounded agents, fail-closed routing)
        │       ├── Portfolio & Risk Engines (Decimal NAV, Markowitz Cov, Sharpe, MDD)
        │       ├── ComplianceEngine (12 deterministic rules, policy versioning)
        │       └── ExecutionEngine (Locked TX, idempotency, SHA-256 verification)
        └── PostgreSQL 16 (SQLAlchemy 2.0, normalized 15-table audit schema)
```

For detailed specifications, see [architecture.md](docs/architecture.md), [compliance.md](docs/compliance.md), [simulation.md](docs/simulation.md), and [api.md](docs/api.md).

---

## Dashboard Screenshots

### Dashboard Overview
![Dashboard Overview](docs/screenshots/overview.jpg)

### Client Balances (50 Accounts)
![Client Balances (50 Accounts)](docs/screenshots/clients-balances.jpg)

### Compliance Enforcement Center
![Compliance Enforcement Center](docs/screenshots/compliance-center.jpg)

### Performance & Compliance Report
![Performance and Compliance Report](docs/screenshots/reports.jpg)

### Simulation Schedule & Market Replay
![Simulation Schedule and Market Replay](docs/screenshots/simulation-controls.jpg)

---

## Quick Start (One-Command Docker Execution)

```bash
docker compose up --build
```

This single command builds the backend and frontend containers, starts PostgreSQL 16, initializes the schema, seeds 50 clients and 504 trading days (`seed=42`), launches the 2-year simulation in the background while serving live progress, and exposes:
- **Frontend Dashboard:** http://localhost:3000
- **Backend REST API & Swagger UI:** http://localhost:8000/docs

---

## Local Development Setup

### Environment Variables
Copy `.env.example` to `.env` and adjust as needed (`DATABASE_URL`, `DEFAULT_SIMULATION_SEED`, `LLM_MODE=deterministic`).

### Backend
```bash
python -m venv venv
# Windows: .\venv\Scripts\activate  |  Linux/Mac: source venv/bin/activate
pip install -e "./backend[dev]"
uvicorn main:app --reload --app-dir backend/src
```

### Frontend
```bash
cd frontend
npm install
npm run dev
```

---

## Testing & Benchmarking

### Run Automated Test Suite (Unit, Edge Cases, Invariants, Integration, Concurrency, Adversarial)
```bash
pytest backend/tests
pytest backend/tests/unit
pytest backend/tests/edge_cases
pytest backend/tests/invariants
pytest backend/tests/integration
pytest backend/tests --cov=backend/src --cov-report=term-missing
```
See [backend/tests/README.md](backend/tests/README.md) for the complete test suite documentation.

### Run CLI 2-Year Simulation
```bash
python scripts/run_simulation.py --seed 42 --days 504 --clients 50
```

### Run Empirical Benchmarks (1× and 10× Workloads)
```bash
python scripts/benchmark.py
```

### Measured Sample Output (`seed=42`, `50 clients`, `504 days`)
- **Total Runtime:** `106.745s` (`0.331s` setup + `106.414s` simulation)
- **Peak RSS Memory:** `139.09 MB`
- **Initial AUM → Final AUM:** `$67,775,000.00` → `$66,986,467.89` (`-1.16%`)
- **Order Funnel:** `598` proposed, `598` approved, `598` executed, `0` compliance breaches executed
- **10× Scale (`500 clients × 60 days = 30,000 evaluations`):** `139.596s`, `142.12 MB` RSS, `4,664` executed, `2` rejected, `0` compliance breaches
