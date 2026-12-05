"""Deterministic portfolio rebalancing proposal generator."""

from datetime import date
from decimal import Decimal, ROUND_DOWN
from uuid import uuid4

from portfolio.analytics import (
    HoldingPosition,
    PortfolioValuation,
    compute_transaction_costs,
)
from schemas.domain import AssetMarketMetricDTO, ClientConstraintsDTO, ProposedOrderDraftDTO
from utils.decimal_math import ZERO, q8, to_decimal


RISK_COMPATIBILITY: dict[str, set[str]] = {
    "CONSERVATIVE": {"LOW", "MEDIUM"},
    "MODERATE": {"LOW", "MEDIUM", "HIGH"},
    "AGGRESSIVE": {"LOW", "MEDIUM", "HIGH"},
}

LIQUIDITY_COMPATIBILITY: dict[str, set[str]] = {
    "HIGH": {"T0", "T1"},
    "MEDIUM": {"T0", "T1", "T2"},
    "LOW": {"T0", "T1", "T2"},
}


def generate_rebalance_orders(
    *,
    client: ClientConstraintsDTO,
    valuation: PortfolioValuation,
    positions_by_asset: dict[str, HoldingPosition],
    market_assets: dict[str, AssetMarketMetricDTO],
    trade_date: date,
    drift_threshold: float = 0.05,
    min_trade_notional: Decimal = Decimal("250.00"),
    slippage_bps: float = 5.0,
    commission_bps: float = 5.0,
) -> tuple[bool, list[ProposedOrderDraftDTO]]:
    """Generate deterministic SELL-first then BUY rebalancing proposals."""
    total_nav = valuation.total_value
    if total_nav <= ZERO or not client.profile_valid:
        return False, []

    needs_initial_invest = valuation.invested_value == ZERO and valuation.cash_balance > ZERO
    cash_below_reserve = valuation.cash_weight < float(client.min_cash_reserve_pct) - 1e-4
    drift_exceeded = valuation.max_drift >= drift_threshold

    if not (needs_initial_invest or cash_below_reserve or drift_exceeded):
        return False, []

    allowed_risks = RISK_COMPATIBILITY.get(client.risk_tolerance, {"LOW"})
    allowed_liq = LIQUIDITY_COMPATIBILITY.get(client.liquidity_need, {"T0", "T1"})
    restricted = set(client.restricted_asset_symbols)
    permitted_cats = set(client.permitted_categories)

    # Filter eligible assets grouped by category
    eligible_by_cat: dict[str, list[AssetMarketMetricDTO]] = {}
    for asset in market_assets.values():
        if not asset.is_active or asset.close_price <= ZERO:
            continue
        if asset.symbol in restricted:
            continue
        if permitted_cats and asset.category not in permitted_cats:
            continue
        if asset.risk_class not in allowed_risks:
            continue
        if asset.liquidity_tier not in allowed_liq:
            continue
        # Conservative accounts should avoid HIGH risk individual equities/HY bonds
        if client.risk_tolerance == "CONSERVATIVE" and asset.risk_class == "HIGH":
            continue
        eligible_by_cat.setdefault(asset.category, []).append(asset)

    for cat in eligible_by_cat:
        eligible_by_cat[cat].sort(key=lambda a: a.symbol)

    drafts: list[ProposedOrderDraftDTO] = []
    projected_cash = valuation.cash_balance
    max_single_value = q8(total_nav * client.max_asset_concentration)
    min_cash_floor = q8(total_nav * client.min_cash_reserve_pct)

    # Step 1: SELL overweight categories (or raise cash if below reserve)
    for cat, target_w in sorted(client.target_allocation.items()):
        if cat == "CASH":
            continue
        cur_w = Decimal(str(valuation.category_allocation.get(cat, 0.0)))
        diff_w = cur_w - to_decimal(target_w)
        if diff_w <= Decimal("0.005"):
            continue

        sell_budget = q8(total_nav * diff_w)
        if sell_budget < min_trade_notional:
            continue

        # Sort held assets in this category by symbol for determinism
        cat_positions = sorted(
            [p for p in positions_by_asset.values() if p.category == cat and p.quantity > ZERO],
            key=lambda p: p.symbol,
        )
        for pos in cat_positions:
            if sell_budget < min_trade_notional:
                break
            metric = market_assets.get(str(pos.asset_id))
            if metric is None or metric.close_price <= ZERO:
                continue
            pos_val = q8(pos.quantity * metric.close_price)
            sell_val = min(sell_budget, pos_val)
            if sell_val < min_trade_notional:
                continue

            raw_qty = sell_val / metric.close_price
            qty = (
                raw_qty.quantize(Decimal("0.000001"), rounding=ROUND_DOWN)
                if metric.allow_fractional
                else raw_qty.quantize(Decimal("1"), rounding=ROUND_DOWN)
            )
            qty = min(qty, pos.quantity)
            if qty <= ZERO:
                continue

            notional = q8(qty * metric.close_price)
            if notional < min_trade_notional:
                continue

            slip, fee = compute_transaction_costs(notional, slippage_bps, commission_bps)
            projected_cash = q8(projected_cash + notional - slip - fee)
            sell_budget = q8(sell_budget - notional)

            oid = uuid4()
            drafts.append(
                ProposedOrderDraftDTO(
                    proposed_order_id=oid,
                    client_id=client.client_id,
                    portfolio_id=client.portfolio_id,
                    asset_id=pos.asset_id,
                    symbol=pos.symbol,
                    trade_date=trade_date,
                    side="SELL",
                    quantity=qty,
                    reference_price=metric.close_price,
                    estimated_notional=notional,
                    rationale=f"Trim overweight {cat} ({float(cur_w):.1%} vs target {float(target_w):.1%})",
                    idempotency_key=f"{client.client_id}:{trade_date.isoformat()}:{pos.symbol}:SELL:{oid}",
                )
            )

    # Step 2: BUY underweight categories respecting cash floor & concentration limits
    available_cash_to_spend = q8(max(ZERO, projected_cash - min_cash_floor))
    if available_cash_to_spend < min_trade_notional:
        return len(drafts) > 0, drafts

    underweight_cats: list[tuple[str, Decimal]] = []
    for cat, target_w in sorted(client.target_allocation.items()):
        if cat == "CASH":
            continue
        cur_w = Decimal(str(valuation.category_allocation.get(cat, 0.0)))
        gap_w = to_decimal(target_w) - cur_w
        if gap_w > Decimal("0.005") and cat in eligible_by_cat:
            underweight_cats.append((cat, gap_w))

    for cat, gap_w in underweight_cats:
        if available_cash_to_spend < min_trade_notional:
            break
        candidates = eligible_by_cat[cat]
        desired_cat_spend = min(q8(total_nav * gap_w), available_cash_to_spend)
        if desired_cat_spend < min_trade_notional:
            continue

        # Distribute evenly across up to 2 eligible assets in the category to reduce concentration
        selected = candidates[:2]
        per_asset_budget = q8(desired_cat_spend / Decimal(len(selected)))

        for asset in selected:
            if available_cash_to_spend < min_trade_notional:
                break
            cur_pos = positions_by_asset.get(str(asset.asset_id))
            cur_val = q8(cur_pos.quantity * asset.close_price) if cur_pos else ZERO
            headroom = q8(max(ZERO, max_single_value - cur_val))
            # Leave 0.25% buffer for slippage+fees so cash reserve is strictly preserved
            cost_buffer = Decimal("1.0025")
            max_affordable = q8(available_cash_to_spend / cost_buffer)
            buy_notional = min(per_asset_budget, headroom, max_affordable)

            if buy_notional < min_trade_notional:
                continue

            raw_qty = buy_notional / asset.close_price
            qty = (
                raw_qty.quantize(Decimal("0.000001"), rounding=ROUND_DOWN)
                if asset.allow_fractional
                else raw_qty.quantize(Decimal("1"), rounding=ROUND_DOWN)
            )
            if qty <= ZERO:
                continue

            notional = q8(qty * asset.close_price)
            if notional < min_trade_notional:
                continue

            slip, fee = compute_transaction_costs(notional, slippage_bps, commission_bps)
            total_cash_out = q8(notional + slip + fee)
            if total_cash_out > available_cash_to_spend:
                continue

            available_cash_to_spend = q8(available_cash_to_spend - total_cash_out)
            oid = uuid4()
            drafts.append(
                ProposedOrderDraftDTO(
                    proposed_order_id=oid,
                    client_id=client.client_id,
                    portfolio_id=client.portfolio_id,
                    asset_id=asset.asset_id,
                    symbol=asset.symbol,
                    trade_date=trade_date,
                    side="BUY",
                    quantity=qty,
                    reference_price=asset.close_price,
                    estimated_notional=notional,
                    rationale=f"Allocate underweight {cat} (gap {float(gap_w):.1%})",
                    idempotency_key=f"{client.client_id}:{trade_date.isoformat()}:{asset.symbol}:BUY:{oid}",
                )
            )

    return len(drafts) > 0, drafts
