"""SimulationRun ORM model."""

import uuid
from datetime import date, datetime, timezone
from typing import Optional

from sqlalchemy import BigInteger, Date, DateTime, Integer, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from database.base import Base, JSONType


class SimulationRun(Base):
    __tablename__ = "simulation_runs"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(120), nullable=False, default="APMS Two-Year Simulation")
    seed: Mapped[int] = mapped_column(BigInteger, nullable=False, default=42)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="PENDING", index=True)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    current_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    current_day_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_days: Mapped[int] = mapped_column(Integer, nullable=False, default=504)
    num_clients: Mapped[int] = mapped_column(Integer, nullable=False, default=50)
    config: Mapped[dict] = mapped_column(JSONType, nullable=False, default=dict)
    metrics_summary: Mapped[dict] = mapped_column(JSONType, nullable=False, default=dict)
    error_message: Mapped[Optional[str]] = mapped_column(String(1000), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
