"""Simulation lifecycle control API routes."""

import threading
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from database.session import get_db, get_session_factory
from models.simulation import SimulationRun
from schemas.api import SimCreateRequest, SimStatusResponse
from simulation.runner import SimulationCoordinator

router = APIRouter(prefix="/simulations", tags=["Simulations"])

_sim_lock = threading.Lock()
_active_threads: dict[UUID, threading.Thread] = {}


def _to_status_dto(sim: SimulationRun) -> SimStatusResponse:
    pct = round((sim.current_day_index / sim.total_days) * 100.0, 2) if sim.total_days > 0 else 0.0
    return SimStatusResponse(
        id=sim.id,
        name=sim.name,
        seed=sim.seed,
        status=sim.status,
        start_date=sim.start_date,
        end_date=sim.end_date,
        current_date=sim.current_date,
        current_day_index=sim.current_day_index,
        total_days=sim.total_days,
        progress_pct=pct,
        num_clients=sim.num_clients,
        metrics_summary=sim.metrics_summary or {},
        error_message=sim.error_message,
        created_at=sim.created_at,
        completed_at=sim.completed_at,
    )


def _run_in_background(sim_id: UUID) -> None:
    factory = get_session_factory()
    db = factory()
    try:
        SimulationCoordinator().run_simulation(db, sim_id)
    finally:
        db.close()
        with _sim_lock:
            _active_threads.pop(sim_id, None)


@router.get("", response_model=list[SimStatusResponse])
def list_simulations(db: Session = Depends(get_db)) -> list[SimStatusResponse]:
    sims = db.scalars(select(SimulationRun).order_by(SimulationRun.created_at.desc())).all()
    return [_to_status_dto(s) for s in sims]


@router.post("", response_model=SimStatusResponse, status_code=201)
def create_simulation(
    req: SimCreateRequest,
    db: Session = Depends(get_db),
) -> SimStatusResponse:
    coord = SimulationCoordinator()
    sim = coord.create_simulation(db, req)
    if req.auto_start:
        t = threading.Thread(target=_run_in_background, args=(sim.id,), daemon=True)
        with _sim_lock:
            _active_threads[sim.id] = t
        t.start()
    return _to_status_dto(sim)


@router.post("/{sim_id}/start", response_model=SimStatusResponse, status_code=202)
def start_simulation(
    sim_id: UUID,
    sync: bool = Query(default=False, description="Run synchronously in request if true"),
    db: Session = Depends(get_db),
) -> SimStatusResponse:
    sim = db.get(SimulationRun, sim_id)
    if sim is None:
        raise HTTPException(status_code=404, detail="Simulation not found")
    if sim.status == "RUNNING":
        raise HTTPException(status_code=409, detail="Simulation is already running")

    if sync:
        sim = SimulationCoordinator().run_simulation(db, sim_id)
        return _to_status_dto(sim)

    with _sim_lock:
        if sim_id in _active_threads and _active_threads[sim_id].is_alive():
            raise HTTPException(status_code=409, detail="Simulation thread already active")
        t = threading.Thread(target=_run_in_background, args=(sim_id,), daemon=True)
        _active_threads[sim_id] = t
        t.start()

    sim.status = "RUNNING"
    db.commit()
    return _to_status_dto(sim)


@router.post("/{sim_id}/pause", response_model=SimStatusResponse)
def pause_simulation(sim_id: UUID, db: Session = Depends(get_db)) -> SimStatusResponse:
    try:
        sim = SimulationCoordinator().pause_simulation(db, sim_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return _to_status_dto(sim)


@router.post("/{sim_id}/resume", response_model=SimStatusResponse, status_code=202)
def resume_simulation(sim_id: UUID, db: Session = Depends(get_db)) -> SimStatusResponse:
    return start_simulation(sim_id=sim_id, sync=False, db=db)


@router.post("/{sim_id}/reset", response_model=SimStatusResponse)
def reset_simulation(sim_id: UUID, db: Session = Depends(get_db)) -> SimStatusResponse:
    try:
        sim = SimulationCoordinator().reset_simulation(db, sim_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return _to_status_dto(sim)


@router.get("/{sim_id}/status", response_model=SimStatusResponse)
def get_simulation_status(sim_id: UUID, db: Session = Depends(get_db)) -> SimStatusResponse:
    sim = db.get(SimulationRun, sim_id)
    if sim is None:
        raise HTTPException(status_code=404, detail="Simulation not found")
    return _to_status_dto(sim)
