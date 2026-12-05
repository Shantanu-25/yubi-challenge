"""Reporting and dashboard aggregation queries."""

from decimal import Decimal
from typing import Optional
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from models.audit import AgentExecutionLog
from models.client import Client, ClientProfile, InvestmentObjective
from models.order import ComplianceValidation, ExecutedOrder, ProposedOrder
from models.portfolio import Portfolio, PortfolioSnapshot
from models.simulation import SimulationRun
from schemas.api import (
    AgentStatusSummary,
    ClientReportResponse,
    DashboardSummary,
    SystemReportResponse,
)
from utils.decimal_math import ZERO, q2, q8


def get_latest_simulation(db: Session, sim_run_id: Optional[UUID] = None) -> Optional[SimulationRun]:
    if sim_run_id is not None:
        return db.get(SimulationRun, sim_run_id)
    return db.scalar(select(SimulationRun).order_by(SimulationRun.created_at.desc()))


def build_dashboard_summary(db: Session, sim_run_id: Optional[UUID] = None) -> DashboardSummary:
    sim = get_latest_simulation(db, sim_run_id)
    portfolios = db.scalars(select(Portfolio)).all()
    total_aum = q2(sum((p.total_value for p in portfolios), ZERO))
    initial_aum = q2(sum((p.initial_capital for p in portfolios), ZERO))
    overall_ret = (
        ((float(total_aum) / float(initial_aum)) - 1.0) * 100.0
        if initial_aum > ZERO
        else 0.0
    )

    if sim is None:
        return DashboardSummary(
            simulation_status="IDLE",
            total_aum=total_aum,
            initial_aum=initial_aum,
            overall_return_pct=round(overall_ret, 2),
            managed_accounts=len(portfolios),
            total_proposed_orders=0,
            total_executed_trades=0,
            pending_approvals=0,
            rejected_trades=0,
            compliance_violations_executed=0,
            agent_statuses=[],
        )

    total_proposed = db.scalar(
        select(func.count(ProposedOrder.id)).where(ProposedOrder.simulation_run_id == sim.id)
    ) or 0
    total_executed = db.scalar(
        select(func.count(ExecutedOrder.id)).where(ExecutedOrder.simulation_run_id == sim.id)
    ) or 0
    pending_approvals = db.scalar(
        select(func.count(ProposedOrder.id)).where(
            ProposedOrder.simulation_run_id == sim.id,
            ProposedOrder.status == "PENDING",
        )
    ) or 0
    rejected_trades = db.scalar(
        select(func.count(ProposedOrder.id)).where(
            ProposedOrder.simulation_run_id == sim.id,
            ProposedOrder.status.in_(["RISK_REJECTED", "COMPLIANCE_REJECTED"]),
        )
    ) or 0

    # Verify zero executed orders lack an APPROVED validation
    breaches_executed = db.scalar(
        select(func.count(ExecutedOrder.id))
        .join(ComplianceValidation, ExecutedOrder.compliance_validation_id == ComplianceValidation.id)
        .where(
            ExecutedOrder.simulation_run_id == sim.id,
            ComplianceValidation.decision != "APPROVED",
        )
    ) or 0

    agent_rows = db.execute(
        select(
            AgentExecutionLog.agent_name,
            func.count(AgentExecutionLog.id),
            func.avg(AgentExecutionLog.duration_ms),
        )
        .where(AgentExecutionLog.simulation_run_id == sim.id)
        .group_by(AgentExecutionLog.agent_name)
    ).all()

    agent_statuses: list[AgentStatusSummary] = []
    for name, count, avg_ms in agent_rows:
        fail_count = db.scalar(
            select(func.count(AgentExecutionLog.id)).where(
                AgentExecutionLog.simulation_run_id == sim.id,
                AgentExecutionLog.agent_name == name,
                AgentExecutionLog.status == "FAILED",
            )
        ) or 0
        last_row = db.scalar(
            select(AgentExecutionLog)
            .where(
                AgentExecutionLog.simulation_run_id == sim.id,
                AgentExecutionLog.agent_name == name,
            )
            .order_by(AgentExecutionLog.id.desc())
        )
        agent_statuses.append(
            AgentStatusSummary(
                agent_name=name,
                last_status=last_row.status if last_row else "IDLE",
                total_runs=int(count),
                failure_count=int(fail_count),
                avg_duration_ms=round(float(avg_ms or 0.0), 3),
            )
        )

    return DashboardSummary(
        simulation_run_id=sim.id,
        simulation_status=sim.status,
        current_date=sim.current_date,
        current_day_index=sim.current_day_index,
        total_days=sim.total_days,
        total_aum=total_aum,
        initial_aum=initial_aum,
        overall_return_pct=round(overall_ret, 2),
        managed_accounts=len(portfolios),
        total_proposed_orders=int(total_proposed),
        total_executed_trades=int(total_executed),
        pending_approvals=int(pending_approvals),
        rejected_trades=int(rejected_trades),
        compliance_violations_executed=int(breaches_executed),
        agent_statuses=agent_statuses,
    )


