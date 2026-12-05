"""Unit tests for SQLAlchemy ORM models, relationships, and DB constraints."""

from datetime import date
from decimal import Decimal
import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from models.asset import Asset, MarketPrice
from models.client import Client, ClientProfile, InvestmentObjective
from models.enums import MarketRegime, OrderSide, RiskTolerance
from models.order import ProposedOrder
from models.portfolio import Portfolio, PortfolioHolding
from models.simulation import SimulationRun


def test_enum_values():
    assert RiskTolerance.CONSERVATIVE == "CONSERVATIVE"
    assert OrderSide.BUY == "BUY"
    assert MarketRegime.VOLATILITY_SHOCK == "VOLATILITY_SHOCK"


def test_client_profile_portfolio_relationships(db_session, sample_account_factory):
    _, client, profile, portfolio, _ = sample_account_factory()
    loaded = db_session.get(Client, client.id)
    assert loaded.profile.id == profile.id
    assert loaded.portfolio.id == portfolio.id
    assert loaded.profile.objective is not None


def test_duplicate_external_code_rejected_by_unique_constraint(db_session):
    c1 = Client(external_code="DUP-001", name="First", status="ACTIVE")
    c2 = Client(external_code="DUP-001", name="Second", status="ACTIVE")
    db_session.add(c1)
    db_session.commit()
    db_session.add(c2)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_portfolio_negative_cash_rejected_by_check_constraint(db_session, sample_account_factory):
    _, _, _, portfolio, _ = sample_account_factory()
    portfolio.cash_balance = Decimal("-1.00")
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_holding_negative_quantity_rejected_by_check_constraint(db_session, sample_account_factory):
    _, _, _, portfolio, _ = sample_account_factory()
    asset = db_session.scalar(select(Asset).where(Asset.symbol == "GB_SHORT"))
    db_session.add(
        PortfolioHolding(
            portfolio_id=portfolio.id,
            asset_id=asset.id,
            quantity=Decimal("-5"),
            avg_cost_basis=Decimal("100"),
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_market_price_non_positive_close_rejected(db_session):
    sim = SimulationRun(
        name="chk",
        seed=1,
        status="PENDING",
        start_date=date(2024, 1, 2),
        end_date=date(2024, 1, 2),
        total_days=1,
        num_clients=1,
    )
    db_session.add(sim)
    db_session.flush()
    asset = db_session.scalar(select(Asset).where(Asset.symbol == "GB_SHORT"))
    db_session.add(
        MarketPrice(
            simulation_run_id=sim.id,
            asset_id=asset.id,
            trade_date=date(2024, 1, 2),
            day_index=0,
            open_price=Decimal("100"),
            close_price=Decimal("0"),
            daily_return=Decimal("0"),
            regime="BULL",
            risk_free_rate=Decimal("0.04"),
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()
