"""Adversarial & compliance-boundary tests proving fail-closed execution."""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import select

from compliance.engine import ComplianceEngine
from execution.executor import ExecutionEngine
from models.asset import Asset
from models.client import Client, ClientProfile, InvestmentObjective
from models.order import ExecutedOrder, ProposedOrder
from models.policy import InvestmentPolicy
from models.portfolio import Portfolio
from models.simulation import SimulationRun
from orchestration.graph import build_apms_graph
from orchestration.state import APMSState
from schemas.domain import AssetMarketMetricDTO, MarketIntelDTO
from utils.exceptions import (
    ExpiredApprovalError,
    PolicyDriftError,
    TamperedOrderError,
    UnauthorizedExecutionError,
)
from utils.hashing import compute_order_payload_hash


def _setup_client_and_order(db_session, *, risk_tolerance="CONSERVATIVE", restricted=None, symbol="EQ_TECH", qty=Decimal("50")):
    sim = SimulationRun(
        name="adv",
        seed=1,
        status="RUNNING",
        start_date=date(2024, 1, 2),
        end_date=date(2024, 1, 10),
        total_days=5,
        num_clients=1,
    )
    db_session.add(sim)
    db_session.flush()

    obj = db_session.scalar(select(InvestmentObjective).where(InvestmentObjective.code == "INCOME"))
    client = Client(external_code=f"ADV-{uuid4().hex[:6]}", name="Adversarial Client", status="ACTIVE")
    db_session.add(client)
    db_session.flush()

    profile = ClientProfile(
        client_id=client.id,
        objective_id=obj.id,
        risk_tolerance=risk_tolerance,
        horizon_years=5,
        liquidity_need="HIGH",
        target_allocation={"GOV_BOND": 0.60, "MONEY_MARKET": 0.30, "CASH": 0.10},
        max_asset_concentration=Decimal("0.30"),
        max_portfolio_volatility=Decimal("0.15"),
        min_cash_reserve_pct=Decimal("0.10"),
        restricted_asset_symbols=restricted or [],
        permitted_categories=["GOV_BOND", "MONEY_MARKET", "ETF", "EQUITY"],
        is_valid=True,
    )
    db_session.add(profile)

    portfolio = Portfolio(
        client_id=client.id,
        simulation_run_id=sim.id,
        initial_capital=Decimal("100000"),
        cash_balance=Decimal("100000"),
        total_value=Decimal("100000"),
    )
    db_session.add(portfolio)
    db_session.flush()

    asset = db_session.scalar(select(Asset).where(Asset.symbol == symbol))
    policy = ComplianceEngine().get_active_policy(db_session)
    oid = uuid4()
    phash = compute_order_payload_hash(
        proposed_order_id=oid,
        client_id=client.id,
        portfolio_id=portfolio.id,
        asset_id=asset.id,
        side="BUY",
        quantity=qty,
        reference_price=asset.base_price,
        policy_version=policy.version,
    )
    order = ProposedOrder(
        id=oid,
        simulation_run_id=sim.id,
        client_id=client.id,
        portfolio_id=portfolio.id,
        asset_id=asset.id,
        trade_date=date(2024, 1, 2),
        side="BUY",
        quantity=qty,
        reference_price=asset.base_price,
        rationale="adversarial test",
        payload_hash=phash,
        status="PENDING",
        idempotency_key=f"adv-{oid}",
    )
    db_session.add(order)
    db_session.flush()

    intel = MarketIntelDTO(
        simulation_run_id=sim.id,
        trade_date=date(2024, 1, 2),
        day_index=0,
        data_quality="OK",
        regime="BULL",
        risk_free_rate=0.04,
        asset_metrics={
            str(asset.id): AssetMarketMetricDTO(
                asset_id=asset.id,
                symbol=asset.symbol,
                name=asset.name,
                category=asset.category,
                risk_class=asset.risk_class,
                liquidity_tier=asset.liquidity_tier,
                allow_fractional=asset.allow_fractional,
                is_active=asset.is_active,
                trade_date=date(2024, 1, 2),
                close_price=asset.base_price,
                daily_return=Decimal("0.001"),
                rolling_return_20d=0.01,
                rolling_vol_annualized=float(asset.annual_volatility),
                expected_annual_return=float(asset.expected_annual_return),
                annual_volatility=float(asset.annual_volatility),
            )
        },
    )
    db_session.commit()
    return sim, client, portfolio, asset, order, intel


def test_direct_execution_bypass_blocked(db_session):
    _, _, portfolio, _, order, _ = _setup_client_and_order(db_session, symbol="GB_SHORT")
    executor = ExecutionEngine()

    with pytest.raises(UnauthorizedExecutionError):
        executor.execute_order(
            db_session,
            proposed_order_id=order.id,
            compliance_validation_id=None,
            idempotency_key=order.idempotency_key,
        )
    assert portfolio.cash_balance == Decimal("100000")
    assert db_session.query(ExecutedOrder).count() == 0


