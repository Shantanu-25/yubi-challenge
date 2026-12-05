"""Shared agent execution wrapper with timing, logging, and fail-safe capture."""

import time
from typing import Any, Callable
from langchain_core.runnables import RunnableConfig
from sqlalchemy.orm import Session

from orchestration.state import APMSState


def get_runtime_context(config: RunnableConfig) -> dict[str, Any]:
    """Extract runtime services (db session, caches, etc.) from LangGraph configurable."""
    return config.get("configurable", {})


def execute_agent_step(
    state: APMSState,
    config: RunnableConfig,
    agent_name: str,
    handler: Callable[[APMSState, Session, dict[str, Any]], dict[str, Any]],
) -> dict[str, Any]:
    """Execute an agent node with timing, status tracking, and fail-closed error capture."""
    ctx = get_runtime_context(config)
    db: Session = ctx["db"]
    statuses = dict(state.get("step_statuses", {}))
    errors = list(state.get("errors", []))
    logs = list(state.get("agent_logs", []))

    t0 = time.perf_counter()
    try:
        updates = handler(state, db, ctx)
        duration_ms = round((time.perf_counter() - t0) * 1000.0, 3)
        statuses[agent_name] = "SUCCESS"
        logs.append(
            {
                "simulation_run_id": state["simulation_run_id"],
                "client_id": state["client_id"],
                "trade_date": state["sim_date"],
                "agent_name": agent_name,
                "status": "SUCCESS",
                "duration_ms": duration_ms,
                "input_summary": {"day_index": state.get("day_index", 0)},
                "output_summary": updates.pop("_log_summary", {}),
                "error_message": None,
            }
        )
        updates["step_statuses"] = statuses
        updates["agent_logs"] = logs
        return updates
    except Exception as exc:
        duration_ms = round((time.perf_counter() - t0) * 1000.0, 3)
        statuses[agent_name] = "FAILED"
        err_msg = f"{type(exc).__name__}: {exc}"
        errors.append({"agent": agent_name, "error": err_msg})
        logs.append(
            {
                "simulation_run_id": state["simulation_run_id"],
                "client_id": state["client_id"],
                "trade_date": state["sim_date"],
                "agent_name": agent_name,
                "status": "FAILED",
                "duration_ms": duration_ms,
                "input_summary": {"day_index": state.get("day_index", 0)},
                "output_summary": {},
                "error_message": err_msg[:1000],
            }
        )
        return {
            "step_statuses": statuses,
            "errors": errors,
            "agent_logs": logs,
            "halt_reason": f"{agent_name} failed: {err_msg}",
        }
