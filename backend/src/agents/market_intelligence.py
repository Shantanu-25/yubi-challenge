"""Agent 2: Market Intelligence Agent."""

from decimal import Decimal
import math
from typing import Any
from langchain_core.runnables import RunnableConfig
from sqlalchemy import select
from sqlalchemy.orm import Session

from agents.base import execute_agent_step
from models.asset import Asset, MarketPrice
from orchestration.state import APMSState
from schemas.domain import AssetMarketMetricDTO, MarketIntelDTO
from utils.decimal_math import ZERO


def build_market_intel_from_db(
    db: Session,
    *,
    simulation_run_id,
    trade_date,
    day_index: int,
    asset_return_history: dict | None = None,
) -> MarketIntelDTO:
    """Construct validated MarketIntelDTO from DB prices for `trade_date`."""
    assets = db.scalars(select(Asset).where(Asset.is_active.is_(True))).all()
    prices = db.scalars(
        select(MarketPrice).where(
            MarketPrice.simulation_run_id == simulation_run_id,
            MarketPrice.trade_date == trade_date,
        )
    ).all()
    price_by_asset = {p.asset_id: p for p in prices}

    issues: list[str] = []
    abnormal: list[str] = []
    metrics: dict[str, AssetMarketMetricDTO] = {}
    regime = "SIDEWAYS"
    rf = 0.04

    if not assets:
        issues.append("No active assets configured")

    for asset in assets:
        bar = price_by_asset.get(asset.id)
        if bar is None:
            issues.append(f"Missing price for {asset.symbol} on {trade_date}")
            continue
        if bar.close_price <= ZERO or not math.isfinite(float(bar.close_price)):
            issues.append(f"Invalid price for {asset.symbol}: {bar.close_price}")
            continue

        regime = bar.regime
        rf = float(bar.risk_free_rate)
        hist = (asset_return_history or {}).get(asset.id, [])
        if len(hist) >= 20:
            recent = hist[-20:]
            rolling_ret_20d = float(sum(recent))
            mean_r = rolling_ret_20d / len(recent)
            var = sum((r - mean_r) ** 2 for r in recent) / max(1, len(recent) - 1)
            rolling_vol = math.sqrt(max(0.0, var) * 252.0)
        else:
            rolling_ret_20d = float(bar.daily_return)
            rolling_vol = float(asset.annual_volatility)

        if abs(float(bar.daily_return)) >= 0.035:
            abnormal.append(f"{asset.symbol} moved {float(bar.daily_return):.2%}")

        metrics[str(asset.id)] = AssetMarketMetricDTO(
            asset_id=asset.id,
            symbol=asset.symbol,
            name=asset.name,
            category=asset.category,
            risk_class=asset.risk_class,
            liquidity_tier=asset.liquidity_tier,
            allow_fractional=asset.allow_fractional,
            is_active=asset.is_active,
            trade_date=bar.trade_date,
            close_price=Decimal(bar.close_price),
            daily_return=Decimal(bar.daily_return),
            rolling_return_20d=rolling_ret_20d,
            rolling_vol_annualized=rolling_vol,
            expected_annual_return=float(asset.expected_annual_return),
            annual_volatility=float(asset.annual_volatility),
        )

    if regime in ("BEAR", "VOLATILITY_SHOCK"):
        abnormal.append(f"Regime={regime}")

    data_quality = "OK" if not issues and len(metrics) > 0 else ("MISSING" if not prices else "INVALID")
    return MarketIntelDTO(
        simulation_run_id=simulation_run_id,
        trade_date=trade_date,
        day_index=day_index,
        data_quality=data_quality,
        regime=regime,
        risk_free_rate=rf,
        asset_metrics=metrics,
        abnormal_conditions=abnormal,
        quality_issues=issues,
    )


def _run_market_intelligence(
    state: APMSState, db: Session, ctx: dict[str, Any]
) -> dict[str, Any]:
    intel: MarketIntelDTO | None = state.get("market_intel") or ctx.get("market_intel")
    if intel is None:
        intel = build_market_intel_from_db(
            db,
            simulation_run_id=state["simulation_run_id"],
            trade_date=state["sim_date"],
            day_index=state.get("day_index", 0),
            asset_return_history=ctx.get("asset_return_history"),
        )

    # Validate freshness against state["sim_date"]
    if intel.trade_date != state["sim_date"]:
        intel = intel.model_copy(
            update={
                "data_quality": "STALE",
                "quality_issues": intel.quality_issues + [f"Stale date {intel.trade_date} != {state['sim_date']}"],
            }
        )

    halt = None if intel.data_quality == "OK" else "; ".join(intel.quality_issues or [intel.data_quality])
    return {
        "market_intel": intel,
        "halt_reason": halt,
        "_log_summary": {
            "data_quality": intel.data_quality,
            "regime": intel.regime,
            "assets_priced": len(intel.asset_metrics),
        },
    }


def market_intelligence_node(state: APMSState, config: RunnableConfig) -> dict[str, Any]:
    return execute_agent_step(state, config, "MarketIntelligenceAgent", _run_market_intelligence)
