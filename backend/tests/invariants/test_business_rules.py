"""Invariant tests for state-machine transitions and multi-order business rules."""

from datetime import date
from decimal import Decimal
from uuid import uuid4

from compliance.engine import ComplianceEngine
from execution.executor import ExecutionEngine
from models.order import ComplianceValidation, ExecutedOrder, ProposedOrder
from orchestration.graph import build_apms_graph
from utils.decimal_math import q8


def test_sequential_batch_orders_preserve_cash_reserve_invariant(db_session, sample_account_factory, order_factory):
    """Two sequential BUYs in one LangGraph cycle must not collectively breach cash reserve."""
    sim, client, profile, portfolio, intel = sample_account_factory(
        initial_capital=Decimal("100000"),
        max_concentration=Decimal("0.60"),
        min_cash_reserve_pct=Decimal("0.20"),  # $20,000 minimum cash reserve
    )
    # Order 1: $50,000 GB_SHORT -> leaves $50,000 cash (valid)
    # Order 2: $40,000 GB_10Y -> together would leave ~$10,000 (< $20,000 reserve -> MUST reject!)
    o1 = order_factory(sim_id=sim.id, client_id=client.id, portfolio_id=portfolio.id, symbol="GB_SHORT", quantity=Decimal("500"))
    o2 = order_factory(sim_id=sim.id, client_id=client.id, portfolio_id=portfolio.id, symbol="GB_10Y", quantity=Decimal("400"))

    # Run ComplianceAgent directly with both drafts
    from agents.compliance_agent import _run_compliance_agent
    from schemas.domain import ProposedOrderDraftDTO, RiskAssessmentDTO

    drafts = [
        ProposedOrderDraftDTO(
            proposed_order_id=o.id,
            client_id=o.client_id,
            portfolio_id=o.portfolio_id,
            asset_id=o.asset_id,
            symbol="GB_SHORT" if idx == 0 else "GB_10Y",
            trade_date=o.trade_date,
            side=o.side,
            quantity=o.quantity,
            reference_price=o.reference_price,
            estimated_notional=q8(o.quantity * o.reference_price),
            rationale="batch test",
            idempotency_key=o.idempotency_key,
        )
        for idx, o in enumerate([o1, o2])
    ]
    state = {
        "portfolio_id": portfolio.id,
        "proposed_orders": drafts,
        "market_intel": intel,
        "risk_assessment": RiskAssessmentDTO(
            approved=True,
            current_volatility=0.0,
            projected_volatility=0.05,
            current_hhi=0.0,
            projected_hhi=0.3,
            max_single_weight_projected=0.5,
            current_drawdown=0.0,
        ),
        "slippage_bps": 5.0,
        "commission_bps": 5.0,
    }
    res = _run_compliance_agent(state, db_session, {})
    decisions = {r.proposed_order_id: r.decision for r in res["compliance_results"]}
    assert decisions[o1.id] == "APPROVED"
    assert decisions[o2.id] == "REJECTED"


def test_order_lifecycle_state_transitions(db_session, sample_account_factory):
    """Valid transitions: PENDING -> COMPLIANCE_APPROVED -> EXECUTED, or -> RISK_REJECTED."""
    sim, client, _, portfolio, intel = sample_account_factory(
        risk_tolerance="CONSERVATIVE",
        target_allocation={"GOV_BOND": 0.60, "MONEY_MARKET": 0.30, "CASH": 0.10},
        permitted_categories=["GOV_BOND", "MONEY_MARKET"],
        max_volatility=Decimal("0.15"),
    )
    graph = build_apms_graph()
    graph.invoke(
        {
            "simulation_run_id": sim.id,
            "sim_date": date(2024, 1, 2),
            "day_index": 0,
            "client_id": client.id,
            "portfolio_id": portfolio.id,
            "market_intel": intel,
            "is_rebalance_check_day": True,
        },
        config={"configurable": {"db": db_session}},
    )
    db_session.commit()

    orders = db_session.query(ProposedOrder).filter_by(simulation_run_id=sim.id).all()
    assert len(orders) > 0
    for o in orders:
        assert o.status == "EXECUTED"
        val = db_session.query(ComplianceValidation).filter_by(proposed_order_id=o.id).one()
        assert val.decision == "APPROVED"
        ex = db_session.query(ExecutedOrder).filter_by(proposed_order_id=o.id).one()
        assert ex.compliance_validation_id == val.id
