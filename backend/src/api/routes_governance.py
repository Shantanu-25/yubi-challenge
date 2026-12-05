"""Agent monitoring, orders, compliance, executions, and reporting API routes."""

from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from database.session import get_db
from models.asset import Asset
from models.audit import AgentExecutionLog
from models.client import Client
from models.order import ComplianceValidation, ExecutedOrder, ProposedOrder
from reporting.service import (
    build_client_report,
    build_dashboard_summary,
    build_system_report,
    get_latest_simulation,
)
from schemas.api import (
    AgentLogResponse,
    AgentStatusSummary,
    ClientReportResponse,
    ComplianceValidationResponse,
    ExecutedOrderResponse,
    ProposedOrderResponse,
    SystemReportResponse,
)

router = APIRouter(tags=["Agents, Compliance & Reports"])


@router.get("/agents/status", response_model=list[AgentStatusSummary])
def get_agents_status(
    sim_run_id: Optional[UUID] = None,
    db: Session = Depends(get_db),
) -> list[AgentStatusSummary]:
    return build_dashboard_summary(db, sim_run_id=sim_run_id).agent_statuses


@router.get("/agents/logs", response_model=list[AgentLogResponse])
def get_agent_logs(
    sim_run_id: Optional[UUID] = None,
    agent_name: Optional[str] = None,
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
) -> list[AgentLogResponse]:
    sim = get_latest_simulation(db, sim_run_id)
    if sim is None:
        return []
    stmt = select(AgentExecutionLog).where(AgentExecutionLog.simulation_run_id == sim.id)
    if agent_name:
        stmt = stmt.where(AgentExecutionLog.agent_name == agent_name)
    rows = db.scalars(stmt.order_by(AgentExecutionLog.id.desc()).limit(limit)).all()
    return [
        AgentLogResponse(
            id=r.id,
            client_id=r.client_id,
            trade_date=r.trade_date,
            agent_name=r.agent_name,
            status=r.status,
            duration_ms=r.duration_ms,
            input_summary=r.input_summary,
            output_summary=r.output_summary,
            error_message=r.error_message,
            created_at=r.created_at,
        )
        for r in rows
    ]


@router.get("/orders/proposed", response_model=list[ProposedOrderResponse])
def list_proposed_orders(
    sim_run_id: Optional[UUID] = None,
    client_id: Optional[UUID] = None,
    status: Optional[str] = None,
    limit: int = Query(default=200, ge=1, le=1000),
    db: Session = Depends(get_db),
) -> list[ProposedOrderResponse]:
    sim = get_latest_simulation(db, sim_run_id)
    stmt = (
        select(ProposedOrder, Client, Asset)
        .join(Client, ProposedOrder.client_id == Client.id)
        .join(Asset, ProposedOrder.asset_id == Asset.id)
    )
    if sim is not None:
        stmt = stmt.where(ProposedOrder.simulation_run_id == sim.id)
    if client_id is not None:
        stmt = stmt.where(ProposedOrder.client_id == client_id)
    if status:
        stmt = stmt.where(ProposedOrder.status == status.upper())
    rows = db.execute(stmt.order_by(ProposedOrder.created_at.desc()).limit(limit)).all()
    return [
        ProposedOrderResponse(
            id=o.id,
            client_id=o.client_id,
            client_code=c.external_code,
            symbol=a.symbol,
            trade_date=o.trade_date,
            side=o.side,
            quantity=o.quantity,
            reference_price=o.reference_price,
            rationale=o.rationale,
            status=o.status,
            created_at=o.created_at,
        )
        for o, c, a in rows
    ]


@router.get("/compliance/validations", response_model=list[ComplianceValidationResponse])
def list_compliance_validations(
    sim_run_id: Optional[UUID] = None,
    decision: Optional[str] = None,
    limit: int = Query(default=200, ge=1, le=1000),
    db: Session = Depends(get_db),
) -> list[ComplianceValidationResponse]:
    sim = get_latest_simulation(db, sim_run_id)
    stmt = (
        select(ComplianceValidation, ProposedOrder, Client, Asset)
        .join(ProposedOrder, ComplianceValidation.proposed_order_id == ProposedOrder.id)
        .join(Client, ProposedOrder.client_id == Client.id)
        .join(Asset, ProposedOrder.asset_id == Asset.id)
    )
    if sim is not None:
        stmt = stmt.where(ProposedOrder.simulation_run_id == sim.id)
    if decision:
        stmt = stmt.where(ComplianceValidation.decision == decision.upper())
    rows = db.execute(stmt.order_by(ComplianceValidation.validated_at.desc()).limit(limit)).all()
    return [
        ComplianceValidationResponse(
            id=v.id,
            proposed_order_id=v.proposed_order_id,
            client_code=c.external_code,
            symbol=a.symbol,
            side=o.side,
            quantity=o.quantity,
            policy_version=v.policy_version,
            decision=v.decision,
            rejection_reasons=v.rejection_reasons or [],
            checks_detail=v.checks_detail or [],
            explanation=v.explanation,
            validated_at=v.validated_at,
            expires_at=v.expires_at,
        )
        for v, o, c, a in rows
    ]


@router.get("/executions", response_model=list[ExecutedOrderResponse])
def list_executions(
    sim_run_id: Optional[UUID] = None,
    client_id: Optional[UUID] = None,
    limit: int = Query(default=200, ge=1, le=1000),
    db: Session = Depends(get_db),
) -> list[ExecutedOrderResponse]:
    sim = get_latest_simulation(db, sim_run_id)
    stmt = (
        select(ExecutedOrder, Client, Asset)
        .join(Client, ExecutedOrder.client_id == Client.id)
        .join(Asset, ExecutedOrder.asset_id == Asset.id)
    )
    if sim is not None:
        stmt = stmt.where(ExecutedOrder.simulation_run_id == sim.id)
    if client_id is not None:
        stmt = stmt.where(ExecutedOrder.client_id == client_id)
    rows = db.execute(stmt.order_by(ExecutedOrder.executed_at.desc()).limit(limit)).all()
    return [
        ExecutedOrderResponse(
            id=e.id,
            proposed_order_id=e.proposed_order_id,
            compliance_validation_id=e.compliance_validation_id,
            client_id=e.client_id,
            client_code=c.external_code,
            symbol=a.symbol,
            trade_date=e.trade_date,
            side=e.side,
            quantity=e.quantity,
            execution_price=e.execution_price,
            slippage_cost=e.slippage_cost,
            transaction_fee=e.transaction_fee,
            net_cash_delta=e.net_cash_delta,
            policy_version=e.policy_version,
            executed_at=e.executed_at,
        )
        for e, c, a in rows
    ]


@router.get("/reports/simulation/{sim_run_id}", response_model=SystemReportResponse)
def get_simulation_report(sim_run_id: UUID, db: Session = Depends(get_db)) -> SystemReportResponse:
    try:
        return build_system_report(db, sim_run_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/reports/client/{client_id}", response_model=ClientReportResponse)
def get_client_report(
    client_id: UUID,
    sim_run_id: Optional[UUID] = None,
    db: Session = Depends(get_db),
) -> ClientReportResponse:
    try:
        return build_client_report(db, client_id, sim_run_id=sim_run_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
