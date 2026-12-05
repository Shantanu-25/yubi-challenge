"""Asset and MarketPrice ORM models."""

import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    ForeignKey,
    Index,
    Numeric,
    String,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from database.base import Base, BigIntPK, JSONType


class Asset(Base):
    __tablename__ = "assets"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    symbol: Mapped[str] = mapped_column(String(24), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    category: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    risk_class: Mapped[str] = mapped_column(String(16), nullable=False)
    liquidity_tier: Mapped[str] = mapped_column(String(8), nullable=False)
    expected_annual_return: Mapped[Decimal] = mapped_column(Numeric(12, 6), nullable=False)
    annual_volatility: Mapped[Decimal] = mapped_column(Numeric(12, 6), nullable=False)
    base_price: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False)
    allow_fractional: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    eligibility_metadata: Mapped[dict] = mapped_column(JSONType, nullable=False, default=dict)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    prices: Mapped[list["MarketPrice"]] = relationship(back_populates="asset")


class MarketPrice(Base):
    __tablename__ = "market_prices"
    __table_args__ = (
        UniqueConstraint("simulation_run_id", "asset_id", "trade_date", name="uq_market_price_run_asset_date"),
        Index("ix_market_prices_run_date", "simulation_run_id", "trade_date"),
        CheckConstraint("close_price > 0", name="positive_close_price"),
    )

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    simulation_run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("simulation_runs.id", ondelete="CASCADE"), nullable=False
    )
    asset_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("assets.id"), nullable=False)
    trade_date: Mapped[date] = mapped_column(Date, nullable=False)
    day_index: Mapped[int] = mapped_column(nullable=False)
    open_price: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False)
    close_price: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False)
    daily_return: Mapped[Decimal] = mapped_column(Numeric(14, 8), nullable=False)
    regime: Mapped[str] = mapped_column(String(32), nullable=False)
    risk_free_rate: Mapped[Decimal] = mapped_column(Numeric(10, 6), nullable=False)

    asset: Mapped["Asset"] = relationship(back_populates="prices")
