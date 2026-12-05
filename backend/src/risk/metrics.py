"""Quantitative risk assessment engine (Markowitz covariance, HHI, drawdown)."""

import math
from decimal import Decimal
from uuid import UUID

import numpy as np

from portfolio.analytics import HoldingPosition
from schemas.domain import AssetMarketMetricDTO, ClientConstraintsDTO, ProposedOrderDraftDTO, RiskAssessmentDTO
from utils.decimal_math import ZERO, q8


def compute_covariance_matrix(
    asset_ids: list[UUID],
    return_history: dict[UUID, list[float]],
    market_assets: dict[str, AssetMarketMetricDTO],
    min_history: int = 20,
    rolling_window: int = 60,
) -> np.ndarray:
    """Compute annualized covariance matrix Sigma = Cov(R) * 252 with diagonal fallback."""
    n = len(asset_ids)
    if n == 0:
        return np.zeros((0, 0), dtype=np.float64)

    # Check if all assets have sufficient aligned return history
    min_len = min((len(return_history.get(aid, [])) for aid in asset_ids), default=0)
    if min_len >= min_history:
        window = min(rolling_window, min_len)
        mat = np.array(
            [return_history[aid][-window:] for aid in asset_ids],
            dtype=np.float64,
        )
        if np.all(np.isfinite(mat)):
            cov = np.cov(mat, ddof=1) * 252.0
            if cov.ndim == 0:
                cov = np.array([[float(cov)]], dtype=np.float64)
            return cov

    # Fallback: diagonal matrix from asset baseline annual volatilities
    diag_vars = []
    for aid in asset_ids:
        metric = market_assets.get(str(aid))
        vol = metric.annual_volatility if metric else 0.15
        diag_vars.append(vol ** 2)
    return np.diag(np.array(diag_vars, dtype=np.float64))


def evaluate_portfolio_risk(
    *,
    client: ClientConstraintsDTO,
    cash_balance: Decimal,
    positions: dict[str, HoldingPosition],
    proposed_orders: list[ProposedOrderDraftDTO],
    market_assets: dict[str, AssetMarketMetricDTO],
    return_history: dict[UUID, list[float]],
    current_drawdown: float,
    sharpe_ratio: float | None = None,
) -> RiskAssessmentDTO:
    """Evaluate current and post-trade portfolio volatility, HHI, and concentration."""
    # Collect universe of held + proposed assets
    asset_ids_set: set[UUID] = {pos.asset_id for pos in positions.values() if pos.quantity > ZERO}
    for order in proposed_orders:
        asset_ids_set.add(order.asset_id)
    asset_ids = sorted(asset_ids_set, key=str)

    # Current values
    cur_values: dict[UUID, Decimal] = {}
    for pos in positions.values():
        if pos.quantity > ZERO:
            cur_values[pos.asset_id] = q8(pos.quantity * pos.price)

    cur_nav = q8(cash_balance + sum(cur_values.values(), ZERO))
    if cur_nav <= ZERO:
        return RiskAssessmentDTO(
            approved=False,
            current_volatility=0.0,
            projected_volatility=0.0,
            current_hhi=0.0,
            projected_hhi=0.0,
            max_single_weight_projected=0.0,
            current_drawdown=current_drawdown,
            sharpe_ratio=sharpe_ratio,
            rejection_reasons=["Portfolio NAV is non-positive"],
        )

    # Simulate post-trade quantities and cash
    proj_qtys: dict[UUID, Decimal] = {
        pos.asset_id: pos.quantity for pos in positions.values() if pos.quantity > ZERO
    }
    proj_cash = cash_balance
    for order in proposed_orders:
        metric = market_assets.get(str(order.asset_id))
        if metric is None or metric.close_price <= ZERO:
            return RiskAssessmentDTO(
                approved=False,
                current_volatility=0.0,
                projected_volatility=0.0,
                current_hhi=0.0,
                projected_hhi=0.0,
                max_single_weight_projected=0.0,
                current_drawdown=current_drawdown,
                sharpe_ratio=sharpe_ratio,
                rejection_reasons=[f"Missing/invalid price for {order.symbol}"],
            )
        notional = q8(order.quantity * metric.close_price)
        if order.side == "BUY":
            proj_qtys[order.asset_id] = q8(proj_qtys.get(order.asset_id, ZERO) + order.quantity)
            proj_cash = q8(proj_cash - notional)
        else:
            proj_qtys[order.asset_id] = q8(proj_qtys.get(order.asset_id, ZERO) - order.quantity)
            proj_cash = q8(proj_cash + notional)

    proj_values: dict[UUID, Decimal] = {}
    for aid in asset_ids:
        qty = proj_qtys.get(aid, ZERO)
        if qty > ZERO:
            price = market_assets[str(aid)].close_price
            proj_values[aid] = q8(qty * price)

    proj_nav = q8(proj_cash + sum(proj_values.values(), ZERO))
    if proj_nav <= ZERO:
        return RiskAssessmentDTO(
            approved=False,
            current_volatility=0.0,
            projected_volatility=0.0,
            current_hhi=0.0,
            projected_hhi=0.0,
            max_single_weight_projected=0.0,
            current_drawdown=current_drawdown,
            sharpe_ratio=sharpe_ratio,
            rejection_reasons=["Projected NAV is non-positive"],
        )

    w_cur = np.array(
        [float(cur_values.get(aid, ZERO)) / float(cur_nav) for aid in asset_ids],
        dtype=np.float64,
    )
    w_proj = np.array(
        [float(proj_values.get(aid, ZERO)) / float(proj_nav) for aid in asset_ids],
        dtype=np.float64,
    )

    cov = compute_covariance_matrix(asset_ids, return_history, market_assets)
    if len(asset_ids) > 0:
        cur_var = max(0.0, float(w_cur.T @ cov @ w_cur))
        proj_var = max(0.0, float(w_proj.T @ cov @ w_proj))
        cur_vol = math.sqrt(cur_var)
        proj_vol = math.sqrt(proj_var)
        cur_hhi = float(np.sum(w_cur ** 2))
        proj_hhi = float(np.sum(w_proj ** 2))
        max_single_proj = float(np.max(w_proj)) if len(w_proj) > 0 else 0.0
    else:
        cur_vol = proj_vol = cur_hhi = proj_hhi = max_single_proj = 0.0

    reasons: list[str] = []
    if not (math.isfinite(proj_vol) and math.isfinite(proj_hhi)):
        reasons.append("Non-finite risk metric computed (fail-closed)")

    max_vol_limit = float(client.max_portfolio_volatility)
    if proj_vol > max_vol_limit + 1e-6:
        reasons.append(
            f"Projected volatility {proj_vol:.2%} exceeds client limit {max_vol_limit:.2%}"
        )

    max_conc_limit = float(client.max_asset_concentration)
    if max_single_proj > max_conc_limit + 1e-6:
        reasons.append(
            f"Projected single-asset weight {max_single_proj:.2%} exceeds limit {max_conc_limit:.2%}"
        )

    return RiskAssessmentDTO(
        approved=len(reasons) == 0,
        current_volatility=cur_vol,
        projected_volatility=proj_vol,
        current_hhi=cur_hhi,
        projected_hhi=proj_hhi,
        max_single_weight_projected=max_single_proj,
        current_drawdown=current_drawdown,
        sharpe_ratio=sharpe_ratio,
        rejection_reasons=reasons,
    )
