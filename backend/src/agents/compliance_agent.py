"""Agent 5: Compliance & Suitability Agent (delegates final authority to ComplianceEngine)."""

from decimal import Decimal
from typing import Any
from uuid import UUID

from langchain_core.runnables import RunnableConfig
from sqlalchemy import select
from sqlalchemy.orm import Session

from agents.base import execute_agent_step
from compliance.engine import ComplianceEngine
from models.order import ProposedOrder
from models.portfolio import Portfolio, PortfolioHolding
from orchestration.state import APMSState
from portfolio.analytics import compute_transaction_costs
from schemas.domain import ComplianceResultDTO
from utils.decimal_math import ZERO, q8


def _run_compliance_agent(
    state: APMSState, db: Session, ctx: dict[str, Any]
) -> dict[str, Any]:
    orders = state.get("proposed_orders", [])
    intel = state.get("market_intel")
    risk = state.get("risk_assessment")
    if not orders or risk is None or not risk.approved:
        return {"compliance_results": [], "_log_summary": {"skipped": True}}

    engine: ComplianceEngine = ctx.get("compliance_engine") or ComplianceEngine()
    portfolio = db.get(Portfolio, state["portfolio_id"])
    holdings_rows = db.scalars(
        select(PortfolioHolding).where(PortfolioHolding.portfolio_id == state["portfolio_id"])
    ).all()

    sim_cash = q8(portfolio.cash_balance) if portfolio else ZERO
    sim_holdings: dict[UUID, Decimal] = {h.asset_id: q8(h.quantity) for h in holdings_rows}
    slip_bps = state.get("slippage_bps", 5.0)
    comm_bps = state.get("commission_bps", 5.0)

    order_ids = [o.proposed_order_id for o in orders]
    db_orders = {
        o.id: o
        for o in db.scalars(select(ProposedOrder).where(ProposedOrder.id.in_(order_ids))).all()
    }

    results: list[ComplianceResultDTO] = []
    approved_count = 0
    rejected_count = 0

    for draft in orders:
        db_order = db_orders.get(draft.proposed_order_id)
        if db_order is None:
            continue
        res = engine.validate_and_authorize(
            db,
            proposed_order=db_order,
            market_intel=intel,
            projected_volatility=risk.projected_volatility,
            slippage_bps=slip_bps,
            commission_bps=comm_bps,
            simulated_cash_override=sim_cash,
            simulated_holdings_override=sim_holdings,
        )
        results.append(res)

        if res.decision == "APPROVED":
            approved_count += 1
            # Advance simulated cash & holdings so subsequent orders in same batch cannot overspend
            metric = intel.asset_metrics.get(str(db_order.asset_id)) if intel else None
            px = metric.close_price if metric else db_order.reference_price
            notional = q8(db_order.quantity * px)
            slip, fee = compute_transaction_costs(notional, slip_bps, comm_bps)
            if db_order.side == "BUY":
                sim_cash = q8(sim_cash - notional - slip - fee)
                sim_holdings[db_order.asset_id] = q8(
                    sim_holdings.get(db_order.asset_id, ZERO) + db_order.quantity
                )
            else:
                sim_cash = q8(sim_cash + notional - slip - fee)
                sim_holdings[db_order.asset_id] = q8(
                    sim_holdings.get(db_order.asset_id, ZERO) - db_order.quantity
                )
        else:
            rejected_count += 1

    return {
        "compliance_results": results,
        "_log_summary": {"approved": approved_count, "rejected": rejected_count},
    }


def compliance_validation_node(state: APMSState, config: RunnableConfig) -> dict[str, Any]:
    return execute_agent_step(state, config, "ComplianceSuitabilityAgent", _run_compliance_agent)
