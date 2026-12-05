"""Edge-case tests for boundary conditions (zero values, thresholds, and history cutoffs)."""

from datetime import date
from decimal import Decimal
from uuid import uuid4

from compliance.engine import ComplianceEngine
from models.portfolio import PortfolioHolding
from portfolio.analytics import HoldingPosition, compute_portfolio_valuation, compute_realized_metrics
from portfolio.rebalancer import generate_rebalance_orders
from risk.metrics import compute_covariance_matrix
from schemas.api import SimCreateRequest
from schemas.domain import ClientConstraintsDTO
from simulation.runner import SimulationCoordinator


def test_zero_nav_portfolio_valuation_and_rebalance_boundary(sample_account_factory):
    _, client, _, portfolio, intel = sample_account_factory(initial_capital=Decimal("0"))
    val = compute_portfolio_valuation(
        cash_balance=Decimal("0"),
        positions=[],
        target_allocation={"CASH": 1.0},
    )
    assert val.total_value == Decimal("0")
    assert val.max_drift == 0.0

    constraints = ClientConstraintsDTO(
        client_id=client.id,
        portfolio_id=portfolio.id,
        external_code=client.external_code,
        client_status="ACTIVE",
        profile_valid=True,
        risk_tolerance="MODERATE",
        objective_code="BALANCED",
        horizon_years=5,
        liquidity_need="MEDIUM",
        target_allocation={"ETF": 0.90, "CASH": 0.10},
        max_asset_concentration=Decimal("0.50"),
        max_portfolio_volatility=Decimal("0.20"),
        min_cash_reserve_pct=Decimal("0.10"),
        permitted_categories=["ETF"],
    )
    triggered, drafts = generate_rebalance_orders(
        client=constraints,
        valuation=val,
        positions_by_asset={},
        market_assets=intel.asset_metrics,
        trade_date=date(2024, 1, 2),
    )
    assert triggered is False
    assert drafts == []


def test_20_day_history_boundary_for_metrics_and_covariance(sample_account_factory):
    _, _, _, _, intel = sample_account_factory()
    a1 = next(m.asset_id for m in intel.asset_metrics.values() if m.symbol == "ETF_SP500")

    # 19 days -> insufficient history fallback
    vol19, sharpe19, _ = compute_realized_metrics([100.0 + i for i in range(20)], [0.01] * 19, min_history=20)
    assert vol19 is None and sharpe19 is None

    cov19 = compute_covariance_matrix([a1], {a1: [0.01] * 19}, intel.asset_metrics, min_history=20)
    expected_diag = float(intel.asset_metrics[str(a1)].annual_volatility) ** 2
    assert abs(cov19[0, 0] - expected_diag) < 1e-6

    # 20 days -> computed realized volatility & Sharpe
    rets20 = [0.002 if i % 2 == 0 else -0.001 for i in range(20)]
    vol20, sharpe20, _ = compute_realized_metrics([100.0] * 21, rets20, min_history=20)
    assert vol20 is not None and vol20 > 0
    assert sharpe20 is not None


def test_cash_reserve_and_concentration_boundaries_in_compliance(db_session, sample_account_factory, order_factory):
    sim, client, _, portfolio, intel = sample_account_factory(
        initial_capital=Decimal("10000"),
        max_concentration=Decimal("0.30"),
        min_cash_reserve_pct=Decimal("0.10"),
    )
    # Buying 9500 leaves only ~500 (< 10% reserve = 1000) and exceeds 30% single-asset cap
    order = order_factory(
        sim_id=sim.id,
        client_id=client.id,
        portfolio_id=portfolio.id,
        symbol="GB_SHORT",
        side="BUY",
        quantity=Decimal("95"),
    )
    res = ComplianceEngine().validate_and_authorize(
        db_session, proposed_order=order, market_intel=intel, projected_volatility=0.05
    )
    assert res.decision == "REJECTED"
    codes = {r.split(":")[0] for r in res.rejection_reasons}
    assert "ASSET_CONCENTRATION" in codes
    assert "CASH_RESERVE" in codes


def test_simulation_partial_run_and_resume_boundary(db_session):
    coord = SimulationCoordinator()
    sim = coord.create_simulation(db_session, SimCreateRequest(seed=11, total_days=10, num_clients=5))
    sim = coord.run_simulation(db_session, sim.id, max_days_to_run=4)
    assert sim.current_day_index == 4
    assert sim.status == "RUNNING"

    # Resume remaining 6 days
    sim = coord.run_simulation(db_session, sim.id)
    assert sim.current_day_index == 10
    assert sim.status == "COMPLETED"
