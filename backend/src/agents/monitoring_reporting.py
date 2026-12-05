"""Agent 7: Portfolio Monitoring & Reporting Agent."""

from decimal import Decimal
from typing import Any
from langchain_core.runnables import RunnableConfig
from sqlalchemy.orm import Session

from agents.base import execute_agent_step
from agents.portfolio_strategy import _load_positions
from models.portfolio import PortfolioSnapshot
from orchestration.state import APMSState
from portfolio.analytics import compute_portfolio_valuation, compute_realized_metrics
from utils.decimal_math import ZERO, q8


def _run_monitoring_reporting(
    state: APMSState, db: Session, ctx: dict[str, Any]
) -> dict[str, Any]:
    intel = state.get("market_intel")
    client = state.get("client_constraints")
    if intel is None or not intel.asset_metrics:
        return {
            "monitoring_alerts": ["Market intel unavailable for mark-to-market snapshot"],
            "_log_summary": {"snapshot_created": False},
        }

    portfolio, pos_map = _load_positions(db, state["portfolio_id"], intel)
    target_alloc = client.target_allocation if client else {}
    valuation = compute_portfolio_valuation(
        cash_balance=portfolio.cash_balance,
        positions=list(pos_map.values()),
        target_allocation=target_alloc,
    )

    portfolio.total_value = valuation.total_value

    # Track NAV and return history in simulation context (or fallback to initial capital)
    nav_histories: dict = ctx.setdefault("client_nav_history", {})
    ret_histories: dict = ctx.setdefault("client_return_history", {})
    drawdowns_map: dict = ctx.setdefault("client_drawdowns", {})

    c_navs: list[float] = nav_histories.setdefault(state["client_id"], [])
    c_rets: list[float] = ret_histories.setdefault(state["client_id"], [])

    prev_nav = c_navs[-1] if c_navs else float(portfolio.initial_capital)
    cur_nav_f = float(valuation.total_value)
    daily_ret = ((cur_nav_f - prev_nav) / prev_nav) if prev_nav > 0 else 0.0
    cum_ret = (
        (cur_nav_f / float(portfolio.initial_capital)) - 1.0
        if portfolio.initial_capital > ZERO
        else 0.0
    )

    c_navs.append(cur_nav_f)
    if state.get("day_index", 0) > 0:
        c_rets.append(daily_ret)

    ann_vol, sharpe, mdd = compute_realized_metrics(
        c_navs, c_rets, risk_free_rate=intel.risk_free_rate
    )
    drawdowns_map[state["client_id"]] = mdd

    alerts: list[str] = []
    if valuation.max_drift >= state.get("drift_threshold", 0.05):
        alerts.append(f"Drift {valuation.max_drift:.2%} >= threshold")
    if mdd <= -0.15:
        alerts.append(f"Drawdown alert: {mdd:.2%}")
    if state.get("halt_reason"):
        alerts.append(f"Cycle halted: {state['halt_reason']}")

    snapshot = PortfolioSnapshot(
        simulation_run_id=state["simulation_run_id"],
        portfolio_id=portfolio.id,
        snapshot_date=state["sim_date"],
        day_index=state.get("day_index", 0),
        cash_balance=valuation.cash_balance,
        invested_value=valuation.invested_value,
        total_value=valuation.total_value,
        daily_return=q8(Decimal(str(round(daily_ret, 8)))),
        cumulative_return=q8(Decimal(str(round(cum_ret, 8)))),
        volatility_annualized=q8(Decimal(str(round(ann_vol, 6)))) if ann_vol is not None else None,
        sharpe_ratio=q8(Decimal(str(round(sharpe, 6)))) if sharpe is not None else None,
        max_drawdown=q8(Decimal(str(round(mdd, 6)))),
        max_drift=q8(Decimal(str(round(valuation.max_drift, 6)))),
        allocation_json={k: round(v, 6) for k, v in valuation.category_allocation.items()},
    )
    db.add(snapshot)

    return {
        "monitoring_alerts": alerts,
        "snapshot_summary": {
            "total_value": str(valuation.total_value),
            "daily_return": round(daily_ret, 6),
            "cumulative_return": round(cum_ret, 6),
            "max_drift": round(valuation.max_drift, 6),
            "max_drawdown": round(mdd, 6),
        },
        "_log_summary": {
            "nav": str(valuation.total_value),
            "alerts": len(alerts),
        },
    }


def monitoring_reporting_node(state: APMSState, config: RunnableConfig) -> dict[str, Any]:
    return execute_agent_step(
        state, config, "PortfolioMonitoringReportingAgent", _run_monitoring_reporting
    )
