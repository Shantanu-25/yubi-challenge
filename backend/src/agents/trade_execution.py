"""Agent 6: Trade Execution Agent (strictly gated by ComplianceValidation)."""

from typing import Any
from langchain_core.runnables import RunnableConfig
from sqlalchemy.orm import Session

from agents.base import execute_agent_step
from execution.executor import ExecutionEngine
from orchestration.state import APMSState
from schemas.domain import ExecutionResultDTO
from utils.exceptions import APMSError


def _run_trade_execution(
    state: APMSState, db: Session, ctx: dict[str, Any]
) -> dict[str, Any]:
    compliance_results = state.get("compliance_results", [])
    drafts_by_id = {d.proposed_order_id: d for d in state.get("proposed_orders", [])}
    intel = state.get("market_intel")

    engine: ExecutionEngine = ctx.get("execution_engine") or ExecutionEngine()
    slip_bps = state.get("slippage_bps", 5.0)
    comm_bps = state.get("commission_bps", 5.0)

    executions: list[ExecutionResultDTO] = []
    executed_count = 0
    failed_count = 0

    for comp in compliance_results:
        draft = drafts_by_id.get(comp.proposed_order_id)
        if comp.decision != "APPROVED" or comp.validation_id is None:
            continue
        if draft is None:
            continue

        metric = intel.asset_metrics.get(str(draft.asset_id)) if intel else None
        fill_price = metric.close_price if metric else draft.reference_price

        try:
            res = engine.execute_order(
                db,
                proposed_order_id=draft.proposed_order_id,
                compliance_validation_id=comp.validation_id,
                idempotency_key=draft.idempotency_key,
                execution_price=fill_price,
                slippage_bps=slip_bps,
                commission_bps=comm_bps,
                commit=False,
            )
            executions.append(res)
            executed_count += 1
        except APMSError as exc:
            failed_count += 1
            executions.append(
                ExecutionResultDTO(
                    proposed_order_id=draft.proposed_order_id,
                    compliance_validation_id=comp.validation_id,
                    status="FAILED",
                    side=draft.side,
                    symbol=draft.symbol,
                    quantity=draft.quantity,
                    execution_price=fill_price,
                    slippage_cost=draft.estimated_notional * 0,
                    transaction_fee=draft.estimated_notional * 0,
                    net_cash_delta=draft.estimated_notional * 0,
                    error_message=exc.message,
                )
            )

    return {
        "execution_results": executions,
        "_log_summary": {"executed": executed_count, "failed": failed_count},
    }


def trade_execution_node(state: APMSState, config: RunnableConfig) -> dict[str, Any]:
    return execute_agent_step(state, config, "TradeExecutionAgent", _run_trade_execution)
