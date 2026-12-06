# APMS Technical Submission

- **Candidate Name:** `Shantanu Giri`
- **Institution:** `VIT BHOPAL UNIVERSITY`
- **Roll Number:** `23BCG10120`
- **Repository URL:** `https://github.com/Shantanu-25/yubi-challenge`
- **Target Commit SHA:** `28118d0 (HEAD -> master, Yubi/master) Initial Commit`

---

## 1. Problem Definition
Autonomous Portfolio Management System (APMS) addresses continuous multi-agent asset management across 50 independent client accounts over a simulated two-year (504-trading-day) horizon. The primary engineering challenge is combining autonomous portfolio rebalancing with hard deterministic guarantees: zero unsuitable trades, zero compliance breaches, zero duplicate executions, exact cash/holdings accounting, and sub-three-minute reproducible execution.

## 2. Solution Approach with Use Case
Wealth advisors manage heterogeneous clients spanning Conservative, Moderate, and Aggressive mandates with distinct concentration caps, volatility ceilings, liquidity tiers, cash reserves, and asset restrictions. APMS models 18 synthetic instruments across six asset categories under Markov-switching market regimes (`BULL`, `SIDEWAYS`, `BEAR`, `VOLATILITY_SHOCK`) and a Vasicek interest-rate process. Daily portfolio drift and risk evaluations trigger a seven-agent workflow that proposes, stress-tests, compliance-validates, and atomically executes rebalancing orders while recording full decision lineage.

## 3. User Interface Design
Built with React 18, TypeScript, Vite, Tailwind CSS, and Recharts, the dashboard functions as a wealth management workbench rather than a generic admin panel:
- **Overview:** Aggregate AUM, cumulative return, trade funnel, compliance breach counter (`0`), and live seven-agent health.
- **50 Client Accounts & Detail View:** Filterable portfolio table with drilldowns showing historical NAV curves, current vs. target allocation bars, holdings, and trade history.
- **Agent Monitor & Compliance Center:** Per-agent latency/traces and searchable approval/rejection audit logs with structured rule explanations.
- **Simulation Controls & Reports:** Seeded run creation, pause/resume/reset, market regime replay, and risk-tier performance reports.

## 4. System Architecture & Technical Approach
APMS implements a modular monolith (`FastAPI`, `Pydantic v2`, `SQLAlchemy 2.0`, `PostgreSQL 16`, `LangGraph`) chosen over microservices so compliance validation, row locking, balance mutation, and audit logging execute within a single ACID transaction boundary without network serialization latency across 25,200 daily client evaluations.

The LangGraph `StateGraph` passes typed `APMSState` sequentially through `ClientProfilingAgent`, `MarketIntelligenceAgent`, `PortfolioStrategyAgent`, `RiskManagementAgent`, `ComplianceSuitabilityAgent`, `TradeExecutionAgent`, and `PortfolioMonitoringReportingAgent`. All financial math uses `Decimal` (`NUMERIC(20, 8)`) for accounting and `NumPy` (`float64`) for annualized Markowitz covariance ($\sigma_p^2 = w^\top \Sigma w$), Sharpe ratio, and maximum drawdown. Agents run deterministically by default so LLMs never directly authorize or mutate financial state.

## 5. Invariants, Concurrency & Edge Conditions
Ten formal invariants are enforced and verified by Pytest:
- **Non-Bypassable Execution Boundary:** `ExecutionEngine.execute_order` refuses calls lacking an `APPROVED` `ComplianceValidation` ID, matching `policy_version`, unexpired `expires_at`, and matching SHA-256 `payload_hash` bound to `(order_id, client_id, portfolio_id, asset_id, side, quantity, reference_price, policy_version)`.
- **Concurrency & Idempotency:** Row locks (`SELECT ... FOR UPDATE`), `UNIQUE(proposed_order_id)`, and `idempotency_key` constraints allow exactly one fill under 8-thread concurrent submission.
- **Fail-Closed Handling:** Stale/non-positive prices, missing profiles, policy drift between approval and execution, or compliance engine exceptions halt execution before `TradeExecutionAgent` is reached.

## 6. Empirical Benchmarks & Performance Metrics
Measured on Windows 11 (`Python 3.13.1`, 16 CPUs, `15.63 GB` RAM) via `scripts/benchmark.py`:
- **1× Baseline (`50 clients × 504 days = 25,200 evaluations`, `seed=42`):** Total `106.745s` (`0.331s` setup, `106.414s` simulation), peak RSS `139.09 MB`. AUM moved from `$67,775,000.00` to `$66,986,467.89` (`-1.16%`); `598` proposed, `598` executed, `0` compliance breaches. Agent p50/p99 latencies: Strategy `0.565/1.240 ms`, Risk `0.580/2.135 ms`, Compliance `19.724/26.592 ms`, Execution `30.459/43.405 ms`.
- **10× Scale (`500 clients × 60 days = 30,000 evaluations`):** Total `139.596s`, peak RSS `142.12 MB`; `4,666` proposed, `4,664` executed, `2` rejected, `0` compliance breaches.
- **Automated Tests:** `16/16` Pytest cases passing (unit, API integration, 8-thread concurrency, adversarial bypass, and 50-client invariants).

## 7. Trade-Off Analysis & Scalability Limits
Using a single-process modular monolith with per-day commits keeps the 2-year simulation under two minutes (`106.7s < 180s`) and simplifies transactional integrity, at the cost of single-node CPU bounds at 100× scale. Primary bottlenecks are per-day sequential ORM snapshot writes and per-client LangGraph invocation overhead; scaling beyond 500 daily clients is achieved by sharding disjoint client portfolios across worker pools and batching `PortfolioSnapshot` bulk inserts.

## 8. AI Assistance Audit Log
- **Tools Used:** AI coding assistant used for module scaffolding, test drafting, and TypeScript dashboard generation.
- **Detected Flaws & Corrections:**
  1. *Circular Package Import:* Eagerly exporting `build_apms_graph` in `orchestration/__init__.py` while `agents/base.py` imported `APMSState` from `orchestration.state` caused an `ImportError` during app load. Fixed by isolating `orchestration/__init__.py` exports and verifying `main.app` startup.
  2. *Windows SQLite Handle Retention:* `scripts/benchmark.py` failed cleanup (`WinError 32`) because SQLAlchemy's engine pool retained a file handle on exit of `tempfile.TemporaryDirectory`. Fixed by calling `get_engine().dispose()` in `finally` and verified via clean full benchmark execution.
  3. *TypeScript `ImportMeta.env` Error:* Initial `tsc -b` failed on `import.meta.env`; fixed by adding `vite-env.d.ts` and verifying `npm run build`.
