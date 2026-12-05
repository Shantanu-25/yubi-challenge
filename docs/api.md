# APMS REST API Reference

Base URL: `/api/v1` (Interactive OpenAPI/Swagger available at `/docs`).

- `GET /health` — Service & database health check.
- `GET /dashboard/summary` — Total AUM, overall return, trade counts, compliance violations, agent status summary.
- `GET /clients` — List 50 clients with risk tier filter, NAV, returns, volatility, Sharpe, drawdown, drift.
- `GET /clients/{client_id}` — Detailed client constraints, holdings, and summary.
- `GET /portfolios/{client_id}/holdings` — Current holdings, weights, cash balance, and allocation drift.
- `GET /portfolios/{client_id}/performance` — Historical daily `PortfolioSnapshot` series.
- `GET /assets` — Asset universe metadata.
- `GET /market/prices` — Simulated market bars and regimes.
- `POST /simulations` — Create a new seeded simulation (`seed`, `total_days`, `num_clients`, `auto_start`).
- `POST /simulations/{id}/start` — Start simulation (`?sync=true` for synchronous execution).
- `POST /simulations/{id}/pause` / `resume` / `reset` — Simulation lifecycle controls.
- `GET /simulations/{id}/status` — Progress percentage, current day, and summary metrics.
- `GET /agents/status` & `GET /agents/logs` — Per-agent run statistics and execution trace.
- `GET /orders/proposed` — Proposed rebalancing orders.
- `GET /compliance/validations` — Approved and rejected compliance validation records.
- `GET /executions` — Executed trade ledger with fees, slippage, and approval references.
- `GET /reports/simulation/{id}` & `GET /reports/client/{client_id}` — System-wide and client performance/compliance reports.

No API endpoint accepts a direct trade execution request; all executions originate strictly from the Compliance-validated pipeline.