def build_system_report(db: Session, sim_run_id: UUID) -> SystemReportResponse:
    sim = db.get(SimulationRun, sim_run_id)
    if sim is None:
        raise ValueError("SimulationRun not found")

    portfolios = db.scalars(select(Portfolio)).all()
    initial_aum = q2(sum((p.initial_capital for p in portfolios), ZERO))
    final_aum = q2(sum((p.total_value for p in portfolios), ZERO))
    agg_ret = ((float(final_aum) / float(initial_aum)) - 1.0) * 100.0 if initial_aum > ZERO else 0.0

    # Latest snapshot per portfolio
    sharpes: list[float] = []
    worst_mdd = 0.0
    tier_buckets: dict[str, list[tuple[float, float]]] = {}

    for p in portfolios:
        snap = db.scalar(
            select(PortfolioSnapshot)
            .where(
                PortfolioSnapshot.simulation_run_id == sim_run_id,
                PortfolioSnapshot.portfolio_id == p.id,
            )
            .order_by(PortfolioSnapshot.day_index.desc())
        )
        profile = db.scalar(select(ClientProfile).where(ClientProfile.client_id == p.client_id))
        if snap is not None:
            if snap.sharpe_ratio is not None:
                sharpes.append(float(snap.sharpe_ratio))
            if float(snap.max_drawdown) < worst_mdd:
                worst_mdd = float(snap.max_drawdown)
            if profile:
                tier_buckets.setdefault(profile.risk_tolerance, []).append(
                    (float(snap.cumulative_return) * 100.0, float(snap.max_drawdown) * 100.0)
                )

    avg_sharpe = round(sum(sharpes) / len(sharpes), 4) if sharpes else None

    proposed_count = db.scalar(
        select(func.count(ProposedOrder.id)).where(ProposedOrder.simulation_run_id == sim_run_id)
    ) or 0
    approved_count = db.scalar(
        select(func.count(ComplianceValidation.id))
        .join(ProposedOrder)
        .where(
            ProposedOrder.simulation_run_id == sim_run_id,
            ComplianceValidation.decision == "APPROVED",
        )
    ) or 0
    rejected_vals = db.scalars(
        select(ComplianceValidation)
        .join(ProposedOrder)
        .where(
            ProposedOrder.simulation_run_id == sim_run_id,
            ComplianceValidation.decision == "REJECTED",
        )
    ).all()
    executed_rows = db.scalars(
        select(ExecutedOrder).where(ExecutedOrder.simulation_run_id == sim_run_id)
    ).all()

    total_costs = q2(sum((e.slippage_cost + e.transaction_fee for e in executed_rows), ZERO))
    breaches = db.scalar(
        select(func.count(ExecutedOrder.id))
        .join(ComplianceValidation, ExecutedOrder.compliance_validation_id == ComplianceValidation.id)
        .where(
            ExecutedOrder.simulation_run_id == sim_run_id,
            ComplianceValidation.decision != "APPROVED",
        )
    ) or 0

    rejection_breakdown: dict[str, int] = {}
    for rv in rejected_vals:
        for r in rv.rejection_reasons or []:
            code = r.split(":")[0].strip()
            rejection_breakdown[code] = rejection_breakdown.get(code, 0) + 1

    tier_summary = {}
    for tier, vals in tier_buckets.items():
        tier_summary[tier] = {
            "accounts": len(vals),
            "avg_return_pct": round(sum(v[0] for v in vals) / len(vals), 2),
            "avg_max_drawdown_pct": round(sum(v[1] for v in vals) / len(vals), 2),
        }

    return SystemReportResponse(
        simulation_run_id=sim.id,
        seed=sim.seed,
        total_days=sim.total_days,
        num_clients=sim.num_clients,
        initial_aum=initial_aum,
        final_aum=final_aum,
        aggregate_return_pct=round(agg_ret, 2),
        avg_sharpe_ratio=avg_sharpe,
        worst_max_drawdown=round(worst_mdd * 100.0, 2),
        total_proposed_orders=int(proposed_count),
        total_approved_orders=int(approved_count),
        total_rejected_orders=len(rejected_vals),
        total_executed_orders=len(executed_rows),
        compliance_breaches_executed=int(breaches),
        total_transaction_costs=total_costs,
        rejection_breakdown=rejection_breakdown,
        risk_tier_summary=tier_summary,
        runtime_seconds=(sim.metrics_summary or {}).get("runtime_seconds"),
    )


