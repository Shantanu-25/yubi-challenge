"""Atomic, non-bypassable simulated Trade Execution Engine."""

from datetime import datetime, timezone
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from models.asset import Asset
from models.order import ComplianceValidation, ExecutedOrder, ProposedOrder
from models.policy import InvestmentPolicy
from models.portfolio import Portfolio, PortfolioHolding
from portfolio.analytics import compute_transaction_costs
from schemas.domain import ExecutionResultDTO
from services.audit import record_audit_event
from utils.decimal_math import ZERO, q8
from utils.exceptions import (
    ComplianceUnavailableError,
    DuplicateExecutionError,
    ExpiredApprovalError,
    InsufficientFundsError,
    NotFoundError,
    PolicyDriftError,
    TamperedOrderError,
    UnauthorizedExecutionError,
)
from utils.hashing import compute_order_payload_hash


class ExecutionEngine:
    """Sole mutator of portfolio cash and holdings. Enforces compliance boundary in-TX."""

    def execute_order(
        self,
        db: Session,
        *,
        proposed_order_id: UUID,
        compliance_validation_id: UUID | None,
        idempotency_key: str,
        execution_price: Decimal | None = None,
        slippage_bps: float = 5.0,
        commission_bps: float = 5.0,
        commit: bool = False,
    ) -> ExecutionResultDTO:
        """Execute a compliance-approved order atomically with row-level locks."""
        if compliance_validation_id is None:
            raise UnauthorizedExecutionError(
                "Execution blocked: compliance_validation_id is required."
            )

        # Duplicate check before acquiring locks
        existing = db.scalar(
            select(ExecutedOrder).where(
                (ExecutedOrder.proposed_order_id == proposed_order_id)
                | (ExecutedOrder.idempotency_key == idempotency_key)
            )
        )
        if existing is not None:
            raise DuplicateExecutionError(
                f"Order {proposed_order_id} or key {idempotency_key} already executed."
            )

        # Acquire row locks inside transaction/savepoint
        savepoint = db.begin_nested()
        try:
            order = db.scalar(
                select(ProposedOrder)
                .where(ProposedOrder.id == proposed_order_id)
                .with_for_update()
            )
            if order is None:
                raise NotFoundError(f"ProposedOrder {proposed_order_id} not found.")

            validation = db.scalar(
                select(ComplianceValidation)
                .where(ComplianceValidation.id == compliance_validation_id)
                .with_for_update()
            )
            if validation is None or validation.proposed_order_id != order.id:
                raise UnauthorizedExecutionError(
                    "Compliance validation missing or does not match proposed order."
                )

            if validation.decision != "APPROVED":
                raise UnauthorizedExecutionError(
                    f"Execution blocked: compliance decision is {validation.decision}."
                )

            active_policy = db.scalar(
                select(InvestmentPolicy)
                .where(InvestmentPolicy.is_active.is_(True))
                .order_by(InvestmentPolicy.version.desc())
            )
            if active_policy is None:
                raise ComplianceUnavailableError(
                    "Active investment policy unavailable at execution boundary."
                )

            if validation.policy_version != active_policy.version:
                raise PolicyDriftError(
                    f"Approval policy v{validation.policy_version} != active policy v{active_policy.version}."
                )

            now = datetime.now(timezone.utc)
            exp = validation.expires_at
            if exp.tzinfo is None:
                exp = exp.replace(tzinfo=timezone.utc)
            if exp < now:
                raise ExpiredApprovalError("Compliance approval has expired.")

            expected_hash = compute_order_payload_hash(
                proposed_order_id=order.id,
                client_id=order.client_id,
                portfolio_id=order.portfolio_id,
                asset_id=order.asset_id,
                side=order.side,
                quantity=order.quantity,
                reference_price=order.reference_price,
                policy_version=active_policy.version,
            )
            if validation.payload_hash != expected_hash or order.payload_hash != expected_hash:
                raise TamperedOrderError(
                    "Order parameters modified after compliance validation; revalidation required."
                )

            portfolio = db.scalar(
                select(Portfolio)
                .where(Portfolio.id == order.portfolio_id)
                .with_for_update()
            )
            if portfolio is None or portfolio.client_id != order.client_id:
                raise UnauthorizedExecutionError(
                    "Portfolio missing or client/portfolio isolation check failed."
                )

            asset = db.get(Asset, order.asset_id)
            if asset is None or not asset.is_active:
                raise UnauthorizedExecutionError("Asset missing or inactive at execution time.")

            holding = db.scalar(
                select(PortfolioHolding)
                .where(
                    PortfolioHolding.portfolio_id == portfolio.id,
                    PortfolioHolding.asset_id == order.asset_id,
                )
                .with_for_update()
            )

            fill_price = q8(execution_price if execution_price is not None else order.reference_price)
            if fill_price <= ZERO:
                raise UnauthorizedExecutionError("Execution price must be positive.")

            notional = q8(order.quantity * fill_price)
            slip, fee = compute_transaction_costs(notional, slippage_bps, commission_bps)

            if order.side == "BUY":
                net_cash_delta = q8(-(notional + slip + fee))
                new_cash = q8(portfolio.cash_balance + net_cash_delta)
                if new_cash < ZERO:
                    raise InsufficientFundsError(
                        f"Insufficient cash: balance {portfolio.cash_balance} < required {-net_cash_delta}"
                    )
                portfolio.cash_balance = new_cash
                if holding is None:
                    holding = PortfolioHolding(
                        portfolio_id=portfolio.id,
                        asset_id=order.asset_id,
                        quantity=q8(order.quantity),
                        avg_cost_basis=fill_price,
                    )
                    db.add(holding)
                else:
                    old_qty = q8(holding.quantity)
                    new_qty = q8(old_qty + order.quantity)
                    total_cost = q8(old_qty * holding.avg_cost_basis + notional)
                    holding.quantity = new_qty
                    holding.avg_cost_basis = q8(total_cost / new_qty) if new_qty > ZERO else ZERO
            elif order.side == "SELL":
                if holding is None or q8(holding.quantity) < q8(order.quantity):
                    raise InsufficientFundsError(
                        f"Insufficient holding for {asset.symbol}: requested {order.quantity}"
                    )
                net_cash_delta = q8(notional - slip - fee)
                portfolio.cash_balance = q8(portfolio.cash_balance + net_cash_delta)
                holding.quantity = q8(holding.quantity - order.quantity)
                if holding.quantity == ZERO:
                    holding.avg_cost_basis = ZERO
            else:
                raise UnauthorizedExecutionError(f"Invalid order side: {order.side}")

            portfolio.version += 1
            portfolio.updated_at = now
            order.status = "EXECUTED"

            executed = ExecutedOrder(
                proposed_order_id=order.id,
                compliance_validation_id=validation.id,
                simulation_run_id=order.simulation_run_id,
                client_id=order.client_id,
                portfolio_id=portfolio.id,
                asset_id=order.asset_id,
                trade_date=order.trade_date,
                side=order.side,
                quantity=q8(order.quantity),
                execution_price=fill_price,
                slippage_cost=slip,
                transaction_fee=fee,
                net_cash_delta=net_cash_delta,
                policy_version=active_policy.version,
                idempotency_key=idempotency_key,
                executed_at=now,
            )
            db.add(executed)
            db.flush()

            record_audit_event(
                db,
                simulation_run_id=order.simulation_run_id,
                client_id=order.client_id,
                entity_type="ExecutedOrder",
                entity_id=str(executed.id),
                action="TRADE_EXECUTED",
                actor="ExecutionEngine",
                details={
                    "proposed_order_id": str(order.id),
                    "compliance_validation_id": str(validation.id),
                    "symbol": asset.symbol,
                    "side": order.side,
                    "quantity": str(order.quantity),
                    "execution_price": str(fill_price),
                    "slippage": str(slip),
                    "fee": str(fee),
                    "policy_version": active_policy.version,
                },
            )

            savepoint.commit()
            if commit:
                db.commit()

            return ExecutionResultDTO(
                proposed_order_id=order.id,
                executed_order_id=executed.id,
                compliance_validation_id=validation.id,
                status="EXECUTED",
                side=order.side,
                symbol=asset.symbol,
                quantity=q8(order.quantity),
                execution_price=fill_price,
                slippage_cost=slip,
                transaction_fee=fee,
                net_cash_delta=net_cash_delta,
            )

        except IntegrityError as exc:
            savepoint.rollback()
            raise DuplicateExecutionError(
                f"Concurrent duplicate execution blocked for order {proposed_order_id}"
            ) from exc
        except Exception:
            savepoint.rollback()
            raise