def test_unsuitable_and_restricted_asset_rejected(db_session):
    # Conservative client trying to buy HIGH-risk restricted EQ_ENG
    _, _, _, _, order, intel = _setup_client_and_order(
        db_session, risk_tolerance="CONSERVATIVE", restricted=["EQ_ENG"], symbol="EQ_ENG"
    )
    res = ComplianceEngine().validate_and_authorize(
        db_session, proposed_order=order, market_intel=intel, projected_volatility=0.10
    )
    assert res.decision == "REJECTED"
    codes = {r.split(":")[0] for r in res.rejection_reasons}
    assert "RESTRICTED_ASSET" in codes
    assert "RISK_SUITABILITY" in codes
    assert "LIQUIDITY_REQUIREMENT" in codes

    # Execution boundary rejects using the REJECTED validation ID
    with pytest.raises(UnauthorizedExecutionError):
        ExecutionEngine().execute_order(
            db_session,
            proposed_order_id=order.id,
            compliance_validation_id=res.validation_id,
            idempotency_key=order.idempotency_key,
        )


def test_stale_market_data_rejected(db_session):
    _, _, _, _, order, intel = _setup_client_and_order(db_session, symbol="GB_SHORT", qty=Decimal("100"))
    stale_intel = intel.model_copy(update={"data_quality": "STALE"})
    res = ComplianceEngine().validate_and_authorize(
        db_session, proposed_order=order, market_intel=stale_intel, projected_volatility=0.05
    )
    assert res.decision == "REJECTED"
    assert any("MARKET_DATA_FRESHNESS" in r for r in res.rejection_reasons)


def test_tampered_order_after_approval_blocked(db_session):
    _, _, _, _, order, intel = _setup_client_and_order(db_session, symbol="GB_SHORT", qty=Decimal("100"))
    res = ComplianceEngine().validate_and_authorize(
        db_session, proposed_order=order, market_intel=intel, projected_volatility=0.05
    )
    assert res.decision == "APPROVED"

    # Tamper order quantity before execution
    order.quantity = Decimal("999")
    db_session.commit()

    with pytest.raises(TamperedOrderError):
        ExecutionEngine().execute_order(
            db_session,
            proposed_order_id=order.id,
            compliance_validation_id=res.validation_id,
            idempotency_key=order.idempotency_key,
        )


def test_policy_drift_between_approval_and_execution_blocked(db_session):
    _, _, _, _, order, intel = _setup_client_and_order(db_session, symbol="GB_SHORT", qty=Decimal("100"))
    res = ComplianceEngine().validate_and_authorize(
        db_session, proposed_order=order, market_intel=intel, projected_volatility=0.05
    )
    assert res.decision == "APPROVED"

    # Bump active policy version to v2 before execution
    v2 = InvestmentPolicy(
        version=2,
        name="Updated Policy v2",
        description="Stricter rules",
        rules_config={},
        is_active=True,
    )
    db_session.add(v2)
    db_session.commit()

    with pytest.raises(PolicyDriftError):
        ExecutionEngine().execute_order(
            db_session,
            proposed_order_id=order.id,
            compliance_validation_id=res.validation_id,
            idempotency_key=order.idempotency_key,
        )


def test_expired_approval_blocked(db_session):
    _, _, _, _, order, intel = _setup_client_and_order(db_session, symbol="GB_SHORT", qty=Decimal("100"))
    res = ComplianceEngine().validate_and_authorize(
        db_session, proposed_order=order, market_intel=intel, projected_volatility=0.05
    )
    from models.order import ComplianceValidation

    val = db_session.get(ComplianceValidation, res.validation_id)
    val.expires_at = datetime.now(timezone.utc) - timedelta(hours=1)
    db_session.commit()

    with pytest.raises(ExpiredApprovalError):
        ExecutionEngine().execute_order(
            db_session,
            proposed_order_id=order.id,
            compliance_validation_id=res.validation_id,
            idempotency_key=order.idempotency_key,
        )


def test_compliance_engine_outage_fails_closed_in_langgraph(db_session):
    sim, client, portfolio, _, _, intel = _setup_client_and_order(
        db_session, symbol="GB_SHORT", qty=Decimal("100")
    )

    class BrokenComplianceEngine(ComplianceEngine):
        def validate_and_authorize(self, *args, **kwargs):
            raise RuntimeError("Simulated compliance service outage")

    graph = build_apms_graph()
    state: APMSState = {
        "simulation_run_id": sim.id,
        "sim_date": date(2024, 1, 2),
        "day_index": 0,
        "client_id": client.id,
        "portfolio_id": portfolio.id,
        "drift_threshold": 0.05,
        "slippage_bps": 5.0,
        "commission_bps": 5.0,
        "is_rebalance_check_day": True,
        "market_intel": intel,
        "proposed_orders": [],
        "compliance_results": [],
        "execution_results": [],
        "monitoring_alerts": [],
        "step_statuses": {},
        "errors": [],
        "agent_logs": [],
    }
    out = graph.invoke(
        state,
        config={"configurable": {"db": db_session, "compliance_engine": BrokenComplianceEngine()}},
    )
    assert out["step_statuses"]["ComplianceSuitabilityAgent"] == "FAILED"
    assert "TradeExecutionAgent" not in out["step_statuses"]
    assert db_session.query(ExecutedOrder).count() == 0
    assert portfolio.cash_balance == Decimal("100000")
