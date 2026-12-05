"""Unit tests for financial formulas, market simulator, and risk metrics."""

from datetime import date
from decimal import Decimal
from uuid import uuid4

from market.simulator import MarketSimulator
from portfolio.analytics import (
    HoldingPosition,
    compute_portfolio_valuation,
    compute_realized_metrics,
    compute_transaction_costs,
)
from risk.metrics import evaluate_portfolio_risk
from schemas.domain import AssetMarketMetricDTO, ClientConstraintsDTO, ProposedOrderDraftDTO


def test_portfolio_valuation_and_drift():
    a1, a2 = uuid4(), uuid4()
    positions = [
        HoldingPosition(a1, "ETF_SP500", "ETF", Decimal("100"), Decimal("400"), True, "MEDIUM", "T0"),
        HoldingPosition(a2, "GB_SHORT", "GOV_BOND", Decimal("500"), Decimal("100"), True, "LOW", "T0"),
    ]
    val = compute_portfolio_valuation(
        cash_balance=Decimal("10000"),
        positions=positions,
        target_allocation={"ETF": 0.40, "GOV_BOND": 0.50, "CASH": 0.10},
    )
    assert val.invested_value == Decimal("90000.00000000")
    assert val.total_value == Decimal("100000.00000000")
    assert abs(val.category_allocation["ETF"] - 0.40) < 1e-6
    assert abs(val.category_allocation["GOV_BOND"] - 0.50) < 1e-6
    assert abs(val.cash_weight - 0.10) < 1e-6
    assert val.max_drift < 1e-6


def test_realized_metrics_edge_cases():
    # Insufficient history (<20)
    vol, sharpe, mdd = compute_realized_metrics([100.0, 95.0, 98.0], [-0.05, 0.03157])
    assert vol is None
    assert sharpe is None
    assert abs(mdd - (-0.05)) < 1e-6

    # Zero volatility
    flat_nav = [100.0] * 30
    flat_rets = [0.0] * 29
    vol0, sharpe0, mdd0 = compute_realized_metrics(flat_nav, flat_rets)
    assert vol0 == 0.0
    assert sharpe0 is None
    assert mdd0 == 0.0


def test_transaction_costs():
    slip, fee = compute_transaction_costs(Decimal("10000"), slippage_bps=5.0, commission_bps=5.0)
    assert slip == Decimal("5.00000000")
    assert fee == Decimal("5.00000000")

    slip_small, fee_small = compute_transaction_costs(
        Decimal("500"), slippage_bps=5.0, commission_bps=5.0, min_commission=Decimal("1.00")
    )
    assert slip_small == Decimal("0.25000000")
    assert fee_small == Decimal("1.00000000")


def test_market_simulator_reproducibility():
    sim1 = MarketSimulator(seed=12345).generate_series(date(2024, 1, 2), 60)
    sim2 = MarketSimulator(seed=12345).generate_series(date(2024, 1, 2), 60)
    sim3 = MarketSimulator(seed=99999).generate_series(date(2024, 1, 2), 60)

    assert len(sim1) == 60
    for d in range(60):
        for b1, b2 in zip(sim1[d], sim2[d]):
            assert b1.close_price == b2.close_price
            assert b1.regime == b2.regime
    assert sim1[-1][0].close_price != sim3[-1][0].close_price


def test_risk_engine_rejects_excessive_volatility():
    cid, pid, aid = uuid4(), uuid4(), uuid4()
    client = ClientConstraintsDTO(
        client_id=cid,
        portfolio_id=pid,
        external_code="CL-TEST",
        client_status="ACTIVE",
        profile_valid=True,
        risk_tolerance="CONSERVATIVE",
        objective_code="INCOME",
        horizon_years=5,
        liquidity_need="HIGH",
        target_allocation={"EQUITY": 0.90, "CASH": 0.10},
        max_asset_concentration=Decimal("0.95"),
        max_portfolio_volatility=Decimal("0.08"),
        min_cash_reserve_pct=Decimal("0.05"),
        restricted_asset_symbols=[],
        permitted_categories=["EQUITY"],
    )
    metric = AssetMarketMetricDTO(
        asset_id=aid,
        symbol="EQ_TECH",
        name="Tech",
        category="EQUITY",
        risk_class="HIGH",
        liquidity_tier="T1",
        allow_fractional=True,
        is_active=True,
        trade_date=date(2024, 1, 2),
        close_price=Decimal("100"),
        daily_return=Decimal("0.01"),
        rolling_return_20d=0.01,
        rolling_vol_annualized=0.25,
        expected_annual_return=0.11,
        annual_volatility=0.25,
    )
    draft = ProposedOrderDraftDTO(
        proposed_order_id=uuid4(),
        client_id=cid,
        portfolio_id=pid,
        asset_id=aid,
        symbol="EQ_TECH",
        trade_date=date(2024, 1, 2),
        side="BUY",
        quantity=Decimal("800"),
        reference_price=Decimal("100"),
        estimated_notional=Decimal("80000"),
        rationale="test",
        idempotency_key="k1",
    )
    res = evaluate_portfolio_risk(
        client=client,
        cash_balance=Decimal("100000"),
        positions={},
        proposed_orders=[draft],
        market_assets={str(aid): metric},
        return_history={},
        current_drawdown=0.0,
    )
    assert res.approved is False
    assert res.projected_volatility > 0.08
    assert any("volatility" in r.lower() for r in res.rejection_reasons)
