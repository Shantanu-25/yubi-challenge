"""FastAPI REST request and response schemas."""

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Optional
from uuid import UUID

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    status: str
    database: str
    timestamp: datetime


class AgentStatusSummary(BaseModel):
    agent_name: str
    last_status: str
    total_runs: int
    failure_count: int
    avg_duration_ms: float


class DashboardSummary(BaseModel):
    simulation_run_id: Optional[UUID] = None
    simulation_status: str
    current_date: Optional[date] = None
    current_day_index: int = 0
    total_days: int = 504
    total_aum: Decimal
    initial_aum: Decimal
    overall_return_pct: float
    managed_accounts: int
    total_proposed_orders: int
    total_executed_trades: int
    pending_approvals: int
    rejected_trades: int
    compliance_violations_executed: int
    agent_statuses: list[AgentStatusSummary] = Field(default_factory=list)


class ClientSummary(BaseModel):
    id: UUID
    external_code: str
    name: str
    status: str
    risk_tolerance: str
    objective_code: str
    horizon_years: int
    initial_capital: Decimal
    portfolio_value: Decimal
    cash_balance: Decimal
    cumulative_return_pct: float
    volatility_annualized: Optional[float] = None
    sharpe_ratio: Optional[float] = None
    max_drawdown: float
    max_drift: float
    allocation: dict[str, float] = Field(default_factory=dict)


class HoldingItem(BaseModel):
    asset_id: UUID
    symbol: str
    name: str
    category: str
    quantity: Decimal
    avg_cost_basis: Decimal
    market_price: Decimal
    market_value: Decimal
    weight_pct: float


class PortfolioHoldingsResponse(BaseModel):
    client_id: UUID
    portfolio_id: UUID
    as_of_date: Optional[date] = None
    total_value: Decimal
    cash_balance: Decimal
    cash_weight_pct: float
    target_allocation: dict[str, float]
    current_allocation: dict[str, float]
    max_drift_pct: float
    holdings: list[HoldingItem]


class SnapshotPoint(BaseModel):
    snapshot_date: date
    day_index: int
    total_value: Decimal
    cash_balance: Decimal
    invested_value: Decimal
    daily_return: float
    cumulative_return: float
    volatility_annualized: Optional[float] = None
    sharpe_ratio: Optional[float] = None
    max_drawdown: float
    max_drift: float


class PortfolioPerformanceResponse(BaseModel):
    client_id: UUID
    portfolio_id: UUID
    snapshots: list[SnapshotPoint]


class ClientDetailResponse(BaseModel):
    summary: ClientSummary
    profile: dict[str, Any]
    holdings: PortfolioHoldingsResponse


class AssetResponse(BaseModel):
    id: UUID
    symbol: str
    name: str
    category: str
    risk_class: str
    liquidity_tier: str
    expected_annual_return: float
    annual_volatility: float
    base_price: Decimal
    allow_fractional: bool
    is_active: bool


class MarketPricePoint(BaseModel):
    trade_date: date
    day_index: int
    symbol: str
    category: str
    open_price: Decimal
    close_price: Decimal
    daily_return: float
    regime: str
    risk_free_rate: float


class SimCreateRequest(BaseModel):
    name: str = "APMS 2-Year Simulation"
    seed: int = Field(default=42, ge=0, le=2_147_483_647)
    total_days: int = Field(default=504, ge=5, le=1008)
    num_clients: int = Field(default=50, ge=1, le=1000)
    drift_threshold: float = Field(default=0.03, ge=0.005, le=0.5)
    slippage_bps: float = Field(default=5.0, ge=0.0, le=200.0)
    commission_bps: float = Field(default=5.0, ge=0.0, le=200.0)
    auto_start: bool = False


class SimStatusResponse(BaseModel):
    id: UUID
    name: str
    seed: int
    status: str
    start_date: date
    end_date: date
    current_date: Optional[date] = None
    current_day_index: int
    total_days: int
    progress_pct: float
    num_clients: int
    metrics_summary: dict[str, Any] = Field(default_factory=dict)
    error_message: Optional[str] = None
    created_at: datetime
    completed_at: Optional[datetime] = None


class ProposedOrderResponse(BaseModel):
    id: UUID
    client_id: UUID
    client_code: str
    symbol: str
    trade_date: date
    side: str
    quantity: Decimal
    reference_price: Decimal
    rationale: str
    status: str
    created_at: datetime


class ComplianceValidationResponse(BaseModel):
    id: UUID
    proposed_order_id: UUID
    client_code: str
    symbol: str
    side: str
    quantity: Decimal
    policy_version: int
    decision: str
    rejection_reasons: list[str]
    checks_detail: list[dict[str, Any]]
    explanation: str
    validated_at: datetime
    expires_at: datetime


class ExecutedOrderResponse(BaseModel):
    id: UUID
    proposed_order_id: UUID
    compliance_validation_id: UUID
    client_id: UUID
    client_code: str
    symbol: str
    trade_date: date
    side: str
    quantity: Decimal
    execution_price: Decimal
    slippage_cost: Decimal
    transaction_fee: Decimal
    net_cash_delta: Decimal
    policy_version: int
    executed_at: datetime


class AgentLogResponse(BaseModel):
    id: int
    client_id: Optional[UUID] = None
    trade_date: date
    agent_name: str
    status: str
    duration_ms: float
    input_summary: dict[str, Any]
    output_summary: dict[str, Any]
    error_message: Optional[str] = None
    created_at: datetime


class SystemReportResponse(BaseModel):
    simulation_run_id: UUID
    seed: int
    total_days: int
    num_clients: int
    initial_aum: Decimal
    final_aum: Decimal
    aggregate_return_pct: float
    avg_sharpe_ratio: Optional[float] = None
    worst_max_drawdown: float
    total_proposed_orders: int
    total_approved_orders: int
    total_rejected_orders: int
    total_executed_orders: int
    compliance_breaches_executed: int
    total_transaction_costs: Decimal
    rejection_breakdown: dict[str, int]
    risk_tier_summary: dict[str, dict[str, Any]]
    runtime_seconds: Optional[float] = None


class ClientReportResponse(BaseModel):
    client_id: UUID
    client_code: str
    name: str
    risk_tolerance: str
    objective_code: str
    initial_capital: Decimal
    final_value: Decimal
    cumulative_return_pct: float
    volatility_annualized: Optional[float] = None
    sharpe_ratio: Optional[float] = None
    max_drawdown: float
    proposed_orders_count: int
    approved_orders_count: int
    rejected_orders_count: int
    executed_orders_count: int
    compliance_breaches: int
    total_fees_and_slippage: Decimal
    target_allocation: dict[str, float]
    current_allocation: dict[str, float]
    top_rejection_reasons: list[str]