def build_client_report(
    db: Session, client_id: UUID, sim_run_id: Optional[UUID] = None
) -> ClientReportResponse:
    client = db.get(Client, client_id)
    if client is None:
        raise ValueError("Client not found")
    profile = db.scalar(select(ClientProfile).where(ClientProfile.client_id == client_id))
    portfolio = db.scalar(select(Portfolio).where(Portfolio.client_id == client_id))
    if profile is None or portfolio is None:
        raise ValueError("Client profile or portfolio missing")
    obj = db.get(InvestmentObjective, profile.objective_id)

    sim = get_latest_simulation(db, sim_run_id)
    snap = None
    if sim is not None:
        snap = db.scalar(
            select(PortfolioSnapshot)
            .where(
                PortfolioSnapshot.simulation_run_id == sim.id,
                PortfolioSnapshot.portfolio_id == portfolio.id,
            )
            .order_by(PortfolioSnapshot.day_index.desc())
        )

    proposed_q = select(ProposedOrder).where(ProposedOrder.client_id == client_id)
    if sim is not None:
        proposed_q = proposed_q.where(ProposedOrder.simulation_run_id == sim.id)
    proposed = db.scalars(proposed_q).all()

    executed_q = select(ExecutedOrder).where(ExecutedOrder.client_id == client_id)
    if sim is not None:
        executed_q = executed_q.where(ExecutedOrder.simulation_run_id == sim.id)
    executed = db.scalars(executed_q).all()

    vals = db.scalars(
        select(ComplianceValidation)
        .join(ProposedOrder)
        .where(ProposedOrder.client_id == client_id)
    ).all()
    approved_cnt = sum(1 for v in vals if v.decision == "APPROVED")
    rejected_cnt = sum(1 for v in vals if v.decision == "REJECTED")
    reasons: list[str] = []
    for v in vals:
        if v.decision == "REJECTED":
            reasons.extend(v.rejection_reasons or [])

    costs = q8(sum((e.slippage_cost + e.transaction_fee for e in executed), ZERO))
    cum_ret = (
        float(snap.cumulative_return) * 100.0
        if snap is not None
        else ((float(portfolio.total_value) / float(portfolio.initial_capital)) - 1.0) * 100.0
    )

    return ClientReportResponse(
        client_id=client.id,
        client_code=client.external_code,
        name=client.name,
        risk_tolerance=profile.risk_tolerance,
        objective_code=obj.code if obj else "BALANCED",
        initial_capital=q2(portfolio.initial_capital),
        final_value=q2(portfolio.total_value),
        cumulative_return_pct=round(cum_ret, 2),
        volatility_annualized=round(float(snap.volatility_annualized) * 100.0, 2)
        if snap and snap.volatility_annualized is not None
        else None,
        sharpe_ratio=round(float(snap.sharpe_ratio), 3)
        if snap and snap.sharpe_ratio is not None
        else None,
        max_drawdown=round(float(snap.max_drawdown) * 100.0, 2) if snap else 0.0,
        proposed_orders_count=len(proposed),
        approved_orders_count=approved_cnt,
        rejected_orders_count=rejected_cnt,
        executed_orders_count=len(executed),
        compliance_breaches=0,
        total_fees_and_slippage=q2(costs),
        target_allocation={k: float(v) for k, v in (profile.target_allocation or {}).items()},
        current_allocation=dict(snap.allocation_json) if snap else {"CASH": 1.0},
        top_rejection_reasons=reasons[:5],
    )
