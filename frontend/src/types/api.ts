export interface AgentStatusSummary {
  agent_name: string
  last_status: string
  total_runs: number
  failure_count: number
  avg_duration_ms: number
}

export interface DashboardSummary {
  simulation_run_id: string | null
  simulation_status: string
  current_date: string | null
  current_day_index: number
  total_days: number
  total_aum: string | number
  initial_aum: string | number
  overall_return_pct: number
  managed_accounts: number
  total_proposed_orders: number
  total_executed_trades: number
  pending_approvals: number
  rejected_trades: number
  compliance_violations_executed: number
  agent_statuses: AgentStatusSummary[]
}

export interface ClientSummary {
  id: string
  external_code: string
  name: string
  status: string
  risk_tolerance: string
  objective_code: string
  horizon_years: number
  initial_capital: string | number
  portfolio_value: string | number
  cash_balance: string | number
  cumulative_return_pct: number
  volatility_annualized: number | null
  sharpe_ratio: number | null
  max_drawdown: number
  max_drift: number
  allocation: Record<string, number>
}

export interface HoldingItem {
  asset_id: string
  symbol: string
  name: string
  category: string
  quantity: string | number
  avg_cost_basis: string | number
  market_price: string | number
  market_value: string | number
  weight_pct: number
}

export interface PortfolioHoldingsResponse {
  client_id: string
  portfolio_id: string
  as_of_date: string | null
  total_value: string | number
  cash_balance: string | number
  cash_weight_pct: number
  target_allocation: Record<string, number>
  current_allocation: Record<string, number>
  max_drift_pct: number
  holdings: HoldingItem[]
}

export interface ClientDetailResponse {
  summary: ClientSummary
  profile: {
    risk_tolerance: string
    horizon_years: number
    liquidity_need: string
    target_allocation: Record<string, number>
    max_asset_concentration: number
    max_portfolio_volatility: number
    min_cash_reserve_pct: number
    restricted_asset_symbols: string[]
    permitted_categories: string[]
    is_valid: boolean
  }
  holdings: PortfolioHoldingsResponse
}

export interface SnapshotPoint {
  snapshot_date: string
  day_index: number
  total_value: string | number
  cash_balance: string | number
  invested_value: string | number
  daily_return: number
  cumulative_return: number
  volatility_annualized: number | null
  sharpe_ratio: number | null
  max_drawdown: number
  max_drift: number
}

export interface PortfolioPerformanceResponse {
  client_id: string
  portfolio_id: string
  snapshots: SnapshotPoint[]
}

export interface SimStatusResponse {
  id: string
  name: string
  seed: number
  status: string
  start_date: string
  end_date: string
  current_date: string | null
  current_day_index: number
  total_days: number
  progress_pct: number
  num_clients: number
  metrics_summary: Record<string, unknown>
  error_message: string | null
  created_at: string
  completed_at: string | null
}

export interface ComplianceValidationResponse {
  id: string
  proposed_order_id: string
  client_code: string
  symbol: string
  side: string
  quantity: string | number
  policy_version: number
  decision: string
  rejection_reasons: string[]
  checks_detail: Array<{ rule_code: string; rule_name: string; passed: boolean; detail: string }>
  explanation: string
  validated_at: string
  expires_at: string
}

export interface ExecutedOrderResponse {
  id: string
  proposed_order_id: string
  compliance_validation_id: string
  client_id: string
  client_code: string
  symbol: string
  trade_date: string
  side: string
  quantity: string | number
  execution_price: string | number
  slippage_cost: string | number
  transaction_fee: string | number
  net_cash_delta: string | number
  policy_version: number
  executed_at: string
}

export interface AgentLogResponse {
  id: number
  client_id: string | null
  trade_date: string
  agent_name: string
  status: string
  duration_ms: number
  input_summary: Record<string, unknown>
  output_summary: Record<string, unknown>
  error_message: string | null
  created_at: string
}

export interface SystemReportResponse {
  simulation_run_id: string
  seed: number
  total_days: number
  num_clients: number
  initial_aum: string | number
  final_aum: string | number
  aggregate_return_pct: number
  avg_sharpe_ratio: number | null
  worst_max_drawdown: number
  total_proposed_orders: number
  total_approved_orders: number
  total_rejected_orders: number
  total_executed_orders: number
  compliance_breaches_executed: number
  total_transaction_costs: string | number
  rejection_breakdown: Record<string, number>
  risk_tier_summary: Record<string, { accounts: number; avg_return_pct: number; avg_max_drawdown_pct: number }>
  runtime_seconds: number | null
}

export interface MarketPricePoint {
  trade_date: string
  day_index: number
  symbol: string
  category: string
  open_price: string | number
  close_price: string | number
  daily_return: number
  regime: string
  risk_free_rate: number
}
