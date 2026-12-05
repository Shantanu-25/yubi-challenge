"""Two-year portfolio simulation execution coordinator."""

from datetime import date, datetime, timezone
from decimal import Decimal
import time
from typing import Optional
from uuid import UUID

from sqlalchemy import insert, select
from sqlalchemy.orm import Session

from agents.client_profiling import _run_client_profiling
from market.simulator import MarketSimulator, generate_trading_calendar
from models.asset import Asset, MarketPrice
from models.audit import AgentExecutionLog
from models.client import Client
from models.order import ComplianceValidation, ExecutedOrder, ProposedOrder
from models.portfolio import Portfolio
from orchestration.graph import build_apms_graph
from orchestration.state import APMSState
from schemas.api import SimCreateRequest
from schemas.domain import AssetMarketMetricDTO, ClientConstraintsDTO, MarketIntelDTO
from models.simulation import SimulationRun
from services.audit import record_audit_event
from simulation.seeder import seed_clients, seed_reference_data


class SimulationCoordinator:
    """Coordinates market generation, 50-client LangGraph cycles, and persistence."""

    def __init__(self) -> None:
        self.graph = build_apms_graph(with_checkpointer=False)

    def create_simulation(self, db: Session, req: SimCreateRequest) -> SimulationRun:
        assets_map, _ = seed_reference_data(db)
        start_dt = date(2024, 1, 2)
        calendar = generate_trading_calendar(start_dt, req.total_days)
        end_dt = calendar[-1]

        sim_run = SimulationRun(
            name=req.name,
            seed=req.seed,
            status="PENDING",
            start_date=start_dt,
            end_date=end_dt,
            current_date=None,
            current_day_index=0,
            total_days=req.total_days,
            num_clients=req.num_clients,
            config={
                "drift_threshold": req.drift_threshold,
                "slippage_bps": req.slippage_bps,
                "commission_bps": req.commission_bps,
            },
        )
        db.add(sim_run)
        db.flush()

        seed_clients(
            db,
            simulation_run_id=sim_run.id,
            num_clients=req.num_clients,
            seed=req.seed,
        )

        # Generate full seeded market price path up front (reproducible, non-hardcoded)
        market_sim = MarketSimulator(seed=req.seed)
        all_days = market_sim.generate_series(start_date=start_dt, total_days=req.total_days)

        price_dicts: list[dict] = []
        for day_bars in all_days:
            for bar in day_bars:
                asset = assets_map[bar.symbol]
                price_dicts.append(
                    {
                        "simulation_run_id": sim_run.id,
                        "asset_id": asset.id,
                        "trade_date": bar.trade_date,
                        "day_index": bar.day_index,
                        "open_price": bar.open_price,
                        "close_price": bar.close_price,
                        "daily_return": bar.daily_return,
                        "regime": bar.regime,
                        "risk_free_rate": bar.risk_free_rate,
                    }
                )
        db.execute(insert(MarketPrice), price_dicts)

        record_audit_event(
            db,
            simulation_run_id=sim_run.id,
            client_id=None,
            entity_type="SimulationRun",
            entity_id=str(sim_run.id),
            action="SIMULATION_CREATED",
            actor="SimulationCoordinator",
            details={"seed": req.seed, "total_days": req.total_days, "num_clients": req.num_clients},
        )
        db.commit()
        return sim_run

    def run_simulation(
        self,
        db: Session,
        sim_run_id: UUID,
        *,
        max_days_to_run: Optional[int] = None,
    ) -> SimulationRun:
        t_start = time.perf_counter()
        sim_run = db.get(SimulationRun, sim_run_id)
        if sim_run is None:
            raise ValueError(f"SimulationRun {sim_run_id} not found")

        if sim_run.status == "COMPLETED":
            return sim_run

        sim_run.status = "RUNNING"
        sim_run.error_message = None
        db.commit()

        # Preload static reference data for speed & determinism
        assets = db.scalars(select(Asset).where(Asset.is_active.is_(True))).all()
        assets_by_id = {a.id: a for a in assets}

        portfolios = db.scalars(
            select(Portfolio).where(Portfolio.simulation_run_id == sim_run_id).order_by(Portfolio.id)
        ).all()
        if not portfolios:
            portfolios = db.scalars(select(Portfolio).order_by(Portfolio.id)).all()

        # Load all market prices for this simulation grouped by day_index
        all_prices = db.scalars(
            select(MarketPrice)
            .where(MarketPrice.simulation_run_id == sim_run_id)
            .order_by(MarketPrice.day_index, MarketPrice.asset_id)
        ).all()
        prices_by_day: dict[int, list[MarketPrice]] = {}
        for p in all_prices:
            prices_by_day.setdefault(p.day_index, []).append(p)

        # Shared context dictionaries across days for rolling metrics
        asset_return_history: dict[UUID, list[float]] = {a.id: [] for a in assets}
        client_nav_history: dict[UUID, list[float]] = {}
        client_return_history: dict[UUID, list[float]] = {}
        client_drawdowns: dict[UUID, float] = {}

        # Precompute validated ClientConstraints cache via ClientProfiling logic
        client_constraints_cache: dict[UUID, ClientConstraintsDTO] = {}
        for port in portfolios:
            tmp_state: APMSState = {"client_id": port.client_id, "portfolio_id": port.id}
            prof_res = _run_client_profiling(tmp_state, db, {})
            client_constraints_cache[port.client_id] = prof_res["client_constraints"]

        # Pre-seed return history up to current_day_index if resuming
        start_idx = sim_run.current_day_index
        for prev_day in range(start_idx):
            for bar in prices_by_day.get(prev_day, []):
                asset_return_history.setdefault(bar.asset_id, []).append(float(bar.daily_return))

        end_idx = sim_run.total_days
        if max_days_to_run is not None:
            end_idx = min(end_idx, start_idx + max_days_to_run)

        cfg = sim_run.config or {}
        drift_threshold = float(cfg.get("drift_threshold", 0.05))
        slippage_bps = float(cfg.get("slippage_bps", 5.0))
        commission_bps = float(cfg.get("commission_bps", 5.0))

        try:
            for day_idx in range(start_idx, end_idx):
                # Check external pause signal
                db.refresh(sim_run)
                if sim_run.status == "PAUSED":
                    return sim_run

                day_bars = prices_by_day.get(day_idx, [])
                if not day_bars:
                    raise RuntimeError(f"Missing market bars for day_index={day_idx}")

                trade_date = day_bars[0].trade_date
                regime = day_bars[0].regime
                rf = float(day_bars[0].risk_free_rate)

                # Update return history and build shared daily MarketIntelDTO
                asset_metrics: dict[str, AssetMarketMetricDTO] = {}
                abnormal: list[str] = []
                for bar in day_bars:
                    asset = assets_by_id.get(bar.asset_id)
                    if asset is None:
                        continue
                    hist = asset_return_history.setdefault(asset.id, [])
                    hist.append(float(bar.daily_return))
                    if len(hist) >= 20:
                        recent = hist[-20:]
                        r20 = sum(recent)
                        mean_r = r20 / 20.0
                        var = sum((r - mean_r) ** 2 for r in recent) / 19.0
                        rvol = (max(0.0, var) * 252.0) ** 0.5
                    else:
                        r20 = float(bar.daily_return)
                        rvol = float(asset.annual_volatility)

                    if abs(float(bar.daily_return)) >= 0.035:
                        abnormal.append(f"{asset.symbol} {float(bar.daily_return):.2%}")

                    asset_metrics[str(asset.id)] = AssetMarketMetricDTO(
                        asset_id=asset.id,
                        symbol=asset.symbol,
                        name=asset.name,
                        category=asset.category,
                        risk_class=asset.risk_class,
                        liquidity_tier=asset.liquidity_tier,
                        allow_fractional=asset.allow_fractional,
                        is_active=asset.is_active,
                        trade_date=bar.trade_date,
                        close_price=Decimal(bar.close_price),
                        daily_return=Decimal(bar.daily_return),
                        rolling_return_20d=r20,
                        rolling_vol_annualized=rvol,
                        expected_annual_return=float(asset.expected_annual_return),
                        annual_volatility=float(asset.annual_volatility),
                    )

                market_intel = MarketIntelDTO(
                    simulation_run_id=sim_run_id,
                    trade_date=trade_date,
                    day_index=day_idx,
                    data_quality="OK",
                    regime=regime,
                    risk_free_rate=rf,
                    asset_metrics=asset_metrics,
                    abnormal_conditions=abnormal,
                    quality_issues=[],
                )

                # Rebalance checks run on day 0 (initial allocation) and every 5 trading days
                # (plus daily monitoring & drift checks on every single day).
                is_rebalance_day = (day_idx == 0) or (day_idx % 5 == 0)

                runtime_ctx = {
                    "db": db,
                    "client_constraints_cache": client_constraints_cache,
                    "market_intel": market_intel,
                    "asset_return_history": asset_return_history,
                    "client_nav_history": client_nav_history,
                    "client_return_history": client_return_history,
                    "client_drawdowns": client_drawdowns,
                }

                day_agent_logs: list[dict] = []
                for port in portfolios:
                    init_state: APMSState = {
                        "simulation_run_id": sim_run_id,
                        "sim_date": trade_date,
                        "day_index": day_idx,
                        "client_id": port.client_id,
                        "portfolio_id": port.id,
                        "drift_threshold": drift_threshold,
                        "slippage_bps": slippage_bps,
                        "commission_bps": commission_bps,
                        "is_rebalance_check_day": is_rebalance_day,
                        "market_intel": market_intel,
                        "proposed_orders": [],
                        "compliance_results": [],
                        "execution_results": [],
                        "monitoring_alerts": [],
                        "step_statuses": {},
                        "errors": [],
                        "agent_logs": [],
                    }
                    final_state = self.graph.invoke(
                        init_state, config={"configurable": runtime_ctx}
                    )
                    day_agent_logs.extend(final_state.get("agent_logs", []))

                if day_agent_logs:
                    db.execute(insert(AgentExecutionLog), day_agent_logs)

                sim_run.current_date = trade_date
                sim_run.current_day_index = day_idx + 1
                db.commit()

            if sim_run.current_day_index >= sim_run.total_days:
                elapsed = round(time.perf_counter() - t_start, 3)
                sim_run.status = "COMPLETED"
                sim_run.completed_at = datetime.now(timezone.utc)
                sim_run.metrics_summary = {
                    "runtime_seconds": elapsed,
                    "total_proposed": db.query(ProposedOrder).filter_by(simulation_run_id=sim_run_id).count(),
                    "total_executed": db.query(ExecutedOrder).filter_by(simulation_run_id=sim_run_id).count(),
                    "total_rejected": db.query(ComplianceValidation)
                    .join(ProposedOrder)
                    .filter(
                        ProposedOrder.simulation_run_id == sim_run_id,
                        ComplianceValidation.decision == "REJECTED",
                    )
                    .count(),
                }
                record_audit_event(
                    db,
                    simulation_run_id=sim_run_id,
                    client_id=None,
                    entity_type="SimulationRun",
                    entity_id=str(sim_run_id),
                    action="SIMULATION_COMPLETED",
                    actor="SimulationCoordinator",
                    details=sim_run.metrics_summary,
                )
                db.commit()
            return sim_run

        except Exception as exc:
            db.rollback()
            sim_run = db.get(SimulationRun, sim_run_id)
            if sim_run is not None:
                sim_run.status = "FAILED"
                sim_run.error_message = f"{type(exc).__name__}: {exc}"[:1000]
                db.commit()
            raise

    def pause_simulation(self, db: Session, sim_run_id: UUID) -> SimulationRun:
        sim_run = db.get(SimulationRun, sim_run_id)
        if sim_run is None:
            raise ValueError("Simulation not found")
        if sim_run.status == "RUNNING":
            sim_run.status = "PAUSED"
            db.commit()
        return sim_run

    def reset_simulation(self, db: Session, sim_run_id: UUID) -> SimulationRun:
        sim_run = db.get(SimulationRun, sim_run_id)
        if sim_run is None:
            raise ValueError("Simulation not found")
        req = SimCreateRequest(
            name=sim_run.name,
            seed=sim_run.seed,
            total_days=sim_run.total_days,
            num_clients=sim_run.num_clients,
            drift_threshold=float((sim_run.config or {}).get("drift_threshold", 0.05)),
            slippage_bps=float((sim_run.config or {}).get("slippage_bps", 5.0)),
            commission_bps=float((sim_run.config or {}).get("commission_bps", 5.0)),
        )
        return self.create_simulation(db, req)
