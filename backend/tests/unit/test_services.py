"""Unit tests for core services, agent handlers, rebalancer, risk, execution, and reporting."""

from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import MagicMock
from uuid import uuid4

from agents.compliance_agent import _run_compliance_agent
from agents.market_intelligence import build_market_intel_from_db
from agents.trade_execution import _run_trade_execution
from compliance.engine import ComplianceEngine
from execution.executor import ExecutionEngine
from models.asset import Asset, MarketPrice
from models.portfolio import PortfolioHolding
from models.simulation import SimulationRun
from portfolio.analytics import HoldingPosition, compute_portfolio_valuation
from portfolio.rebalancer import generate_rebalance_orders
from reporting.service import build_client_report, build_dashboard_summary
from risk.metrics import compute_covariance_matrix
from schemas.domain import (
    ClientConstraintsDTO,
    ComplianceResultDTO,
    ProposedOrderDraftDTO,
    RiskAssessmentDTO,
)
from utils.exceptions import InsufficientFundsError


def test_build_market_intel_from_db_rolling_and_abnormal_moves(db_session):
    sim = SimulationRun(
        name="mkt-intel",
        seed=1,
        status="RUNNING",
        start_date=date(2024, 1, 2),
        end_date=date(2024, 1, 2),
        total_days=1,
        num_clients=1,
    )
    db_session.add(sim)
    db_session.flush()

    assets = db_session.query(Asset).all()
    hist = {}
    for idx, asset in enumerate(assets):
        ret = Decimal("0.045") if idx == 0 else Decimal("0.002")
        hist[asset.id] = [0.001 * ((i % 5) - 2) for i in range(25)]
        db_session.add(
            MarketPrice(
                simulation_run_id=sim.id,
                asset_id=asset.id,
                trade_date=date(2024, 1, 2),
                day_index=0,
                open_price=asset.base_price,
                close_price=asset.base_price * (Decimal("1") + ret),
                daily_return=ret,
                regime="VOLATILITY_SHOCK",
                risk_free_rate=Decimal("0.04"),
            )
        )
    db_session.commit()

    intel = build_market_intel_from_db(
        db_session,
        simulation_run_id=sim.id,
        trade_date=date(2024, 1, 2),
        day_index=0,
        asset_return_history=hist,
    )
    assert intel.data_quality == "OK"
    assert len(intel.asset_metrics) == len(assets)
    assert any("Regime=VOLATILITY_SHOCK" in msg for msg in intel.abnormal_conditions)
    assert any("%" in msg for msg in intel.abnormal_conditions)


def test_rebalancer_sell_overweight_and_integer_shares(sample_account_factory):
    _, client, _, portfolio, intel = sample_account_factory(
        risk_tolerance="MODERATE",
        target_allocation={"GOV_BOND": 0.30, "ETF": 0.60, "CASH": 0.10},
        max_concentration=Decimal("0.65"),
    )
    gb_metric = next(m for m in intel.asset_metrics.values() if m.symbol == "GB_SHORT")
    etf_metric = next(m for m in intel.asset_metrics.values() if m.symbol == "ETF_SP500")
    # Force integer-share test on ETF
    etf_int = etf_metric.model_copy(update={"allow_fractional": False})
    market_assets = dict(intel.asset_metrics)
    market_assets[str(etf_int.asset_id)] = etf_int

    positions = {
        str(gb_metric.asset_id): HoldingPosition(
            asset_id=gb_metric.asset_id,
            symbol="GB_SHORT",
            category="GOV_BOND",
            quantity=Decimal("800"),
            price=gb_metric.close_price,
            allow_fractional=True,
            risk_class="LOW",
            liquidity_tier="T0",
        )
    }
    valuation = compute_portfolio_valuation(
        cash_balance=Decimal("20000"),
        positions=list(positions.values()),
        target_allocation={"GOV_BOND": 0.30, "ETF": 0.60, "CASH": 0.10},
    )
    constraints = ClientConstraintsDTO(
        client_id=client.id,
        portfolio_id=portfolio.id,
        external_code=client.external_code,
        client_status="ACTIVE",
        profile_valid=True,
        risk_tolerance="MODERATE",
        objective_code="BALANCED",
        horizon_years=10,
        liquidity_need="MEDIUM",
        target_allocation={"GOV_BOND": Decimal("0.30"), "ETF": Decimal("0.60"), "CASH": Decimal("0.10")},
        max_asset_concentration=Decimal("0.65"),
        max_portfolio_volatility=Decimal("0.20"),
        min_cash_reserve_pct=Decimal("0.05"),
        restricted_asset_symbols=[],
        permitted_categories=["GOV_BOND", "ETF"],
    )

    triggered, drafts = generate_rebalance_orders(
        client=constraints,
        valuation=valuation,
        positions_by_asset=positions,
        market_assets=market_assets,
        trade_date=date(2024, 1, 2),
        drift_threshold=0.05,
    )
    assert triggered is True
    sides = [d.side for d in drafts]
    assert "SELL" in sides
    assert "BUY" in sides
    # SELL must appear before BUY
    assert sides.index("SELL") < sides.index("BUY")
    for d in drafts:
        if d.symbol == "ETF_SP500":
            assert d.quantity == d.quantity.to_integral_value()


