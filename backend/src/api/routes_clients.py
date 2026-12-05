"""Client, portfolio holdings, and performance API routes."""

from datetime import date
from decimal import Decimal
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from database.session import get_db
from models.asset import Asset, MarketPrice
from models.client import Client, ClientProfile, InvestmentObjective
from models.portfolio import Portfolio, PortfolioHolding, PortfolioSnapshot
from reporting.service import get_latest_simulation
from schemas.api import (
    ClientDetailResponse,
    ClientSummary,
    HoldingItem,
    PortfolioHoldingsResponse,
    PortfolioPerformanceResponse,
    SnapshotPoint,
)
from utils.decimal_math import ZERO, q2

router = APIRouter(tags=["Clients & Portfolios"])


def _build_client_summary(db: Session, client: Client, sim_id: Optional[UUID]) -> ClientSummary:
    profile = db.scalar(select(ClientProfile).where(ClientProfile.client_id == client.id))
    portfolio = db.scalar(select(Portfolio).where(Portfolio.client_id == client.id))
    obj = db.get(InvestmentObjective, profile.objective_id) if profile else None

    snap = None
    if portfolio is not None:
        q = select(PortfolioSnapshot).where(PortfolioSnapshot.portfolio_id == portfolio.id)
        if sim_id is not None:
            q = q.where(PortfolioSnapshot.simulation_run_id == sim_id)
        snap = db.scalar(q.order_by(PortfolioSnapshot.day_index.desc()))

    init_cap = q2(portfolio.initial_capital) if portfolio else ZERO
    nav = q2(portfolio.total_value) if portfolio else ZERO
    cash = q2(portfolio.cash_balance) if portfolio else ZERO
    cum_ret = (
        float(snap.cumulative_return) * 100.0
        if snap is not None
        else (((float(nav) / float(init_cap)) - 1.0) * 100.0 if init_cap > ZERO else 0.0)
    )

    return ClientSummary(
        id=client.id,
        external_code=client.external_code,
        name=client.name,
        status=client.status,
        risk_tolerance=profile.risk_tolerance if profile else "UNKNOWN",
        objective_code=obj.code if obj else "UNKNOWN",
        horizon_years=profile.horizon_years if profile else 0,
        initial_capital=init_cap,
        portfolio_value=nav,
        cash_balance=cash,
        cumulative_return_pct=round(cum_ret, 2),
        volatility_annualized=round(float(snap.volatility_annualized) * 100.0, 2)
        if snap and snap.volatility_annualized is not None
        else None,
        sharpe_ratio=round(float(snap.sharpe_ratio), 3)
        if snap and snap.sharpe_ratio is not None
        else None,
        max_drawdown=round(float(snap.max_drawdown) * 100.0, 2) if snap else 0.0,
        max_drift=round(float(snap.max_drift) * 100.0, 2) if snap else 0.0,
        allocation=dict(snap.allocation_json) if snap else {"CASH": 1.0},
    )


