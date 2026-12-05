"""Shared Pytest fixtures with isolated DBs, env cleanup, and domain factories."""

from datetime import date
from decimal import Decimal
from pathlib import Path
import sys
import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from compliance.engine import ComplianceEngine  # noqa: E402
from config import get_settings  # noqa: E402
from database.base import Base  # noqa: E402
from database.session import create_apms_engine, reset_engine  # noqa: E402
import models  # noqa: E402, F401
from models.asset import Asset  # noqa: E402
from models.client import Client, ClientProfile, InvestmentObjective  # noqa: E402
from models.order import ProposedOrder  # noqa: E402
from models.portfolio import Portfolio  # noqa: E402
from models.simulation import SimulationRun  # noqa: E402
from schemas.domain import AssetMarketMetricDTO, MarketIntelDTO  # noqa: E402
from simulation.seeder import seed_reference_data  # noqa: E402
from utils.hashing import compute_order_payload_hash  # noqa: E402


@pytest.fixture(autouse=True)
def isolated_settings(monkeypatch):
    """Ensure cached settings do not leak across tests."""
    get_settings.cache_clear()
    monkeypatch.setenv("AUTO_BOOTSTRAP_SIMULATION", "false")
    yield
    get_settings.cache_clear()


@pytest.fixture()
def test_db_url(tmp_path: Path) -> str:
    db_file = tmp_path / f"apms_test_{uuid.uuid4().hex[:8]}.db"
    return f"sqlite:///{db_file.as_posix()}"


@pytest.fixture()
def db_engine(test_db_url: str):
    engine = create_apms_engine(test_db_url)
    Base.metadata.create_all(bind=engine)
    yield engine
    engine.dispose()


@pytest.fixture()
def session_factory(db_engine):
    return sessionmaker(bind=db_engine, autocommit=False, autoflush=False, expire_on_commit=False)


@pytest.fixture()
def db_session(session_factory):
    session = session_factory()
    try:
        seed_reference_data(session)
        session.commit()
        yield session
    finally:
        session.close()


@pytest.fixture()
def sample_account_factory(db_session):
    """Factory creating an isolated simulation, client, profile, portfolio, and market intel."""

    def _create(
        *,
        risk_tolerance: str = "MODERATE",
        objective_code: str = "BALANCED",
        liquidity_need: str = "MEDIUM",
        initial_capital: Decimal = Decimal("100000"),
        cash_balance: Decimal | None = None,
        max_concentration: Decimal = Decimal("0.35"),
        max_volatility: Decimal = Decimal("0.20"),
        min_cash_reserve_pct: Decimal = Decimal("0.05"),
        restricted_symbols: list[str] | None = None,
        permitted_categories: list[str] | None = None,
        target_allocation: dict | None = None,
        trade_date: date = date(2024, 1, 2),
        is_valid: bool = True,
        client_status: str = "ACTIVE",
    ):
        sim = SimulationRun(
            name=f"test-sim-{uuid.uuid4().hex[:6]}",
            seed=42,
            status="RUNNING",
            start_date=trade_date,
            end_date=trade_date,
            total_days=5,
            num_clients=1,
        )
        db_session.add(sim)
        db_session.flush()

        obj = db_session.scalar(
            select(InvestmentObjective).where(InvestmentObjective.code == objective_code)
        )
        client = Client(
            external_code=f"TST-{uuid.uuid4().hex[:6]}",
            name="Test Client",
            status=client_status,
        )
        db_session.add(client)
        db_session.flush()

        profile = ClientProfile(
            client_id=client.id,
            objective_id=obj.id,
            risk_tolerance=risk_tolerance,
            horizon_years=10,
            liquidity_need=liquidity_need,
            target_allocation=target_allocation
            or {"ETF": 0.40, "GOV_BOND": 0.40, "MONEY_MARKET": 0.10, "CASH": 0.10},
            max_asset_concentration=max_concentration,
            max_portfolio_volatility=max_volatility,
            min_cash_reserve_pct=min_cash_reserve_pct,
            restricted_asset_symbols=restricted_symbols or [],
            permitted_categories=permitted_categories
            or ["EQUITY", "ETF", "GOV_BOND", "CORP_BOND", "MONEY_MARKET"],
            is_valid=is_valid,
        )
        db_session.add(profile)

        cash = initial_capital if cash_balance is None else cash_balance
        portfolio = Portfolio(
            client_id=client.id,
            simulation_run_id=sim.id,
            initial_capital=initial_capital,
            cash_balance=cash,
            total_value=cash,
        )
        db_session.add(portfolio)
        db_session.flush()

        assets = db_session.scalars(select(Asset)).all()
        metrics = {
            str(a.id): AssetMarketMetricDTO(
                asset_id=a.id,
                symbol=a.symbol,
                name=a.name,
                category=a.category,
                risk_class=a.risk_class,
                liquidity_tier=a.liquidity_tier,
                allow_fractional=a.allow_fractional,
                is_active=a.is_active,
                trade_date=trade_date,
                close_price=a.base_price,
                daily_return=Decimal("0.001"),
                rolling_return_20d=0.01,
                rolling_vol_annualized=float(a.annual_volatility),
                expected_annual_return=float(a.expected_annual_return),
                annual_volatility=float(a.annual_volatility),
            )
            for a in assets
        }
        intel = MarketIntelDTO(
            simulation_run_id=sim.id,
            trade_date=trade_date,
            day_index=0,
            data_quality="OK",
            regime="BULL",
            risk_free_rate=0.04,
            asset_metrics=metrics,
        )
        db_session.commit()
        return sim, client, profile, portfolio, intel

    return _create


@pytest.fixture()
def order_factory(db_session):
    """Factory creating a persisted ProposedOrder bound to the active policy."""

    def _create(
        *,
        sim_id: uuid.UUID,
        client_id: uuid.UUID,
        portfolio_id: uuid.UUID,
        symbol: str = "GB_SHORT",
        side: str = "BUY",
        quantity: Decimal = Decimal("50"),
        trade_date: date = date(2024, 1, 2),
        reference_price: Decimal | None = None,
    ) -> ProposedOrder:
        asset = db_session.scalar(select(Asset).where(Asset.symbol == symbol))
        policy = ComplianceEngine().get_active_policy(db_session)
        oid = uuid.uuid4()
        price = reference_price if reference_price is not None else asset.base_price
        phash = compute_order_payload_hash(
            proposed_order_id=oid,
            client_id=client_id,
            portfolio_id=portfolio_id,
            asset_id=asset.id,
            side=side,
            quantity=quantity,
            reference_price=price,
            policy_version=policy.version,
        )
        order = ProposedOrder(
            id=oid,
            simulation_run_id=sim_id,
            client_id=client_id,
            portfolio_id=portfolio_id,
            asset_id=asset.id,
            trade_date=trade_date,
            side=side,
            quantity=quantity,
            reference_price=price,
            rationale=f"test {side} {symbol}",
            payload_hash=phash,
            status="PENDING",
            idempotency_key=f"ord-{oid}",
        )
        db_session.add(order)
        db_session.commit()
        return order

    return _create
