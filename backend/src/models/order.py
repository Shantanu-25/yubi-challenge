"""ProposedOrder, ComplianceValidation, and ExecutedOrder ORM models."""

import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Optional

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from database.base import Base, JSONType


class ProposedOrder(Base):
    __tablename__ = "proposed_orders"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="positive_order_qty"),
        CheckConstraint("reference_price > 0", name="positive_ref_price"),
        Index("ix_proposed_orders_run_client_date", "simulation_run_id", "client_id", "trade_date"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    simulation_run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("simulation_runs.id", ondelete="CASCADE"), nullable=False
    )
    client_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("clients.id"), nullable=False)
    portfolio_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("portfolios.id"), nullable=False)
    asset_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("assets.id"), nullable=False)
    trade_date: Mapped[date] = mapped_column(Date, nullable=False)
    side: Mapped[str] = mapped_column(String(8), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False)
    reference_price: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False)
    rationale: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="PENDING", index=True)
    idempotency_key: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )

    validations: Mapped[list["ComplianceValidation"]] = relationship(back_populates="proposed_order")
    execution: Mapped[Optional["ExecutedOrder"]] = relationship(
        back_populates="proposed_order", uselist=False
    )


class ComplianceValidation(Base):
    __tablename__ = "compliance_validations"
    __table_args__ = (
        Index("ix_compliance_order_time", "proposed_order_id", "validated_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    proposed_order_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("proposed_orders.id", ondelete="CASCADE"), nullable=False
    )
    policy_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("investment_policies.id"), nullable=False
    )
    policy_version: Mapped[int] = mapped_column(Integer, nullable=False)
    decision: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    checks_detail: Mapped[list] = mapped_column(JSONType, nullable=False, default=list)
    rejection_reasons: Mapped[list] = mapped_column(JSONType, nullable=False, default=list)
    explanation: Mapped[str] = mapped_column(String(1000), nullable=False, default="")
    validated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    proposed_order: Mapped["ProposedOrder"] = relationship(back_populates="validations")
    policy: Mapped["InvestmentPolicy"] = relationship()


class ExecutedOrder(Base):
    __tablename__ = "executed_orders"
    __table_args__ = (
        Index("ix_executed_portfolio_time", "portfolio_id", "executed_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    proposed_order_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("proposed_orders.id"), unique=True, nullable=False
    )
    compliance_validation_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("compliance_validations.id"), unique=True, nullable=False
    )
    simulation_run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("simulation_runs.id", ondelete="CASCADE"), nullable=False
    )
    client_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("clients.id"), nullable=False, index=True)
    portfolio_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("portfolios.id"), nullable=False)
    asset_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("assets.id"), nullable=False)
    trade_date: Mapped[date] = mapped_column(Date, nullable=False)
    side: Mapped[str] = mapped_column(String(8), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False)
    execution_price: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False)
    slippage_cost: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False)
    transaction_fee: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False)
    net_cash_delta: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False)
    policy_version: Mapped[int] = mapped_column(Integer, nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    executed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )

    proposed_order: Mapped["ProposedOrder"] = relationship(back_populates="execution")
    compliance_validation: Mapped["ComplianceValidation"] = relationship()
