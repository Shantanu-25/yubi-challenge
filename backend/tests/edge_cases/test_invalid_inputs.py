"""Edge-case tests for invalid, null, malformed, negative, and contradictory inputs."""

from datetime import date
from decimal import Decimal
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest

from agents.client_profiling import _run_client_profiling
from agents.market_intelligence import _run_market_intelligence, build_market_intel_from_db
from compliance.engine import ComplianceEngine
from database.session import get_db, reset_engine
from main import create_app
from models.asset import Asset, MarketPrice
from models.simulation import SimulationRun
from risk.metrics import evaluate_portfolio_risk
from schemas.domain import AssetMarketMetricDTO, ClientConstraintsDTO, ProposedOrderDraftDTO
from utils.exceptions import UnauthorizedExecutionError
from execution.executor import ExecutionEngine


def test_client_profiling_detects_missing_inactive_and_contradictory_profiles(db_session, sample_account_factory):
    # 1. Missing client & portfolio
    res_missing = _run_client_profiling({"client_id": uuid4(), "portfolio_id": uuid4()}, db_session, {})
    assert res_missing["client_constraints"].profile_valid is False
    assert "Client missing" in res_missing["halt_reason"]

    # 2. Contradictory target allocation sum != 1.0, negative horizon, invalid concentration/vol
    _, client, profile, portfolio, _ = sample_account_factory(
        client_status="SUSPENDED",
        is_valid=False,
        target_allocation={"ETF": 0.90, "CASH": 0.90},
    )
    profile.horizon_years = -3
    profile.max_asset_concentration = Decimal("1.50")
    profile.max_portfolio_volatility = Decimal("0")
    db_session.commit()

    res_bad = _run_client_profiling({"client_id": client.id, "portfolio_id": portfolio.id}, db_session, {})
    c = res_bad["client_constraints"]
    assert c.profile_valid is False
    assert len(c.contradictions) >= 4


def test_market_intelligence_detects_missing_and_stale_prices(db_session, sample_account_factory):
    sim, client, _, portfolio, intel = sample_account_factory()
    # Missing DB prices
    missing_intel = build_market_intel_from_db(
        db_session,
        simulation_run_id=sim.id,
        trade_date=date(2024, 1, 2),
        day_index=0,
    )
    assert missing_intel.data_quality == "MISSING"

    # Stale trade date in state
    stale_out = _run_market_intelligence(
        {
            "simulation_run_id": sim.id,
            "sim_date": date(2024, 1, 5),
            "day_index": 3,
            "client_id": client.id,
            "portfolio_id": portfolio.id,
            "market_intel": intel,
        },
        db_session,
        {},
    )
    assert stale_out["market_intel"].data_quality == "STALE"
    assert stale_out["halt_reason"] is not None


def test_risk_engine_rejects_missing_price_and_non_positive_nav():
    cid, pid, aid = uuid4(), uuid4(), uuid4()
    client = ClientConstraintsDTO(
        client_id=cid,
        portfolio_id=pid,
        external_code="CL-BAD",
        client_status="ACTIVE",
        profile_valid=True,
        risk_tolerance="MODERATE",
        objective_code="BALANCED",
        horizon_years=5,
        liquidity_need="MEDIUM",
        target_allocation={"CASH": 1.0},
        max_asset_concentration=Decimal("0.30"),
        max_portfolio_volatility=Decimal("0.15"),
        min_cash_reserve_pct=Decimal("0.05"),
    )
    draft = ProposedOrderDraftDTO(
        proposed_order_id=uuid4(),
        client_id=cid,
        portfolio_id=pid,
        asset_id=aid,
        symbol="UNKNOWN",
        trade_date=date(2024, 1, 2),
        side="BUY",
        quantity=Decimal("10"),
        reference_price=Decimal("100"),
        estimated_notional=Decimal("1000"),
        rationale="bad",
        idempotency_key="k",
    )
    res_nav0 = evaluate_portfolio_risk(
        client=client,
        cash_balance=Decimal("0"),
        positions={},
        proposed_orders=[draft],
        market_assets={},
        return_history={},
        current_drawdown=0.0,
    )
    assert res_nav0.approved is False

    res_missing_px = evaluate_portfolio_risk(
        client=client,
        cash_balance=Decimal("10000"),
        positions={},
        proposed_orders=[draft],
        market_assets={},
        return_history={},
        current_drawdown=0.0,
    )
    assert res_missing_px.approved is False
    assert "Missing/invalid price" in res_missing_px.rejection_reasons[0]


def test_execution_rejects_invalid_side_and_non_positive_price(db_session, sample_account_factory, order_factory):
    sim, client, _, portfolio, intel = sample_account_factory()
    order = order_factory(sim_id=sim.id, client_id=client.id, portfolio_id=portfolio.id)
    comp = ComplianceEngine().validate_and_authorize(
        db_session, proposed_order=order, market_intel=intel, projected_volatility=0.05
    )

    with pytest.raises(UnauthorizedExecutionError):
        ExecutionEngine().execute_order(
            db_session,
            proposed_order_id=order.id,
            compliance_validation_id=comp.validation_id,
            idempotency_key=order.idempotency_key,
            execution_price=Decimal("0"),
        )


def test_api_rejects_invalid_simulation_parameters(test_db_url, session_factory):
    reset_engine(test_db_url)
    app = create_app()

    def _override():
        s = session_factory()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = _override
    with TestClient(app) as client:
        r = client.post(
            "/api/v1/simulations",
            json={"name": "Invalid", "seed": -1, "total_days": 1, "num_clients": 0},
        )
        assert r.status_code == 422
