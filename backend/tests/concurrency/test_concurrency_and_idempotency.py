"""Concurrency and duplicate-order idempotency tests."""

from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import select

from compliance.engine import ComplianceEngine
from execution.executor import ExecutionEngine
from models.asset import Asset
from models.client import Client, ClientProfile, InvestmentObjective
from models.order import ExecutedOrder, ProposedOrder
from models.portfolio import Portfolio, PortfolioHolding
from models.simulation import SimulationRun
from schemas.domain import AssetMarketMetricDTO, MarketIntelDTO
from utils.exceptions import DuplicateExecutionError
from utils.hashing import compute_order_payload_hash


def test_concurrent_duplicate_execution_prevented(session_factory, db_session):
    sim = SimulationRun(
        name="conc",
        seed=1,
        status="RUNNING",
        start_date=date(2024, 1, 2),
        end_date=date(2024, 1, 10),
        total_days=5,
        num_clients=1,
    )
    db_session.add(sim)
    db_session.flush()

    obj = db_session.scalar(select(InvestmentObjective).where(InvestmentObjective.code == "BALANCED"))
    client = Client(external_code="CONC-001", name="Concurrent Client", status="ACTIVE")
    db_session.add(client)
    db_session.flush()

    db_session.add(
        ClientProfile(
            client_id=client.id,
            objective_id=obj.id,
            risk_tolerance="MODERATE",
            horizon_years=10,
            liquidity_need="MEDIUM",
            target_allocation={"ETF": 0.50, "GOV_BOND": 0.40, "CASH": 0.10},
            max_asset_concentration=Decimal("0.40"),
            max_portfolio_volatility=Decimal("0.20"),
            min_cash_reserve_pct=Decimal("0.05"),
            restricted_asset_symbols=[],
            permitted_categories=["ETF", "GOV_BOND"],
            is_valid=True,
        )
    )
    portfolio = Portfolio(
        client_id=client.id,
        simulation_run_id=sim.id,
        initial_capital=Decimal("100000"),
        cash_balance=Decimal("100000"),
        total_value=Decimal("100000"),
    )
    db_session.add(portfolio)
    db_session.flush()

    asset = db_session.scalar(select(Asset).where(Asset.symbol == "GB_SHORT"))
    policy = ComplianceEngine().get_active_policy(db_session)
    oid = uuid4()
    qty = Decimal("100")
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
        rationale="concurrency test",
        payload_hash=phash,
        status="PENDING",
        idempotency_key=f"conc-{oid}",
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
                rolling_vol_annualized=0.025,
                expected_annual_return=0.044,
                annual_volatility=0.025,
            )
        },
    )
    comp = ComplianceEngine().validate_and_authorize(
        db_session, proposed_order=order, market_intel=intel, projected_volatility=0.025
    )
    db_session.commit()
    assert comp.decision == "APPROVED"

    def _worker(_idx: int) -> str:
        sess = session_factory()
        try:
            ExecutionEngine().execute_order(
                sess,
                proposed_order_id=order.id,
                compliance_validation_id=comp.validation_id,
                idempotency_key=order.idempotency_key,
                commit=True,
            )
            return "SUCCESS"
        except DuplicateExecutionError:
            return "DUPLICATE_BLOCKED"
        finally:
            sess.close()

    with ThreadPoolExecutor(max_workers=8) as pool:
        outcomes = list(pool.map(_worker, range(8)))

    assert outcomes.count("SUCCESS") == 1
    assert outcomes.count("DUPLICATE_BLOCKED") == 7

    # Verify exact accounting after concurrent attempts
    verify_sess = session_factory()
    try:
        exec_count = verify_sess.query(ExecutedOrder).filter_by(proposed_order_id=order.id).count()
        assert exec_count == 1
        refreshed_port = verify_sess.get(Portfolio, portfolio.id)
        holding = verify_sess.scalar(
            select(PortfolioHolding).where(PortfolioHolding.portfolio_id == portfolio.id)
        )
        assert holding is not None and holding.quantity == Decimal("100.00000000")
        # 100 * 100 = 10,000 notional + 5 slip + 5 fee = 10,010
        assert refreshed_port.cash_balance == Decimal("89990.00000000")
    finally:
        verify_sess.close()
