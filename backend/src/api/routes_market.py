"""Asset universe and simulated market data API routes."""

from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from database.session import get_db
from models.asset import Asset, MarketPrice
from reporting.service import get_latest_simulation
from schemas.api import AssetResponse, MarketPricePoint

router = APIRouter(tags=["Assets & Market"])


@router.get("/assets", response_model=list[AssetResponse])
def list_assets(db: Session = Depends(get_db)) -> list[AssetResponse]:
    assets = db.scalars(select(Asset).order_by(Asset.category, Asset.symbol)).all()
    return [
        AssetResponse(
            id=a.id,
            symbol=a.symbol,
            name=a.name,
            category=a.category,
            risk_class=a.risk_class,
            liquidity_tier=a.liquidity_tier,
            expected_annual_return=float(a.expected_annual_return),
            annual_volatility=float(a.annual_volatility),
            base_price=a.base_price,
            allow_fractional=a.allow_fractional,
            is_active=a.is_active,
        )
        for a in assets
    ]


@router.get("/market/prices", response_model=list[MarketPricePoint])
def get_market_prices(
    sim_run_id: Optional[UUID] = None,
    symbol: Optional[str] = None,
    limit: int = Query(default=1000, ge=1, le=20000),
    db: Session = Depends(get_db),
) -> list[MarketPricePoint]:
    sim = get_latest_simulation(db, sim_run_id)
    if sim is None:
        return []

    stmt = (
        select(MarketPrice, Asset)
        .join(Asset, MarketPrice.asset_id == Asset.id)
        .where(MarketPrice.simulation_run_id == sim.id)
    )
    if symbol:
        stmt = stmt.where(Asset.symbol == symbol.upper())
    stmt = stmt.order_by(MarketPrice.day_index, Asset.symbol).limit(limit)

    rows = db.execute(stmt).all()
    return [
        MarketPricePoint(
            trade_date=mp.trade_date,
            day_index=mp.day_index,
            symbol=asset.symbol,
            category=asset.category,
            open_price=mp.open_price,
            close_price=mp.close_price,
            daily_return=round(float(mp.daily_return) * 100.0, 4),
            regime=mp.regime,
            risk_free_rate=float(mp.risk_free_rate),
        )
        for mp, asset in rows
    ]
