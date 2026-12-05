"""Client, InvestmentObjective, and ClientProfile ORM models."""

import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, Numeric, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from database.base import Base, JSONType


class InvestmentObjective(Base):
    __tablename__ = "investment_objectives"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str] = mapped_column(String(500), nullable=False)

    profiles: Mapped[list["ClientProfile"]] = relationship(back_populates="objective")


class Client(Base):
    __tablename__ = "clients"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    external_code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="ACTIVE")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )

    profile: Mapped[Optional["ClientProfile"]] = relationship(
        back_populates="client", uselist=False, cascade="all, delete-orphan"
    )
    portfolio: Mapped[Optional["Portfolio"]] = relationship(
        back_populates="client", uselist=False, cascade="all, delete-orphan"
    )


class ClientProfile(Base):
    __tablename__ = "client_profiles"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    client_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("clients.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    objective_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("investment_objectives.id"), nullable=False
    )
    risk_tolerance: Mapped[str] = mapped_column(String(24), nullable=False)
    horizon_years: Mapped[int] = mapped_column(Integer, nullable=False)
    liquidity_need: Mapped[str] = mapped_column(String(24), nullable=False)
    target_allocation: Mapped[dict] = mapped_column(JSONType, nullable=False)
    max_asset_concentration: Mapped[Decimal] = mapped_column(Numeric(10, 6), nullable=False)
    max_portfolio_volatility: Mapped[Decimal] = mapped_column(Numeric(10, 6), nullable=False)
    min_cash_reserve_pct: Mapped[Decimal] = mapped_column(Numeric(10, 6), nullable=False)
    restricted_asset_symbols: Mapped[list] = mapped_column(JSONType, nullable=False, default=list)
    permitted_categories: Mapped[list] = mapped_column(JSONType, nullable=False, default=list)
    investment_restrictions: Mapped[dict] = mapped_column(JSONType, nullable=False, default=dict)
    is_valid: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    validation_notes: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )

    client: Mapped["Client"] = relationship(back_populates="profile")
    objective: Mapped["InvestmentObjective"] = relationship(back_populates="profiles")
