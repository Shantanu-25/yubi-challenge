"""Shared typed state for the LangGraph APMS orchestration workflow."""

from datetime import date
from typing import Any, Optional, TypedDict
from uuid import UUID

from schemas.domain import (
    ClientConstraintsDTO,
    ComplianceResultDTO,
    ExecutionResultDTO,
    MarketIntelDTO,
    ProposedOrderDraftDTO,
    RiskAssessmentDTO,
)


class APMSState(TypedDict, total=False):
    # Context identifiers
    simulation_run_id: UUID
    sim_date: date
    day_index: int
    client_id: UUID
    portfolio_id: UUID

    # Runtime dependencies (injected via config or non-serialized context dict)
    drift_threshold: float
    slippage_bps: float
    commission_bps: float
    is_rebalance_check_day: bool

    # Agent outputs
    client_constraints: Optional[ClientConstraintsDTO]
    market_intel: Optional[MarketIntelDTO]
    proposed_orders: list[ProposedOrderDraftDTO]
    risk_assessment: Optional[RiskAssessmentDTO]
    compliance_results: list[ComplianceResultDTO]
    execution_results: list[ExecutionResultDTO]
    monitoring_alerts: list[str]
    snapshot_summary: dict[str, Any]

    # Workflow status & diagnostics
    step_statuses: dict[str, str]
    errors: list[dict[str, Any]]
    halt_reason: Optional[str]
    agent_logs: list[dict[str, Any]]
