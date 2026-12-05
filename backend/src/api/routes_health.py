"""Health check and dashboard overview API routes."""

from datetime import datetime, timezone
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import text
from sqlalchemy.orm import Session

from database.session import get_db
from reporting.service import build_dashboard_summary
from schemas.api import DashboardSummary, HealthResponse

router = APIRouter(tags=["Health & Dashboard"])


@router.get("/health", response_model=HealthResponse)
def health_check(db: Session = Depends(get_db)) -> HealthResponse:
    try:
        db.execute(text("SELECT 1"))
        db_status = "ok"
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Database unavailable: {exc}") from exc

    return HealthResponse(
        status="ok",
        database=db_status,
        timestamp=datetime.now(timezone.utc),
    )


@router.get("/dashboard/summary", response_model=DashboardSummary)
def get_dashboard_summary(
    sim_run_id: Optional[UUID] = None,
    db: Session = Depends(get_db),
) -> DashboardSummary:
    return build_dashboard_summary(db, sim_run_id=sim_run_id)
