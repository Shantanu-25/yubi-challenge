"""LangGraph central orchestration StateGraph for APMS."""

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from agents import (
    client_profiling_node,
    compliance_validation_node,
    market_intelligence_node,
    monitoring_reporting_node,
    portfolio_strategy_node,
    risk_management_node,
    trade_execution_node,
)
from orchestration.state import APMSState


def _route_after_profiling(state: APMSState) -> str:
    if state.get("halt_reason"):
        return "monitoring_reporting"
    c = state.get("client_constraints")
    if c is not None and c.profile_valid:
        return "market_intelligence"
    return "monitoring_reporting"


def _route_after_market(state: APMSState) -> str:
    if state.get("halt_reason"):
        return "monitoring_reporting"
    intel = state.get("market_intel")
    if intel is not None and intel.data_quality == "OK":
        return "portfolio_strategy"
    return "monitoring_reporting"


def _route_after_strategy(state: APMSState) -> str:
    if state.get("halt_reason"):
        return "monitoring_reporting"
    if state.get("proposed_orders"):
        return "risk_management"
    return "monitoring_reporting"


def _route_after_risk(state: APMSState) -> str:
    if state.get("halt_reason"):
        return "monitoring_reporting"
    risk = state.get("risk_assessment")
    if risk is not None and risk.approved:
        return "compliance_validation"
    return "monitoring_reporting"


def _route_after_compliance(state: APMSState) -> str:
    if state.get("halt_reason"):
        return "monitoring_reporting"
    results = state.get("compliance_results", [])
    if any(r.decision == "APPROVED" and r.validation_id is not None for r in results):
        return "trade_execution"
    return "monitoring_reporting"


def build_apms_graph(*, with_checkpointer: bool = False):
    """Build and compile the fail-closed 7-agent LangGraph workflow."""
    graph = StateGraph(APMSState)

    graph.add_node("client_profiling", client_profiling_node)
    graph.add_node("market_intelligence", market_intelligence_node)
    graph.add_node("portfolio_strategy", portfolio_strategy_node)
    graph.add_node("risk_management", risk_management_node)
    graph.add_node("compliance_validation", compliance_validation_node)
    graph.add_node("trade_execution", trade_execution_node)
    graph.add_node("monitoring_reporting", monitoring_reporting_node)

    graph.add_edge(START, "client_profiling")
    graph.add_conditional_edges(
        "client_profiling",
        _route_after_profiling,
        {
            "market_intelligence": "market_intelligence",
            "monitoring_reporting": "monitoring_reporting",
        },
    )
    graph.add_conditional_edges(
        "market_intelligence",
        _route_after_market,
        {
            "portfolio_strategy": "portfolio_strategy",
            "monitoring_reporting": "monitoring_reporting",
        },
    )
    graph.add_conditional_edges(
        "portfolio_strategy",
        _route_after_strategy,
        {
            "risk_management": "risk_management",
            "monitoring_reporting": "monitoring_reporting",
        },
    )
    graph.add_conditional_edges(
        "risk_management",
        _route_after_risk,
        {
            "compliance_validation": "compliance_validation",
            "monitoring_reporting": "monitoring_reporting",
        },
    )
    graph.add_conditional_edges(
        "compliance_validation",
        _route_after_compliance,
        {
            "trade_execution": "trade_execution",
            "monitoring_reporting": "monitoring_reporting",
        },
    )
    graph.add_edge("trade_execution", "monitoring_reporting")
    graph.add_edge("monitoring_reporting", END)

    checkpointer = MemorySaver() if with_checkpointer else None
    return graph.compile(checkpointer=checkpointer)
