"""Edge-case tests for DB failures, missing records, routing halts, and service outages."""

from datetime import date
from decimal import Decimal
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest

from compliance.engine import ComplianceEngine
from database.session import get_db, reset_engine
from execution.executor import ExecutionEngine
from main import create_app
from models.order import ExecutedOrder
from models.policy import InvestmentPolicy
from orchestration.graph import build_apms_graph
from orchestration.state import APMSState
from schemas.api import SimCreateRequest
from simulation.runner import SimulationCoordinator
from utils.exceptions import (
    ComplianceUnavailableError,
    InsufficientFundsError,
    NotFoundError,
)


def test_execution_raises_on_missing_order_or_missing_policy(db_session, sample_account_factory, order_factory):
    sim, client, _, portfolio, intel = sample_account_factory()
    order = order_factory(sim_id=sim.id, client_id=client.id, portfolio_id=portfolio.id, quantity=Decimal("10"))
    comp = ComplianceEngine().validate_and_authorize(
        db_session, proposed_order=order, market_intel=intel, projected_volatility=0.05
    )

    with pytest.raises(NotFoundError):
        ExecutionEngine().execute_order(
            db_session,
            proposed_order_id=uuid4(),
            compliance_validation_id=comp.validation_id,
            idempotency_key="missing-ord",
        )

    # Deactivate all policies -> fail closed at execution boundary
    for pol in db_session.query(InvestmentPolicy).all():
        pol.is_active = False
    db_session.commit()

    with pytest.raises(ComplianceUnavailableError):
        ExecutionEngine().execute_order(
            db_session,
            proposed_order_id=order.id,
            compliance_validation_id=comp.validation_id,
            idempotency_key=order.idempotency_key,
        )


def test_execution_insufficient_cash_and_holdings_fail_closed(db_session, sample_account_factory, order_factory):
    sim, client, _, portfolio, intel = sample_account_factory(initial_capital=Decimal("100000"))
    # Approved for 50 shares, then drain portfolio cash before execution
    order_buy = order_factory(sim_id=sim.id, client_id=client.id, portfolio_id=portfolio.id, quantity=Decimal("50"))
    comp_buy = ComplianceEngine().validate_and_authorize(
        db_session, proposed_order=order_buy, market_intel=intel, projected_volatility=0.05
    )
    portfolio.cash_balance = Decimal("100")
    db_session.commit()

    with pytest.raises(InsufficientFundsError):
        ExecutionEngine().execute_order(
            db_session,
            proposed_order_id=order_buy.id,
            compliance_validation_id=comp_buy.validation_id,
            idempotency_key=order_buy.idempotency_key,
        )
    assert portfolio.cash_balance == Decimal("100")

    # SELL without holding fails closed
    order_sell = order_factory(
        sim_id=sim.id, client_id=client.id, portfolio_id=portfolio.id, side="SELL", quantity=Decimal("10")
    )
    # Bypass check via direct validation row test not needed: try executing with comp_buy? No, mismatch;
    # test SELL validation rejects insufficient holding cleanly:
    comp_sell = ComplianceEngine().validate_and_authorize(
        db_session, proposed_order=order_sell, market_intel=intel, projected_volatility=0.05
    )
    assert comp_sell.decision == "REJECTED"
    assert any("ORDER_QTY_AND_BALANCE" in r for r in comp_sell.rejection_reasons)


def test_langgraph_conditional_halt_paths(db_session, sample_account_factory):
    graph = build_apms_graph()

    # 1. Invalid profile halts before MarketIntelligenceAgent
    sim, client, _, portfolio, intel = sample_account_factory(is_valid=False)
    out1 = graph.invoke(
        {
            "simulation_run_id": sim.id,
            "sim_date": date(2024, 1, 2),
            "day_index": 0,
            "client_id": client.id,
            "portfolio_id": portfolio.id,
            "market_intel": intel,
            "is_rebalance_check_day": True,
        },
        config={"configurable": {"db": db_session}},
    )
    assert "MarketIntelligenceAgent" not in out1["step_statuses"]
    assert "TradeExecutionAgent" not in out1["step_statuses"]

    # 2. No rebalance check day skips Risk, Compliance, Execution
    sim2, client2, _, portfolio2, intel2 = sample_account_factory(is_valid=True)
    out2 = graph.invoke(
        {
            "simulation_run_id": sim2.id,
            "sim_date": date(2024, 1, 2),
            "day_index": 1,
            "client_id": client2.id,
            "portfolio_id": portfolio2.id,
            "market_intel": intel2,
            "is_rebalance_check_day": False,
        },
        config={"configurable": {"db": db_session}},
    )
    assert "RiskManagementAgent" not in out2["step_statuses"]
    assert "TradeExecutionAgent" not in out2["step_statuses"]

    # 3. Risk rejection skips Compliance and Execution
    sim3, client3, _, portfolio3, intel3 = sample_account_factory(
        is_valid=True,
        max_volatility=Decimal("0.01"),
        target_allocation={"EQUITY": 0.90, "CASH": 0.10},
        permitted_categories=["EQUITY"],
    )
    out3 = graph.invoke(
        {
            "simulation_run_id": sim3.id,
            "sim_date": date(2024, 1, 2),
            "day_index": 0,
            "client_id": client3.id,
            "portfolio_id": portfolio3.id,
            "market_intel": intel3,
            "is_rebalance_check_day": True,
        },
        config={"configurable": {"db": db_session}},
    )
    assert out3["risk_assessment"].approved is False
    assert "ComplianceSuitabilityAgent" not in out3["step_statuses"]
    assert db_session.query(ExecutedOrder).count() == 0


def test_simulation_coordinator_marks_failed_on_missing_market_data(db_session):
    coord = SimulationCoordinator()
    sim = coord.create_simulation(db_session, SimCreateRequest(seed=5, total_days=5, num_clients=2))
    # Delete market bars for day 2 to simulate corrupt/missing market state
    from models.asset import MarketPrice

    db_session.query(MarketPrice).filter_by(simulation_run_id=sim.id, day_index=2).delete()
    db_session.commit()

    with pytest.raises(RuntimeError, match="Missing market bars"):
        coord.run_simulation(db_session, sim.id)

    db_session.refresh(sim)
    assert sim.status == "FAILED"
    assert "Missing market bars" in (sim.error_message or "")


def test_health_endpoint_returns_503_on_database_failure(test_db_url):
    reset_engine(test_db_url)
    app = create_app()

    class BrokenSession:
        def execute(self, *_args, **_kwargs):
            raise ConnectionError("DB connection dropped")

    def _broken_db():
        yield BrokenSession()

    app.dependency_overrides[get_db] = _broken_db
    with TestClient(app) as client:
        r = client.get("/api/v1/health")
        assert r.status_code == 503
        assert "Database unavailable" in r.json()["detail"]
