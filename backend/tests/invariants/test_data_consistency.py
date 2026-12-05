"""Invariant tests for referential integrity, rollback atomicity, and accounting consistency."""

from decimal import Decimal

import pytest
from sqlalchemy import select

from compliance.engine import ComplianceEngine
from execution.executor import ExecutionEngine
from models.audit import AuditLog
from models.order import ComplianceValidation, ExecutedOrder, ProposedOrder
from models.portfolio import Portfolio, PortfolioHolding
from utils.decimal_math import ZERO, q8
from utils.exceptions import TamperedOrderError


def test_failed_execution_leaves_no_partial_state(db_session, sample_account_factory, order_factory):
    sim, client, _, portfolio, intel = sample_account_factory(initial_capital=Decimal("100000"))
    order = order_factory(sim_id=sim.id, client_id=client.id, portfolio_id=portfolio.id, quantity=Decimal("50"))
    comp = ComplianceEngine().validate_and_authorize(
        db_session, proposed_order=order, market_intel=intel, projected_volatility=0.05
    )
    assert comp.decision == "APPROVED"
    db_session.commit()

    initial_version = portfolio.version
    initial_cash = portfolio.cash_balance
    initial_audit_count = db_session.query(AuditLog).count()

    # Tamper order quantity -> ExecutionEngine must fail and roll back savepoint cleanly
    order.quantity = Decimal("500")
    db_session.commit()

    with pytest.raises(TamperedOrderError):
        ExecutionEngine().execute_order(
            db_session,
            proposed_order_id=order.id,
            compliance_validation_id=comp.validation_id,
            idempotency_key=order.idempotency_key,
            commit=True,
        )

    db_session.refresh(portfolio)
    assert portfolio.cash_balance == initial_cash
    assert portfolio.version == initial_version
    assert db_session.query(PortfolioHolding).filter_by(portfolio_id=portfolio.id).count() == 0
    assert db_session.query(ExecutedOrder).filter_by(proposed_order_id=order.id).count() == 0
    assert db_session.query(AuditLog).count() == initial_audit_count


def test_cross_client_isolation_invariant(db_session, sample_account_factory, order_factory):
    sim_a, client_a, _, port_a, intel_a = sample_account_factory(initial_capital=Decimal("100000"))
    _, client_b, _, port_b, _ = sample_account_factory(initial_capital=Decimal("250000"))

    order_a = order_factory(
        sim_id=sim_a.id, client_id=client_a.id, portfolio_id=port_a.id, symbol="GB_SHORT", quantity=Decimal("100")
    )
    comp_a = ComplianceEngine().validate_and_authorize(
        db_session, proposed_order=order_a, market_intel=intel_a, projected_volatility=0.05
    )
    ExecutionEngine().execute_order(
        db_session,
        proposed_order_id=order_a.id,
        compliance_validation_id=comp_a.validation_id,
        idempotency_key=order_a.idempotency_key,
        commit=True,
    )

    db_session.refresh(port_a)
    db_session.refresh(port_b)
    assert port_a.cash_balance < Decimal("100000")
    assert port_b.cash_balance == Decimal("250000")
    assert port_b.version == 1
    assert db_session.query(PortfolioHolding).filter_by(portfolio_id=port_b.id).count() == 0


def test_referential_integrity_of_executed_order_chain(db_session, sample_account_factory, order_factory):
    sim, client, _, portfolio, intel = sample_account_factory()
    order = order_factory(sim_id=sim.id, client_id=client.id, portfolio_id=portfolio.id, quantity=Decimal("40"))
    comp = ComplianceEngine().validate_and_authorize(
        db_session, proposed_order=order, market_intel=intel, projected_volatility=0.05
    )
    res = ExecutionEngine().execute_order(
        db_session,
        proposed_order_id=order.id,
        compliance_validation_id=comp.validation_id,
        idempotency_key=order.idempotency_key,
        commit=True,
    )

    ex = db_session.get(ExecutedOrder, res.executed_order_id)
    assert ex is not None
    assert ex.proposed_order.id == order.id
    assert ex.compliance_validation.id == comp.validation_id
    assert ex.proposed_order.status == "EXECUTED"
    assert q8(portfolio.initial_capital + ex.net_cash_delta) == db_session.get(Portfolio, portfolio.id).cash_balance
