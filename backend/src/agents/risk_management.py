"""Agent 4: Risk Management Agent."""

from typing import Any
from langchain_core.runnables import RunnableConfig
from sqlalchemy import select
from sqlalchemy.orm import Session

from agents.base import execute_agent_step
from agents.portfolio_strategy import _load_positions
from models.order import ProposedOrder
from orchestration.state import APMSState
from risk.metrics import evaluate_portfolio_risk


def _run_risk_management(
    state: APMSState, db: Session, ctx: dict[str, Any]
) -> dict[str, Any]:
    client = state["client_constraints"]
    intel = state["market_intel"]
    orders = state.get("proposed_orders", [])
    if not orders or client is None or intel is None:
        return {"risk_assessment": None, "_log_summary": {"skipped": True}}

    portfolio, pos_map = _load_positions(db, state["portfolio_id"], intel)
    ret_hist = ctx.get("asset_return_history", {})
    cur_dd = ctx.get("client_drawdowns", {}).get(state["client_id"], 0.0)

    assessment = evaluate_portfolio_risk(
        client=client,
        cash_balance=portfolio.cash_balance,
        positions=pos_map,
        proposed_orders=orders,
        market_assets=intel.asset_metrics,
        return_history=ret_hist,
        current_drawdown=cur_dd,
    )

    if not assessment.approved:
        order_ids = [o.proposed_order_id for o in orders]
        rows = db.scalars(select(ProposedOrder).where(ProposedOrder.id.in_(order_ids))).all()
        for r in rows:
            r.status = "RISK_REJECTED"
        db.flush()

    return {
        "risk_assessment": assessment,
        "halt_reason": None if assessment.approved else "; ".join(assessment.rejection_reasons),
        "_log_summary": {
            "approved": assessment.approved,
            "projected_vol": round(assessment.projected_volatility, 4),
            "projected_hhi": round(assessment.projected_hhi, 4),
        },
    }


def risk_management_node(state: APMSState, config: RunnableConfig) -> dict[str, Any]:
    return execute_agent_step(state, config, "RiskManagementAgent", _run_risk_management)
