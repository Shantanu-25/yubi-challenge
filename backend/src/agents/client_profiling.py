"""Agent 1: Client Profiling Agent."""

from decimal import Decimal
from typing import Any
from langchain_core.runnables import RunnableConfig
from sqlalchemy import select
from sqlalchemy.orm import Session

from agents.base import execute_agent_step
from models.client import Client, ClientProfile, InvestmentObjective
from models.portfolio import Portfolio
from orchestration.state import APMSState
from schemas.domain import ClientConstraintsDTO


def _run_client_profiling(
    state: APMSState, db: Session, ctx: dict[str, Any]
) -> dict[str, Any]:
    # Allow preloaded cache in ctx for high-throughput simulation runs
    cached_constraints: dict | None = ctx.get("client_constraints_cache")
    if cached_constraints and state["client_id"] in cached_constraints:
        c: ClientConstraintsDTO = cached_constraints[state["client_id"]]
        return {
            "client_constraints": c,
            "halt_reason": None if c.profile_valid else "; ".join(c.contradictions),
            "_log_summary": {"profile_valid": c.profile_valid, "risk_tolerance": c.risk_tolerance},
        }

    client = db.get(Client, state["client_id"])
    profile = db.scalar(
        select(ClientProfile).where(ClientProfile.client_id == state["client_id"])
    )
    portfolio = db.get(Portfolio, state["portfolio_id"])

    contradictions: list[str] = []
    if client is None or client.status != "ACTIVE":
        contradictions.append("Client missing or inactive")
    if profile is None:
        contradictions.append("Client profile missing")
    if portfolio is None or (client is not None and portfolio.client_id != client.id):
        contradictions.append("Portfolio missing or mismatched")

    obj_code = "BALANCED"
    target_alloc: dict[str, Decimal] = {}
    if profile is not None:
        obj = db.get(InvestmentObjective, profile.objective_id)
        obj_code = obj.code if obj else "UNKNOWN"
        target_alloc = {k: Decimal(str(v)) for k, v in (profile.target_allocation or {}).items()}
        alloc_sum = sum(target_alloc.values(), Decimal("0"))
        if abs(alloc_sum - Decimal("1")) > Decimal("0.02"):
            contradictions.append(f"Target allocation sums to {alloc_sum}, expected 1.0")
        if profile.horizon_years <= 0:
            contradictions.append("Investment horizon must be positive")
        if profile.max_asset_concentration <= Decimal("0") or profile.max_asset_concentration > Decimal("1"):
            contradictions.append("Invalid max_asset_concentration")
        if profile.max_portfolio_volatility <= Decimal("0"):
            contradictions.append("Invalid max_portfolio_volatility")
        if not profile.is_valid:
            contradictions.append(profile.validation_notes or "Profile marked invalid")

    is_valid = len(contradictions) == 0
    dto = ClientConstraintsDTO(
        client_id=state["client_id"],
        portfolio_id=state["portfolio_id"],
        external_code=client.external_code if client else "UNKNOWN",
        client_status=client.status if client else "MISSING",
        profile_valid=is_valid,
        risk_tolerance=profile.risk_tolerance if profile else "CONSERVATIVE",
        objective_code=obj_code,
        horizon_years=profile.horizon_years if profile else 0,
        liquidity_need=profile.liquidity_need if profile else "HIGH",
        target_allocation=target_alloc,
        max_asset_concentration=profile.max_asset_concentration if profile else Decimal("0"),
        max_portfolio_volatility=profile.max_portfolio_volatility if profile else Decimal("0"),
        min_cash_reserve_pct=profile.min_cash_reserve_pct if profile else Decimal("1"),
        restricted_asset_symbols=list(profile.restricted_asset_symbols or []) if profile else [],
        permitted_categories=list(profile.permitted_categories or []) if profile else [],
        contradictions=contradictions,
    )

    return {
        "client_constraints": dto,
        "halt_reason": None if is_valid else "; ".join(contradictions),
        "_log_summary": {"profile_valid": is_valid, "risk_tolerance": dto.risk_tolerance},
    }


def client_profiling_node(state: APMSState, config: RunnableConfig) -> dict[str, Any]:
    return execute_agent_step(state, config, "ClientProfilingAgent", _run_client_profiling)
