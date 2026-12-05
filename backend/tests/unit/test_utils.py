"""Unit tests for decimal math, hashing, logging, exceptions, config, and session scope."""

from decimal import Decimal
import json
import logging
from uuid import uuid4

import pytest

from config import get_settings
from database.session import get_db, reset_engine, session_scope
from models.client import Client
from utils.decimal_math import q2, q4, q8, to_decimal
from utils.exceptions import APMSError, ComplianceRejectedError, PolicyDriftError
from utils.hashing import compute_order_payload_hash
from utils.logging import StructuredFormatter, configure_logging, get_logger


def test_decimal_math_conversions_and_rounding():
    assert to_decimal(Decimal("12.34")) == Decimal("12.34")
    assert to_decimal(12.345) == Decimal("12.345")
    assert to_decimal("99.999999999") == Decimal("99.999999999")
    assert q8("1.234567895") == Decimal("1.23456790")
    assert q4("1.23456") == Decimal("1.2346")
    assert q2("10.005") == Decimal("10.01")


def test_payload_hash_determinism_and_tamper_sensitivity():
    ids = dict(
        proposed_order_id=uuid4(),
        client_id=uuid4(),
        portfolio_id=uuid4(),
        asset_id=uuid4(),
    )
    h1 = compute_order_payload_hash(
        **ids, side="buy", quantity=Decimal("10"), reference_price=Decimal("100"), policy_version=1
    )
    h2 = compute_order_payload_hash(
        **ids, side="BUY", quantity=Decimal("10.00000000"), reference_price=Decimal("100.0"), policy_version=1
    )
    assert h1 == h2
    assert len(h1) == 64

    h_qty_changed = compute_order_payload_hash(
        **ids, side="BUY", quantity=Decimal("10.000001"), reference_price=Decimal("100"), policy_version=1
    )
    h_pol_changed = compute_order_payload_hash(
        **ids, side="BUY", quantity=Decimal("10"), reference_price=Decimal("100"), policy_version=2
    )
    assert h1 != h_qty_changed
    assert h1 != h_pol_changed


def test_structured_logging_formatter():
    configure_logging("INFO")
    logger = get_logger("apms.test")
    assert logger.name == "apms.test"

    formatter = StructuredFormatter()
    record = logging.LogRecord("apms.test", logging.INFO, __file__, 10, "trade event", (), None)
    record.extra_data = {"client_id": "CL-001"}
    parsed = json.loads(formatter.format(record))
    assert parsed["level"] == "INFO"
    assert parsed["msg"] == "trade event"
    assert parsed["client_id"] == "CL-001"


def test_exceptions_and_settings(monkeypatch):
    err = ComplianceRejectedError("blocked", details={"rule": "RESTRICTED_ASSET"})
    assert isinstance(err, APMSError)
    assert err.status_code == 403
    assert err.error_code == "COMPLIANCE_REJECTED"
    assert err.details["rule"] == "RESTRICTED_ASSET"

    drift = PolicyDriftError("drift")
    assert drift.error_code == "POLICY_DRIFT"

    monkeypatch.setenv("DEFAULT_SIMULATION_SEED", "999")
    get_settings.cache_clear()
    assert get_settings().default_simulation_seed == 999


def test_session_scope_commit_and_rollback(test_db_url):
    reset_engine(test_db_url)
    from database.session import init_db

    init_db()

    with session_scope() as sess:
        sess.add(Client(external_code="SCOPE-1", name="Scope OK", status="ACTIVE"))

    with pytest.raises(RuntimeError):
        with session_scope() as sess:
            sess.add(Client(external_code="SCOPE-2", name="Scope Rollback", status="ACTIVE"))
            raise RuntimeError("boom")

    gen = get_db()
    verify_sess = next(gen)
    try:
        assert verify_sess.query(Client).filter_by(external_code="SCOPE-1").count() == 1
        assert verify_sess.query(Client).filter_by(external_code="SCOPE-2").count() == 0
    finally:
        gen.close()
        from database.session import get_engine

        get_engine().dispose()
