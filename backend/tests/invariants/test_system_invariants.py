"""End-to-end invariant verification across a 50-client simulation."""

from decimal import Decimal

from sqlalchemy import select

from models.asset import Asset
from models.audit import AuditLog
from models.client import ClientProfile
from models.order import ComplianceValidation, ExecutedOrder, ProposedOrder
from models.portfolio import Portfolio, PortfolioSnapshot
from schemas.api import SimCreateRequest
from simulation.runner import SimulationCoordinator
from utils.decimal_math import ZERO, q8


def test_50_client_simulation_invariants(db_session):
    coord = SimulationCoordinator()
    req = SimCreateRequest(name="Invariant Run", seed=42, total_days=45, num_clients=50)
    sim = coord.create_simulation(db_session, req)
    sim = coord.run_simulation(db_session, sim.id)

    assert sim.status == "COMPLETED"
    assert sim.current_day_index == 45

    portfolios = db_session.scalars(select(Portfolio).where(Portfolio.simulation_run_id == sim.id)).all()
    assert len(portfolios) == 50

    executed = db_session.scalars(
        select(ExecutedOrder).where(ExecutedOrder.simulation_run_id == sim.id)
    ).all()
    assert len(executed) > 0

    assets_by_id = {a.id: a for a in db_session.scalars(select(Asset)).all()}
    profiles_by_client = {
        p.client_id: p for p in db_session.scalars(select(ClientProfile)).all()
    }
    ports_by_id = {p.id: p for p in portfolios}

    seen_order_ids = set()
    seen_keys = set()
    cash_deltas_by_port: dict = {}

    for ex in executed:
        # Invariant 3: No duplicate execution
        assert ex.proposed_order_id not in seen_order_ids
        assert ex.idempotency_key not in seen_keys
        seen_order_ids.add(ex.proposed_order_id)
        seen_keys.add(ex.idempotency_key)

        # Invariant 1 & 4: Valid APPROVED compliance validation & matching policy version
        val = db_session.get(ComplianceValidation, ex.compliance_validation_id)
        assert val is not None
        assert val.decision == "APPROVED"
        assert val.policy_version == ex.policy_version

        # Invariant 5: Client/portfolio isolation
        port = ports_by_id[ex.portfolio_id]
        assert port.client_id == ex.client_id

        # Invariant 2: Suitability & restricted asset check
        profile = profiles_by_client[ex.client_id]
        asset = assets_by_id[ex.asset_id]
        assert asset.symbol not in (profile.restricted_asset_symbols or [])
        if profile.permitted_categories and ex.side == "BUY":
            assert asset.category in profile.permitted_categories
        if profile.risk_tolerance == "CONSERVATIVE" and ex.side == "BUY":
            assert asset.risk_class != "HIGH"

        # Invariant 10: Audit log exists
        audit = db_session.scalar(
            select(AuditLog).where(
                AuditLog.entity_type == "ExecutedOrder",
                AuditLog.entity_id == str(ex.id),
            )
        )
        assert audit is not None

        cash_deltas_by_port[ex.portfolio_id] = q8(
            cash_deltas_by_port.get(ex.portfolio_id, ZERO) + ex.net_cash_delta
        )

    # Invariant 6: Cash accounting consistency per portfolio
    for p in portfolios:
        expected_cash = q8(p.initial_capital + cash_deltas_by_port.get(p.id, ZERO))
        assert abs(p.cash_balance - expected_cash) <= Decimal("0.0001")
        assert p.cash_balance >= ZERO

    # Invariant 9: Snapshot accounting consistency (50 * 45 = 2250 snapshots)
    snaps = db_session.scalars(
        select(PortfolioSnapshot).where(PortfolioSnapshot.simulation_run_id == sim.id)
    ).all()
    assert len(snaps) == 50 * 45
    for s in snaps:
        assert abs((s.cash_balance + s.invested_value) - s.total_value) <= Decimal("0.0001")


def test_simulation_reproducibility_same_seed(session_factory):
    # Run 1
    s1 = session_factory()
    coord1 = SimulationCoordinator()
    sim1 = coord1.create_simulation(s1, SimCreateRequest(seed=777, total_days=15, num_clients=10))
    coord1.run_simulation(s1, sim1.id)
    aum1 = sum(p.total_value for p in s1.scalars(select(Portfolio)).all())
    orders1 = s1.query(ExecutedOrder).count()
    s1.close()

    # Run 2 on fresh session/tables via reset
    s2 = session_factory()
    coord2 = SimulationCoordinator()
    sim2 = coord2.create_simulation(s2, SimCreateRequest(seed=777, total_days=15, num_clients=10))
    coord2.run_simulation(s2, sim2.id)
    aum2 = sum(p.total_value for p in s2.scalars(select(Portfolio)).all())
    orders2 = s2.query(ExecutedOrder).count()
    s2.close()

    assert aum1 == aum2
    assert orders1 == orders2
