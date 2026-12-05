"""Typed domain DTOs shared across agents, engines, and orchestration."""

from datetime import date, datetime
from decimal import Decimal
from typing import Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field


class ClientConstraintsDTO(BaseModel):
    client_id: UUID
    portfolio_id: UUID
    external_code: str
    client_status: str
    profile_valid: bool
    risk_tolerance: str
    objective_code: str
    horizon_years: int
    liquidity_need: str
    target_allocation: dict[str, Decimal]
    max_asset_concentration: Decimal
    max_portfolio_volatility: Decimal
    min_cash_reserve_pct: Decimal
    restricted_asset_symbols: list[str] = Field(default_factory=list)
    permitted_categories: list[str] = Field(default_factory=list)
    contradictions: list[str] = Field(default_factory=list)


class AssetMarketMetricDTO(BaseModel):
    asset_id: UUID
    symbol: str
    name: str
    category: str
    risk_class: str
    liquidity_tier: str
    allow_fractional: bool
    is_active: bool
    trade_date: date
    close_price: Decimal
    daily_return: Decimal
    rolling_return_20d: float
    rolling_vol_annualized: float
    expected_annual_return: float
    annual_volatility: float


class MarketIntelDTO(BaseModel):
    simulation_run_id: UUID
    trade_date: date
    day_index: int
    data_quality: Literal["OK", "STALE", "MISSING", "INVALID"]
    regime: str
    risk_free_rate: float
    asset_metrics: dict[str, AssetMarketMetricDTO] = Field(default_factory=dict)  # keyed by str(asset_id)
    abnormal_conditions: list[str] = Field(default_factory=list)
    quality_issues: list[str] = Field(default_factory=list)


class ProposedOrderDraftDTO(BaseModel):
    proposed_order_id: UUID
    client_id: UUID
    portfolio_id: UUID
    asset_id: UUID
    symbol: str
    trade_date: date
    side: Literal["BUY", "SELL"]
    quantity: Decimal
    reference_price: Decimal
    estimated_notional: Decimal
    rationale: str
    idempotency_key: str


class RiskAssessmentDTO(BaseModel):
    approved: bool
    current_volatility: float
    projected_volatility: float
    current_hhi: float
    projected_hhi: float
    max_single_weight_projected: float
    current_drawdown: float
    sharpe_ratio: Optional[float] = None
    rejection_reasons: list[str] = Field(default_factory=list)


class ComplianceCheckItem(BaseModel):
    rule_code: str
    rule_name: str
    passed: bool
    detail: str


class ComplianceResultDTO(BaseModel):
    proposed_order_id: UUID
    validation_id: Optional[UUID] = None
    policy_id: Optional[UUID] = None
    policy_version: int
    decision: Literal["APPROVED", "REJECTED"]
    payload_hash: str
    checks: list[ComplianceCheckItem] = Field(default_factory=list)
    rejection_reasons: list[str] = Field(default_factory=list)
    explanation: str = ""
    validated_at: datetime
    expires_at: datetime


class ExecutionResultDTO(BaseModel):
    proposed_order_id: UUID
    executed_order_id: Optional[UUID] = None
    compliance_validation_id: Optional[UUID] = None
    status: Literal["EXECUTED", "FAILED", "SKIPPED"]
    side: str
    symbol: str
    quantity: Decimal
    execution_price: Decimal
    slippage_cost: Decimal
    transaction_fee: Decimal
    net_cash_delta: Decimal
    error_message: Optional[str] = None
