"""Agent 3: Portfolio Strategy Agent."""

from typing import Any
from langchain_core.runnables import RunnableConfig
from sqlalchemy import select
from sqlalchemy.orm import Session

from agents.base import execute_agent_step
from compliance.engine import ComplianceEngine
from models.order import ProposedOrder
from models.portfolio import Portfolio, PortfolioHolding
from orchestration.state import APMSState
from portfolio.analytics import HoldingPosition, compute_portfolio_valuation
from portfolio.rebalancer import generate_rebalance_orders
from utils.decimal_math import ZERO, q8
from utils.hashing import compute_order_payload_hash


def _load_positions(
    db: Session, portfolio_id, market_intel
) -> tuple[Portfolio, dict[str, HoldingPosition]]:
    portfolio = db.get(Portfolio, portfolio_id)
    holdings = db.scalars(
        select(PortfolioHolding).where(PortfolioHolding.portfolio_id == portfolio_id)
    ).all()
    pos_map: dict[str, HoldingPosition] = {}
    for h in holdings:
        if h.quantity <= ZERO:
            continue
        metric = market_intel.asset_metrics.get(str(h.asset_id))
        if metric is None:
            continue
        pos_map[str(h.asset_id)] = HoldingPosition(
            asset_id=h.asset_id,
            symbol=metric.symbol,
            category=metric.category,
            quantity=q8(h.quantity),
            price=metric.close_price,
            allow_fractional=metric.allow_fractional,
            risk_class=metric.risk_class,
            liquidity_tier=metric.liquidity_tier,
        )
    return portfolio, pos_map


def _run_portfolio_strategy(
    state: APMSState, db: Session, ctx: dict[str, Any]
) -> dict[str, Any]:
    client = state["client_constraints"]
    intel = state["market_intel"]
    if client is None or intel is None or not client.profile_valid or intel.data_quality != "OK":
        return {"proposed_orders": [], "_log_summary": {"skipped": True}}

    portfolio, pos_map = _load_positions(db, state["portfolio_id"], intel)
    valuation = compute_portfolio_valuation(
        cash_balance=portfolio.cash_balance,
        positions=list(pos_map.values()),
        target_allocation=client.target_allocation,
    )

    if not state.get("is_rebalance_check_day", True):
        return {
            "proposed_orders": [],
            "_log_summary": {"rebalance_triggered": False, "max_drift": round(valuation.max_drift, 4)},
        }

    triggered, drafts = generate_rebalance_orders(
        client=client,
        valuation=valuation,
        positions_by_asset=pos_map,
        market_assets=intel.asset_metrics,
        trade_date=state["sim_date"],
        drift_threshold=state.get("drift_threshold", 0.05),
        slippage_bps=state.get("slippage_bps", 5.0),
        commission_bps=state.get("commission_bps", 5.0),
    )

    if drafts:
        active_policy = ComplianceEngine().get_active_policy(db)
        for d in drafts:
            p_hash = compute_order_payload_hash(
                proposed_order_id=d.proposed_order_id,
                client_id=d.client_id,
                portfolio_id=d.portfolio_id,
                asset_id=d.asset_id,
                side=d.side,
                quantity=d.quantity,
                reference_price=d.reference_price,
                policy_version=active_policy.version,
            )
            db.add(
                ProposedOrder(
                    id=d.proposed_order_id,
                    simulation_run_id=state["simulation_run_id"],
                    client_id=d.client_id,
                    portfolio_id=d.portfolio_id,
                    asset_id=d.asset_id,
                    trade_date=d.trade_date,
                    side=d.side,
                    quantity=d.quantity,
                    reference_price=d.reference_price,
                    rationale=d.rationale,
                    payload_hash=p_hash,
                    status="PENDING",
                    idempotency_key=d.idempotency_key,
                )
            )
        db.flush()

    return {
        "proposed_orders": drafts,
        "_log_summary": {
            "rebalance_triggered": triggered,
            "max_drift": round(valuation.max_drift, 4),
            "proposed_count": len(drafts),
        },
    }


def portfolio_strategy_node(state: APMSState, config: RunnableConfig) -> dict[str, Any]:
    return execute_agent_step(state, config, "PortfolioStrategyAgent", _run_portfolio_strategy)
