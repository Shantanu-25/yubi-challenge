"""Deterministic, centralized Compliance Enforcement Engine."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from models.asset import Asset
from models.client import Client, ClientProfile
from models.order import ComplianceValidation, ExecutedOrder, ProposedOrder
from models.policy import InvestmentPolicy
from models.portfolio import Portfolio, PortfolioHolding
from portfolio.analytics import compute_transaction_costs
from schemas.domain import ComplianceCheckItem, ComplianceResultDTO, MarketIntelDTO
from services.audit import record_audit_event
from utils.decimal_math import ZERO, q8
from utils.exceptions import ComplianceUnavailableError
from utils.hashing import compute_order_payload_hash


DEFAULT_POLICY_RULES: dict = {
    "suitability_matrix": {
        "CONSERVATIVE": ["LOW", "MEDIUM"],
        "MODERATE": ["LOW", "MEDIUM", "HIGH"],
        "AGGRESSIVE": ["LOW", "MEDIUM", "HIGH"],
    },
    "liquidity_matrix": {
        "HIGH": ["T0", "T1"],
        "MEDIUM": ["T0", "T1", "T2"],
        "LOW": ["T0", "T1", "T2"],
    },
    "category_caps": {
        "EQUITY": 0.75,
        "ETF": 0.75,
        "GOV_BOND": 0.85,
        "CORP_BOND": 0.60,
        "MONEY_MARKET": 0.60,
        "CASH_EQUIVALENT": 0.60,
    },
    "approval_ttl_hours": 24,
}


def ensure_default_policy(db: Session) -> InvestmentPolicy:
    """Return active investment policy, seeding v1 if none exists."""
    policy = db.scalar(
        select(InvestmentPolicy)
        .where(InvestmentPolicy.is_active.is_(True))
        .order_by(InvestmentPolicy.version.desc())
    )
    if policy is not None:
        return policy

    policy = InvestmentPolicy(
        version=1,
        name="APMS Standard Suitability & Risk Policy v1",
        description="Configurable deterministic suitability, concentration, liquidity, and cash-reserve rules.",
        rules_config=DEFAULT_POLICY_RULES,
        is_active=True,
    )
    db.add(policy)
    db.flush()
    return policy


class ComplianceEngine:
    """Central deterministic authorization boundary. Never invokes an LLM."""

    def get_active_policy(self, db: Session) -> InvestmentPolicy:
        policy = db.scalar(
            select(InvestmentPolicy)
            .where(InvestmentPolicy.is_active.is_(True))
            .order_by(InvestmentPolicy.version.desc())
        )
        if policy is None:
            raise ComplianceUnavailableError("No active investment policy found; failing closed.")
        return policy

    def validate_and_authorize(
        self,
        db: Session,
        *,
        proposed_order: ProposedOrder,
        market_intel: Optional[MarketIntelDTO],
        projected_volatility: Optional[float],
        slippage_bps: float = 5.0,
        commission_bps: float = 5.0,
        simulated_cash_override: Optional[Decimal] = None,
        simulated_holdings_override: Optional[dict[UUID, Decimal]] = None,
    ) -> ComplianceResultDTO:
        """Run all 12 compliance checks and persist a ComplianceValidation record."""
        now = datetime.now(timezone.utc)
        policy = self.get_active_policy(db)
        rules = policy.rules_config or DEFAULT_POLICY_RULES
        ttl_hours = int(rules.get("approval_ttl_hours", 24))
        expires_at = now + timedelta(hours=ttl_hours)

        expected_hash = compute_order_payload_hash(
            proposed_order_id=proposed_order.id,
            client_id=proposed_order.client_id,
            portfolio_id=proposed_order.portfolio_id,
            asset_id=proposed_order.asset_id,
            side=proposed_order.side,
            quantity=proposed_order.quantity,
            reference_price=proposed_order.reference_price,
            policy_version=policy.version,
        )

        checks: list[ComplianceCheckItem] = []

        # Load core entities
        client = db.get(Client, proposed_order.client_id)
        profile = db.scalar(
            select(ClientProfile).where(ClientProfile.client_id == proposed_order.client_id)
        )
        portfolio = db.get(Portfolio, proposed_order.portfolio_id)
        asset = db.get(Asset, proposed_order.asset_id)

        # 1. Client eligibility & valid profile
        client_ok = (
            client is not None
            and client.status == "ACTIVE"
            and profile is not None
            and profile.is_valid
            and portfolio is not None
            and portfolio.client_id == client.id
        )
        checks.append(
            ComplianceCheckItem(
                rule_code="CLIENT_ELIGIBILITY",
                rule_name="Client Active & Valid Suitability Profile",
                passed=client_ok,
                detail="Client active and profile validated"
                if client_ok
                else "Missing, inactive, or invalid client profile / portfolio mismatch",
            )
        )

        # 2. Asset eligibility & permitted category
        permitted_cats = set(profile.permitted_categories or []) if profile else set()
        asset_ok = (
            asset is not None
            and asset.is_active
            and (not permitted_cats or asset.category in permitted_cats)
        )
        checks.append(
            ComplianceCheckItem(
                rule_code="ASSET_ELIGIBILITY",
                rule_name="Asset Active & Permitted Category",
                passed=asset_ok,
                detail=f"Asset {asset.symbol if asset else 'UNKNOWN'} permitted"
                if asset_ok
                else "Asset inactive, unknown, or category not permitted for client",
            )
        )

        # 3. Restricted asset check
        restricted = set(profile.restricted_asset_symbols or []) if profile else set()
        not_restricted = asset is not None and asset.symbol not in restricted
        checks.append(
            ComplianceCheckItem(
                rule_code="RESTRICTED_ASSET",
                rule_name="Client Restricted Asset List",
                passed=not_restricted,
                detail="Asset not on client restricted list"
                if not_restricted
                else f"Asset {asset.symbol if asset else 'UNKNOWN'} is explicitly restricted",
            )
        )

        # 4. Risk suitability check
        suitability_map = rules.get("suitability_matrix", {})
        allowed_risks = (
            set(suitability_map.get(profile.risk_tolerance, [])) if profile else set()
        )
        suitability_ok = (
            asset is not None
            and profile is not None
            and (proposed_order.side == "SELL" or asset.risk_class in allowed_risks)
        )
        checks.append(
            ComplianceCheckItem(
                rule_code="RISK_SUITABILITY",
                rule_name="Client Risk Tolerance Suitability",
                passed=suitability_ok,
                detail="Order matches client risk tolerance"
                if suitability_ok
                else f"Asset risk class {asset.risk_class if asset else '?'} unsuitable for {profile.risk_tolerance if profile else '?'}",
            )
        )

        # 5. Market data freshness & price validity
        metric = (
            market_intel.asset_metrics.get(str(proposed_order.asset_id))
            if market_intel is not None
            else None
        )
        market_ok = (
            market_intel is not None
            and market_intel.data_quality == "OK"
            and metric is not None
            and metric.close_price > ZERO
            and metric.trade_date == proposed_order.trade_date
        )
        checks.append(
            ComplianceCheckItem(
                rule_code="MARKET_DATA_FRESHNESS",
                rule_name="Market Data Freshness & Price Integrity",
                passed=market_ok,
                detail="Market price fresh and valid"
                if market_ok
                else "Market data missing, stale, or invalid (fail-closed)",
            )
        )

        # Compute current & post-trade balances for checks 6-10
        exec_price = metric.close_price if metric is not None else proposed_order.reference_price
        notional = q8(proposed_order.quantity * exec_price)
        slip, fee = compute_transaction_costs(notional, slippage_bps, commission_bps)

        if simulated_holdings_override is not None:
            holdings_map = dict(simulated_holdings_override)
        elif portfolio is not None:
            rows = db.scalars(
                select(PortfolioHolding).where(PortfolioHolding.portfolio_id == portfolio.id)
            ).all()
            holdings_map = {h.asset_id: q8(h.quantity) for h in rows}
        else:
            holdings_map = {}

        cur_cash = (
            q8(simulated_cash_override)
            if simulated_cash_override is not None
            else (q8(portfolio.cash_balance) if portfolio is not None else ZERO)
        )
        cur_asset_qty = q8(holdings_map.get(proposed_order.asset_id, ZERO))

        # 6. Order quantity & balance sufficiency
        if proposed_order.side == "BUY":
            total_cost = q8(notional + slip + fee)
            balance_ok = proposed_order.quantity > ZERO and cur_cash >= total_cost
            post_cash = q8(cur_cash - total_cost)
            holdings_map[proposed_order.asset_id] = q8(cur_asset_qty + proposed_order.quantity)
        else:
            balance_ok = proposed_order.quantity > ZERO and cur_asset_qty >= proposed_order.quantity
            post_cash = q8(cur_cash + notional - slip - fee)
            holdings_map[proposed_order.asset_id] = q8(cur_asset_qty - proposed_order.quantity)

        checks.append(
            ComplianceCheckItem(
                rule_code="ORDER_QTY_AND_BALANCE",
                rule_name="Order Quantity & Available Cash/Holdings",
                passed=balance_ok,
                detail="Sufficient cash/holdings for order"
                if balance_ok
                else "Insufficient cash (incl. costs) or insufficient held quantity",
            )
        )

        # Compute post-trade NAV & weights
        post_asset_vals: dict[UUID, Decimal] = {}
        post_cat_vals: dict[str, Decimal] = {}
        for aid, qty in holdings_map.items():
            if qty <= ZERO:
                continue
            m = market_intel.asset_metrics.get(str(aid)) if market_intel else None
            p = m.close_price if m else (exec_price if aid == proposed_order.asset_id else ZERO)
            val = q8(qty * p)
            post_asset_vals[aid] = val
            cat = m.category if m else (asset.category if asset and aid == asset.id else "UNKNOWN")
            post_cat_vals[cat] = q8(post_cat_vals.get(cat, ZERO) + val)

        post_nav = q8(post_cash + sum(post_asset_vals.values(), ZERO))

        # 7. Maximum single-asset concentration
        if proposed_order.side == "SELL":
            conc_ok = True
        elif post_nav > ZERO and profile is not None:
            target_weight = float(post_asset_vals.get(proposed_order.asset_id, ZERO)) / float(post_nav)
            conc_ok = target_weight <= float(profile.max_asset_concentration) + 1e-6
        else:
            conc_ok = False
        checks.append(
            ComplianceCheckItem(
                rule_code="ASSET_CONCENTRATION",
                rule_name="Maximum Single-Asset Concentration",
                passed=conc_ok,
                detail="Single-asset concentration within limit"
                if conc_ok
                else "Post-trade single-asset weight exceeds client max concentration",
            )
        )

        # 8. Policy category exposure cap
        cat_caps = rules.get("category_caps", {})
        if proposed_order.side == "SELL":
            cat_ok = True
        elif post_nav > ZERO and asset is not None:
            cat_cap = float(cat_caps.get(asset.category, 1.0))
            cat_w = float(post_cat_vals.get(asset.category, ZERO)) / float(post_nav)
            cat_ok = cat_w <= cat_cap + 1e-6
        else:
            cat_ok = False
        checks.append(
            ComplianceCheckItem(
                rule_code="CATEGORY_EXPOSURE",
                rule_name="Policy Asset Category Cap",
                passed=cat_ok,
                detail="Category exposure within policy cap"
                if cat_ok
                else "Post-trade category exposure exceeds policy cap",
            )
        )

        # 9. Liquidity requirement
        liq_map = rules.get("liquidity_matrix", {})
        allowed_liq = set(liq_map.get(profile.liquidity_need, [])) if profile else set()
        liq_ok = (
            asset is not None
            and profile is not None
            and (proposed_order.side == "SELL" or asset.liquidity_tier in allowed_liq)
        )
        checks.append(
            ComplianceCheckItem(
                rule_code="LIQUIDITY_REQUIREMENT",
                rule_name="Client Liquidity Tier Compatibility",
                passed=liq_ok,
                detail="Asset liquidity satisfies client need"
                if liq_ok
                else "Asset liquidity tier violates client liquidity requirement",
            )
        )

        # 10. Cash reserve requirement
        if proposed_order.side == "SELL":
            cash_reserve_ok = post_cash >= ZERO
        elif post_nav > ZERO and profile is not None:
            min_cash = q8(post_nav * profile.min_cash_reserve_pct)
            cash_reserve_ok = post_cash >= min_cash - Decimal("0.01")
        else:
            cash_reserve_ok = False
        checks.append(
            ComplianceCheckItem(
                rule_code="CASH_RESERVE",
                rule_name="Minimum Cash Reserve Requirement",
                passed=cash_reserve_ok,
                detail="Post-trade cash satisfies minimum reserve"
                if cash_reserve_ok
                else "Post-trade cash breaches client minimum cash reserve",
            )
        )

        # 11. Portfolio risk threshold
        if proposed_order.side == "SELL":
            risk_ok = True
        elif profile is not None and projected_volatility is not None:
            risk_ok = projected_volatility <= float(profile.max_portfolio_volatility) + 1e-6
        else:
            risk_ok = False
        checks.append(
            ComplianceCheckItem(
                rule_code="PORTFOLIO_RISK_CEILING",
                rule_name="Client Maximum Portfolio Volatility",
                passed=risk_ok,
                detail="Projected portfolio volatility within ceiling"
                if risk_ok
                else "Projected volatility missing or exceeds client threshold",
            )
        )

        # 12. Duplicate execution prevention & order integrity
        existing_exec = db.scalar(
            select(ExecutedOrder).where(
                (ExecutedOrder.proposed_order_id == proposed_order.id)
                | (ExecutedOrder.idempotency_key == proposed_order.idempotency_key)
            )
        )
        dup_ok = existing_exec is None and proposed_order.payload_hash == expected_hash
        checks.append(
            ComplianceCheckItem(
                rule_code="ORDER_INTEGRITY_AND_DEDUP",
                rule_name="Order Payload Integrity & Duplicate Prevention",
                passed=dup_ok,
                detail="Order integrity verified and no prior execution exists"
                if dup_ok
                else "Duplicate order or payload hash mismatch detected",
            )
        )

        failed = [c for c in checks if not c.passed]
        decision = "APPROVED" if not failed else "REJECTED"
        rejection_reasons = [f"{c.rule_code}: {c.detail}" for c in failed]
        explanation = (
            f"All 12 compliance checks passed under policy v{policy.version}."
            if decision == "APPROVED"
            else f"Rejected under policy v{policy.version}: " + "; ".join(rejection_reasons)
        )

        validation = ComplianceValidation(
            proposed_order_id=proposed_order.id,
            policy_id=policy.id,
            policy_version=policy.version,
            decision=decision,
            payload_hash=expected_hash,
            checks_detail=[c.model_dump() for c in checks],
            rejection_reasons=rejection_reasons,
            explanation=explanation,
            validated_at=now,
            expires_at=expires_at,
        )
        db.add(validation)
        proposed_order.status = (
            "COMPLIANCE_APPROVED" if decision == "APPROVED" else "COMPLIANCE_REJECTED"
        )
        db.flush()

        record_audit_event(
            db,
            simulation_run_id=proposed_order.simulation_run_id,
            client_id=proposed_order.client_id,
            entity_type="ComplianceValidation",
            entity_id=str(validation.id),
            action=f"COMPLIANCE_{decision}",
            actor="ComplianceEngine",
            details={
                "proposed_order_id": str(proposed_order.id),
                "policy_version": policy.version,
                "rejection_reasons": rejection_reasons,
            },
        )

        return ComplianceResultDTO(
            proposed_order_id=proposed_order.id,
            validation_id=validation.id,
            policy_id=policy.id,
            policy_version=policy.version,
            decision=decision,
            payload_hash=expected_hash,
            checks=checks,
            rejection_reasons=rejection_reasons,
            explanation=explanation,
            validated_at=now,
            expires_at=expires_at,
        )