def test_covariance_matrix_full_history_and_empty():
    assert compute_covariance_matrix([], {}, {}).shape == (0, 0)

    a1, a2 = uuid4(), uuid4()
    hist = {
        a1: [0.01 * ((i % 3) - 1) for i in range(30)],
        a2: [0.005 * ((i % 4) - 1.5) for i in range(30)],
    }
    cov = compute_covariance_matrix([a1, a2], hist, {}, min_history=20)
    assert cov.shape == (2, 2)
    assert cov[0, 0] > 0 and cov[1, 1] > 0


def test_execution_buy_weighted_average_cost_and_sell(db_session, sample_account_factory, order_factory):
    sim, client, _, portfolio, intel = sample_account_factory()
    o1 = order_factory(sim_id=sim.id, client_id=client.id, portfolio_id=portfolio.id, symbol="GB_SHORT", side="BUY", quantity=Decimal("100"))
    c1 = ComplianceEngine().validate_and_authorize(db_session, proposed_order=o1, market_intel=intel, projected_volatility=0.05)
    ExecutionEngine().execute_order(
        db_session,
        proposed_order_id=o1.id,
        compliance_validation_id=c1.validation_id,
        idempotency_key=o1.idempotency_key,
        execution_price=Decimal("100.00"),
        commit=True,
    )

    # Second BUY at higher price updates weighted avg cost basis
    o2 = order_factory(sim_id=sim.id, client_id=client.id, portfolio_id=portfolio.id, symbol="GB_SHORT", side="BUY", quantity=Decimal("100"), reference_price=Decimal("120.00"))
    intel_up = intel.model_copy(
        update={
            "asset_metrics": {
                **intel.asset_metrics,
                str(o2.asset_id): intel.asset_metrics[str(o2.asset_id)].model_copy(update={"close_price": Decimal("120.00")}),
            }
        }
    )
    c2 = ComplianceEngine().validate_and_authorize(db_session, proposed_order=o2, market_intel=intel_up, projected_volatility=0.05)
    ExecutionEngine().execute_order(
        db_session,
        proposed_order_id=o2.id,
        compliance_validation_id=c2.validation_id,
        idempotency_key=o2.idempotency_key,
        execution_price=Decimal("120.00"),
        commit=True,
    )

    holding = db_session.query(PortfolioHolding).filter_by(portfolio_id=portfolio.id, asset_id=o1.asset_id).one()
    assert holding.quantity == Decimal("200.00000000")
    assert holding.avg_cost_basis == Decimal("110.00000000")

    # Full SELL exits position and resets avg_cost_basis to 0
    o3 = order_factory(sim_id=sim.id, client_id=client.id, portfolio_id=portfolio.id, symbol="GB_SHORT", side="SELL", quantity=Decimal("200"), reference_price=Decimal("120.00"))
    c3 = ComplianceEngine().validate_and_authorize(db_session, proposed_order=o3, market_intel=intel_up, projected_volatility=0.05)
    res3 = ExecutionEngine().execute_order(
        db_session,
        proposed_order_id=o3.id,
        compliance_validation_id=c3.validation_id,
        idempotency_key=o3.idempotency_key,
        execution_price=Decimal("120.00"),
        commit=True,
    )
    assert res3.status == "EXECUTED"
    db_session.refresh(holding)
    assert holding.quantity == Decimal("0")
    assert holding.avg_cost_basis == Decimal("0")


def test_trade_execution_agent_handles_mocked_failure_safely(db_session, sample_account_factory):
    sim, client, _, portfolio, intel = sample_account_factory()
    oid, vid = uuid4(), uuid4()
    mock_exec = MagicMock(spec=ExecutionEngine)
    mock_exec.execute_order.side_effect = InsufficientFundsError("mocked cash failure")

    draft = ProposedOrderDraftDTO(
        proposed_order_id=oid,
        client_id=client.id,
        portfolio_id=portfolio.id,
        asset_id=uuid4(),
        symbol="GB_SHORT",
        trade_date=date(2024, 1, 2),
        side="BUY",
        quantity=Decimal("10"),
        reference_price=Decimal("100"),
        estimated_notional=Decimal("1000"),
        rationale="mock",
        idempotency_key="k",
    )
    comp = ComplianceResultDTO(
        proposed_order_id=oid,
        validation_id=vid,
        policy_version=1,
        decision="APPROVED",
        payload_hash="a" * 64,
        validated_at=intel.trade_date,
        expires_at=intel.trade_date + timedelta(days=1),
    )
    state = {
        "proposed_orders": [draft],
        "compliance_results": [comp],
        "market_intel": intel,
        "slippage_bps": 5.0,
        "commission_bps": 5.0,
    }
    out = _run_trade_execution(state, db_session, {"execution_engine": mock_exec})
    assert len(out["execution_results"]) == 1
    assert out["execution_results"][0].status == "FAILED"
    assert "mocked cash failure" in out["execution_results"][0].error_message


def test_reporting_idle_dashboard_and_client_report(db_session, sample_account_factory):
    summary_idle = build_dashboard_summary(db_session, sim_run_id=uuid4())
    assert summary_idle.simulation_status == "IDLE"

    sim, client, _, _, _ = sample_account_factory()
    report = build_client_report(db_session, client.id, sim_run_id=sim.id)
    assert report.client_code == client.external_code
    assert report.compliance_breaches == 0
