"""Cryptographic payload hashing for order-to-approval binding."""

import hashlib
from decimal import Decimal
from uuid import UUID

from utils.decimal_math import q8


def compute_order_payload_hash(
    *,
    proposed_order_id: UUID,
    client_id: UUID,
    portfolio_id: UUID,
    asset_id: UUID,
    side: str,
    quantity: Decimal,
    reference_price: Decimal,
    policy_version: int,
) -> str:
    """Compute a deterministic SHA-256 digest binding an order to its policy version."""
    canonical = "|".join(
        [
            str(proposed_order_id),
            str(client_id),
            str(portfolio_id),
            str(asset_id),
            side.upper(),
            f"{q8(quantity):.8f}",
            f"{q8(reference_price):.8f}",
            str(policy_version),
        ]
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
