"""Deterministic portfolio valuation and performance analytics."""

from dataclasses import dataclass
from decimal import Decimal
import math
from typing import Optional
from uuid import UUID

import numpy as np

from utils.decimal_math import ZERO, q8, to_decimal


@dataclass(frozen=True)
class HoldingPosition:
    asset_id: UUID
    symbol: str
    category: str
    quantity: Decimal
    price: Decimal
    allow_fractional: bool
    risk_class: str
    liquidity_tier: str


@dataclass(frozen=True)
class PortfolioValuation:
    cash_balance: Decimal
    invested_value: Decimal
    total_value: Decimal
    asset_values: dict[UUID, Decimal]
    asset_weights: dict[UUID, float]
    category_allocation: dict[str, float]
    cash_weight: float
    max_drift: float


def compute_portfolio_valuation(
    *,
    cash_balance: Decimal,
    positions: list[HoldingPosition],
    target_allocation: dict[str, Decimal | float],
) -> PortfolioValuation:
    """Calculate exact NAV, weights, category allocation, and max drift."""
    cash = q8(cash_balance)
    asset_values: dict[UUID, Decimal] = {}
    category_totals: dict[str, Decimal] = {}
    invested = ZERO

    for pos in positions:
        if pos.quantity <= ZERO:
            continue
        val = q8(pos.quantity * pos.price)
        asset_values[pos.asset_id] = val
        invested = q8(invested + val)
        category_totals[pos.category] = q8(category_totals.get(pos.category, ZERO) + val)

    total = q8(cash + invested)
    if total <= ZERO:
        return PortfolioValuation(
            cash_balance=cash,
            invested_value=invested,
            total_value=ZERO,
            asset_values=asset_values,
            asset_weights={},
            category_allocation={"CASH": 0.0},
            cash_weight=0.0,
            max_drift=0.0,
        )

    total_f = float(total)
    asset_weights = {aid: float(val) / total_f for aid, val in asset_values.items()}
    category_alloc: dict[str, float] = {
        cat: float(val) / total_f for cat, val in category_totals.items()
    }
    cash_weight = float(cash) / total_f
    category_alloc["CASH"] = cash_weight

    all_cats = set(category_alloc.keys()) | set(target_allocation.keys())
    max_drift = 0.0
    for cat in all_cats:
        cur_w = category_alloc.get(cat, 0.0)
        tgt_w = float(target_allocation.get(cat, 0.0))
        drift = abs(cur_w - tgt_w)
        if drift > max_drift:
            max_drift = drift

    return PortfolioValuation(
        cash_balance=cash,
        invested_value=invested,
        total_value=total,
        asset_values=asset_values,
        asset_weights=asset_weights,
        category_allocation=category_alloc,
        cash_weight=cash_weight,
        max_drift=max_drift,
    )


def compute_realized_metrics(
    nav_history: list[float],
    daily_returns: list[float],
    risk_free_rate: float = 0.04,
    rolling_window: int = 60,
    min_history: int = 20,
) -> tuple[Optional[float], Optional[float], float]:
    """Return (annualized_volatility, sharpe_ratio, max_drawdown)."""
    if not nav_history:
        return None, None, 0.0

    arr_nav = np.asarray(nav_history, dtype=np.float64)
    peaks = np.maximum.accumulate(arr_nav)
    drawdowns = np.where(peaks > 0.0, (arr_nav - peaks) / peaks, 0.0)
    max_drawdown = float(np.min(drawdowns))

    if len(daily_returns) < min_history:
        return None, None, max_drawdown

    window_rets = np.asarray(daily_returns[-rolling_window:], dtype=np.float64)
    if np.any(~np.isfinite(window_rets)):
        return None, None, max_drawdown

    std_daily = float(np.std(window_rets, ddof=1))
    ann_vol = std_daily * math.sqrt(252.0)
    if ann_vol <= 1e-9:
        return 0.0, None, max_drawdown

    mean_daily = float(np.mean(window_rets))
    ann_return = (1.0 + mean_daily) ** 252.0 - 1.0
    sharpe = (ann_return - risk_free_rate) / ann_vol
    return ann_vol, sharpe, max_drawdown


def compute_transaction_costs(
    notional: Decimal,
    slippage_bps: Decimal | float = Decimal("5.0"),
    commission_bps: Decimal | float = Decimal("5.0"),
    min_commission: Decimal = Decimal("1.00"),
) -> tuple[Decimal, Decimal]:
    """Return (slippage_cost, transaction_fee) in Decimal."""
    notional_d = q8(notional)
    slip_rate = to_decimal(slippage_bps) / Decimal("10000")
    comm_rate = to_decimal(commission_bps) / Decimal("10000")
    slippage = q8(notional_d * slip_rate)
    fee = q8(max(min_commission, notional_d * comm_rate)) if notional_d > ZERO else ZERO
    return slippage, fee
