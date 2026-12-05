# APMS System & Multi-Agent Architecture

## Modular Monolith Design
APMS uses a modular monolith backend (`FastAPI + SQLAlchemy 2.0 + LangGraph + PostgreSQL 16`) paired with a `React + TypeScript + Vite` dashboard. Keeping the orchestration, compliance enforcement, and execution engines inside a single ACID-transactional boundary guarantees that compliance validation, row-level locking, balance mutation, and audit logging share atomic database guarantees without distributed serialization latency.

## 7-Agent LangGraph Workflow
1. **ClientProfilingAgent** (`agents/client_profiling.py`): Validates client status, profile completeness, allocation sum, and risk limits.
2. **MarketIntelligenceAgent** (`agents/market_intelligence.py`): Validates daily market prices (`close_price > 0`, date freshness), computes 20-day rolling metrics, and detects `BULL`/`BEAR`/`SIDEWAYS`/`VOLATILITY_SHOCK` regimes.
3. **PortfolioStrategyAgent** (`agents/portfolio_strategy.py`): Computes exact NAV, weights, and category drift; generates deterministic SELL-first then BUY rebalancing `ProposedOrder` records bound via SHA-256 `payload_hash`.
4. **RiskManagementAgent** (`agents/risk_management.py`): Computes Markowitz annualized covariance ($\Sigma = \text{Cov}(R)\times 252$), projected volatility ($\sqrt{w^\top \Sigma w}$), HHI, and concentration checks.
5. **ComplianceSuitabilityAgent** (`agents/compliance_agent.py`): Submits proposals sequentially (updating projected cash/holdings) to the centralized deterministic `ComplianceEngine`.
6. **TradeExecutionAgent** (`agents/trade_execution.py`): Submits strictly `APPROVED` orders to `ExecutionEngine` inside row-locked transactions.
7. **PortfolioMonitoringReportingAgent** (`agents/monitoring_reporting.py`): Records daily `PortfolioSnapshot` metrics (NAV, returns, volatility, Sharpe, Max Drawdown, drift) and monitoring alerts.

## Fail-Closed Transitions
- Any invalid profile, stale/missing market data, risk rejection, compliance rejection, or agent exception routes directly to `monitoring_reporting` and never enters `trade_execution`.