@router.get("/clients", response_model=list[ClientSummary])
def list_clients(
    risk_tolerance: Optional[str] = None,
    sim_run_id: Optional[UUID] = None,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> list[ClientSummary]:
    sim = get_latest_simulation(db, sim_run_id)
    sim_id = sim.id if sim else None

    stmt = select(Client).order_by(Client.external_code)
    if risk_tolerance:
        stmt = stmt.join(ClientProfile).where(ClientProfile.risk_tolerance == risk_tolerance.upper())
    clients = db.scalars(stmt.offset(offset).limit(limit)).all()
    return [_build_client_summary(db, c, sim_id) for c in clients]


@router.get("/clients/{client_id}", response_model=ClientDetailResponse)
def get_client_detail(
    client_id: UUID,
    sim_run_id: Optional[UUID] = None,
    db: Session = Depends(get_db),
) -> ClientDetailResponse:
    client = db.get(Client, client_id)
    if client is None:
        raise HTTPException(status_code=404, detail="Client not found")
    profile = db.scalar(select(ClientProfile).where(ClientProfile.client_id == client_id))
    sim = get_latest_simulation(db, sim_run_id)
    sim_id = sim.id if sim else None
    summary = _build_client_summary(db, client, sim_id)
    holdings = get_portfolio_holdings(client_id=client_id, sim_run_id=sim_id, db=db)

    profile_dict = {
        "risk_tolerance": profile.risk_tolerance if profile else None,
        "horizon_years": profile.horizon_years if profile else None,
        "liquidity_need": profile.liquidity_need if profile else None,
        "target_allocation": profile.target_allocation if profile else {},
        "max_asset_concentration": float(profile.max_asset_concentration) if profile else None,
        "max_portfolio_volatility": float(profile.max_portfolio_volatility) if profile else None,
        "min_cash_reserve_pct": float(profile.min_cash_reserve_pct) if profile else None,
        "restricted_asset_symbols": profile.restricted_asset_symbols if profile else [],
        "permitted_categories": profile.permitted_categories if profile else [],
        "is_valid": profile.is_valid if profile else False,
    }
    return ClientDetailResponse(summary=summary, profile=profile_dict, holdings=holdings)


@router.get("/portfolios/{client_id}/holdings", response_model=PortfolioHoldingsResponse)
def get_portfolio_holdings(
    client_id: UUID,
    sim_run_id: Optional[UUID] = None,
    as_of_date: Optional[date] = None,
    db: Session = Depends(get_db),
) -> PortfolioHoldingsResponse:
    portfolio = db.scalar(select(Portfolio).where(Portfolio.client_id == client_id))
    profile = db.scalar(select(ClientProfile).where(ClientProfile.client_id == client_id))
    if portfolio is None or profile is None:
        raise HTTPException(status_code=404, detail="Portfolio not found")

    sim = get_latest_simulation(db, sim_run_id or portfolio.simulation_run_id)
    target_date = as_of_date or (sim.current_date if sim else None)

    price_by_asset: dict[UUID, Decimal] = {}
    if sim is not None and target_date is not None:
        bars = db.scalars(
            select(MarketPrice).where(
                MarketPrice.simulation_run_id == sim.id,
                MarketPrice.trade_date == target_date,
            )
        ).all()
        price_by_asset = {b.asset_id: b.close_price for b in bars}

    holdings_rows = db.scalars(
        select(PortfolioHolding).where(PortfolioHolding.portfolio_id == portfolio.id)
    ).all()
    items: list[HoldingItem] = []
    cat_totals: dict[str, float] = {}
    invested = ZERO

    for h in holdings_rows:
        if h.quantity <= ZERO:
            continue
        asset = db.get(Asset, h.asset_id)
        if asset is None:
            continue
        px = price_by_asset.get(asset.id, h.avg_cost_basis or asset.base_price)
        val = q2(h.quantity * px)
        invested = q2(invested + val)
        cat_totals[asset.category] = cat_totals.get(asset.category, 0.0) + float(val)
        items.append(
            HoldingItem(
                asset_id=asset.id,
                symbol=asset.symbol,
                name=asset.name,
                category=asset.category,
                quantity=h.quantity,
                avg_cost_basis=q2(h.avg_cost_basis),
                market_price=q2(px),
                market_value=val,
                weight_pct=0.0,
            )
        )

    total_val = q2(portfolio.cash_balance + invested)
    total_f = float(total_val) if total_val > ZERO else 1.0
    for item in items:
        item.weight_pct = round((float(item.market_value) / total_f) * 100.0, 2)

    cur_alloc = {k: round(v / total_f, 4) for k, v in cat_totals.items()}
    cash_w = float(portfolio.cash_balance) / total_f
    cur_alloc["CASH"] = round(cash_w, 4)
    tgt_alloc = {k: float(v) for k, v in (profile.target_allocation or {}).items()}
    all_cats = set(cur_alloc.keys()) | set(tgt_alloc.keys())
    max_drift = max((abs(cur_alloc.get(c, 0.0) - tgt_alloc.get(c, 0.0)) for c in all_cats), default=0.0)

    return PortfolioHoldingsResponse(
        client_id=client_id,
        portfolio_id=portfolio.id,
        as_of_date=target_date,
        total_value=total_val,
        cash_balance=q2(portfolio.cash_balance),
        cash_weight_pct=round(cash_w * 100.0, 2),
        target_allocation=tgt_alloc,
        current_allocation=cur_alloc,
        max_drift_pct=round(max_drift * 100.0, 2),
        holdings=sorted(items, key=lambda x: x.market_value, reverse=True),
    )


@router.get("/portfolios/{client_id}/performance", response_model=PortfolioPerformanceResponse)
def get_portfolio_performance(
    client_id: UUID,
    sim_run_id: Optional[UUID] = None,
    from_date: Optional[date] = None,
    to_date: Optional[date] = None,
    db: Session = Depends(get_db),
) -> PortfolioPerformanceResponse:
    portfolio = db.scalar(select(Portfolio).where(Portfolio.client_id == client_id))
    if portfolio is None:
        raise HTTPException(status_code=404, detail="Portfolio not found")

    sim = get_latest_simulation(db, sim_run_id or portfolio.simulation_run_id)
    stmt = select(PortfolioSnapshot).where(PortfolioSnapshot.portfolio_id == portfolio.id)
    if sim is not None:
        stmt = stmt.where(PortfolioSnapshot.simulation_run_id == sim.id)
    if from_date is not None:
        stmt = stmt.where(PortfolioSnapshot.snapshot_date >= from_date)
    if to_date is not None:
        stmt = stmt.where(PortfolioSnapshot.snapshot_date <= to_date)
    snaps = db.scalars(stmt.order_by(PortfolioSnapshot.day_index)).all()

    points = [
        SnapshotPoint(
            snapshot_date=s.snapshot_date,
            day_index=s.day_index,
            total_value=q2(s.total_value),
            cash_balance=q2(s.cash_balance),
            invested_value=q2(s.invested_value),
            daily_return=round(float(s.daily_return) * 100.0, 4),
            cumulative_return=round(float(s.cumulative_return) * 100.0, 4),
            volatility_annualized=round(float(s.volatility_annualized) * 100.0, 2)
            if s.volatility_annualized is not None
            else None,
            sharpe_ratio=round(float(s.sharpe_ratio), 3) if s.sharpe_ratio is not None else None,
            max_drawdown=round(float(s.max_drawdown) * 100.0, 2),
            max_drift=round(float(s.max_drift) * 100.0, 2),
        )
        for s in snaps
    ]
    return PortfolioPerformanceResponse(
        client_id=client_id,
        portfolio_id=portfolio.id,
        snapshots=points,
    )
