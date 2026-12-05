# Compliance Enforcement & Authorization Boundary

## Separation of Duties
LLMs and strategy agents never have direct authority to modify portfolio cash or holdings. Only `ExecutionEngine.execute_order` (`backend/src/execution/executor.py`) mutates `portfolios` and `portfolio_holdings`.

## 12 Mandatory Deterministic Checks (`ComplianceEngine`)
1. `CLIENT_ELIGIBILITY`: Active client, valid profile, and matching portfolio ownership.
2. `ASSET_ELIGIBILITY`: Active asset within client's `permitted_categories`.
3. `RESTRICTED_ASSET`: Symbol excluded from client's `restricted_asset_symbols`.
4. `RISK_SUITABILITY`: Asset `risk_class` permitted by active policy `suitability_matrix` for client's `risk_tolerance`.
5. `MARKET_DATA_FRESHNESS`: `data_quality == "OK"`, matching `trade_date`, and positive price.
6. `ORDER_QTY_AND_BALANCE`: Positive quantity; sufficient cash (BUY incl. slippage + fees) or holdings (SELL).
7. `ASSET_CONCENTRATION`: Post-trade single-asset weight $\le$ `max_asset_concentration`.
8. `CATEGORY_EXPOSURE`: Post-trade category weight $\le$ policy `category_caps`.
9. `LIQUIDITY_REQUIREMENT`: Asset `liquidity_tier` allowed for client's `liquidity_need`.
10. `CASH_RESERVE`: Post-trade cash $\ge$ `min_cash_reserve_pct * post_trade_NAV`.
11. `PORTFOLIO_RISK_CEILING`: Projected volatility $\le$ `max_portfolio_volatility`.
12. `ORDER_INTEGRITY_AND_DEDUP`: No prior `ExecutedOrder` and matching SHA-256 `payload_hash`.

## Execution Boundary In-Transaction Verification
Inside a `SELECT ... FOR UPDATE` savepoint/transaction, `ExecutionEngine` re-verifies:
- `compliance_validation_id` exists and `decision == "APPROVED"`.
- `validation.policy_version == active_policy.version` (prevents stale policy drift).
- `validation.expires_at >= now` (prevents expired approvals).
- Recomputed SHA-256 `payload_hash` matches both `ProposedOrder` and `ComplianceValidation`.
- `idempotency_key` and `UNIQUE(proposed_order_id)` prevent duplicate execution.

*Note: All rules represent configurable simulated investment policies, distinct from real-world regulatory compliance.*
