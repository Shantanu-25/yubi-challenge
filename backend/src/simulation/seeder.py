"""Deterministic seeder for asset universe, objectives, policies, and 50 distinct clients."""

from decimal import Decimal
import random
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from compliance.engine import ensure_default_policy
from market.universe import DEFAULT_ASSET_UNIVERSE
from models.asset import Asset
from models.client import Client, ClientProfile, InvestmentObjective
from models.order import ComplianceValidation, ExecutedOrder, ProposedOrder
from models.portfolio import Portfolio, PortfolioHolding, PortfolioSnapshot
from models.audit import AgentExecutionLog, AuditLog
from utils.decimal_math import q2, q8


OBJECTIVES_DATA = [
    ("INCOME", "Capital Preservation & Income", "Prioritize steady income and low volatility."),
    ("BALANCED", "Balanced Growth & Income", "Balance long-term appreciation with downside control."),
    ("GROWTH", "Long-Term Capital Growth", "Maximize risk-adjusted equity growth over long horizons."),
    ("AGGRESSIVE_GROWTH", "Aggressive Wealth Accumulation", "High equity exposure for maximum capital growth."),
]

FIRST_NAMES = [
    "Aarav", "Maya", "Liam", "Sophia", "Noah", "Elena", "Ethan", "Priya", "Lucas", "Ananya",
    "Oliver", "Zara", "Mason", "Nadia", "Julian", "Kavya", "Caleb", "Hannah", "Arjun", "Claire",
    "Daniel", "Meera", "Samuel", "Aria", "Nathan",
]
LAST_NAMES = [
    "Sharma", "Patel", "Chen", "Vance", "Kapoor", "Reyes", "Bennett", "Nair", "Kulkarni", "Mercer",
    "Foster", "Mehta", "Brooks", "Iyer", "Hayes", "Sinha", "Carter", "Desai", "Morgan", "Joshi",
]


def seed_reference_data(db: Session) -> tuple[dict[str, Asset], dict[str, InvestmentObjective]]:
    """Ensure assets, objectives, and policy v1 exist idempotently."""
    ensure_default_policy(db)

    objectives: dict[str, InvestmentObjective] = {}
    for code, name, desc in OBJECTIVES_DATA:
        obj = db.scalar(select(InvestmentObjective).where(InvestmentObjective.code == code))
        if obj is None:
            obj = InvestmentObjective(code=code, name=name, description=desc)
            db.add(obj)
            db.flush()
        objectives[code] = obj

    assets: dict[str, Asset] = {}
    for spec in DEFAULT_ASSET_UNIVERSE:
        asset = db.scalar(select(Asset).where(Asset.symbol == spec.symbol))
        if asset is None:
            asset = Asset(
                symbol=spec.symbol,
                name=spec.name,
                category=spec.category,
                risk_class=spec.risk_class,
                liquidity_tier=spec.liquidity_tier,
                expected_annual_return=spec.expected_annual_return,
                annual_volatility=spec.annual_volatility,
                base_price=spec.base_price,
                allow_fractional=spec.allow_fractional,
                eligibility_metadata={"universe": "APMS_CORE"},
                is_active=True,
            )
            db.add(asset)
            db.flush()
        assets[spec.symbol] = asset

    return assets, objectives


def clear_client_portfolio_state(db: Session) -> None:
    """Clear transactional portfolio/order state when resetting or starting a clean sim."""
    db.execute(delete(AgentExecutionLog))
    db.execute(delete(AuditLog))
    db.execute(delete(ExecutedOrder))
    db.execute(delete(ComplianceValidation))
    db.execute(delete(ProposedOrder))
    db.execute(delete(PortfolioSnapshot))
    db.execute(delete(PortfolioHolding))
    db.execute(delete(Portfolio))
    db.execute(delete(ClientProfile))
    db.execute(delete(Client))
    db.flush()


def seed_clients(
    db: Session,
    *,
    simulation_run_id: UUID,
    num_clients: int = 50,
    seed: int = 42,
) -> list[tuple[Client, Portfolio]]:
    """Create `num_clients` distinct synthetic clients with heterogeneous constraints."""
    _, objectives = seed_reference_data(db)
    rng = random.Random(seed + 1000)

    existing_count = db.query(Client).count()
    if existing_count > 0:
        clear_client_portfolio_state(db)

    tiers = ["CONSERVATIVE", "MODERATE", "AGGRESSIVE"]
    created: list[tuple[Client, Portfolio]] = []

    for i in range(num_clients):
        tier = tiers[i % 3]
        code = f"CL-{i + 1:03d}"
        name = f"{FIRST_NAMES[i % len(FIRST_NAMES)]} {LAST_NAMES[(i * 3) % len(LAST_NAMES)]}"
        initial_cap = q2(Decimal(str(rng.randrange(100_000, 2_500_001, 25_000))))

        if tier == "CONSERVATIVE":
            obj_code = "INCOME" if i % 2 == 0 else "BALANCED"
            horizon = rng.randint(2, 7)
            liq = "HIGH" if i % 2 == 0 else "MEDIUM"
            cash_pct = Decimal(str(round(rng.uniform(0.07, 0.12), 2)))
            gov = Decimal(str(round(rng.uniform(0.36, 0.44), 2)))
            corp = Decimal(str(round(rng.uniform(0.18, 0.24), 2)))
            etf = Decimal(str(round(rng.uniform(0.10, 0.16), 2)))
            mm = (Decimal("1.00") - cash_pct - gov - corp - etf).quantize(Decimal("0.01"))
            target_alloc = {
                "GOV_BOND": float(gov),
                "CORP_BOND": float(corp),
                "ETF": float(etf),
                "MONEY_MARKET": float(mm),
                "CASH": float(cash_pct),
            }
            max_conc = Decimal(str(round(rng.uniform(0.24, 0.30), 2)))
            max_vol = Decimal(str(round(rng.uniform(0.12, 0.15), 2)))
            permitted = ["GOV_BOND", "CORP_BOND", "ETF", "MONEY_MARKET", "CASH_EQUIVALENT"]
            restricted = ["EQ_ENG", "CB_HY", "EQ_TECH"] if i % 2 == 0 else ["EQ_ENG", "CB_HY"]

        elif tier == "MODERATE":
            obj_code = "BALANCED" if i % 2 == 0 else "GROWTH"
            horizon = rng.randint(6, 15)
            liq = "MEDIUM" if i % 3 != 0 else "HIGH"
            cash_pct = Decimal(str(round(rng.uniform(0.05, 0.08), 2)))
            eq = Decimal(str(round(rng.uniform(0.22, 0.30), 2)))
            etf = Decimal(str(round(rng.uniform(0.18, 0.24), 2)))
            gov = Decimal(str(round(rng.uniform(0.20, 0.26), 2)))
            corp = Decimal(str(round(rng.uniform(0.12, 0.16), 2)))
            mm = (Decimal("1.00") - cash_pct - eq - etf - gov - corp).quantize(Decimal("0.01"))
            target_alloc = {
                "EQUITY": float(eq),
                "ETF": float(etf),
                "GOV_BOND": float(gov),
                "CORP_BOND": float(corp),
                "MONEY_MARKET": float(mm),
                "CASH": float(cash_pct),
            }
            max_conc = Decimal(str(round(rng.uniform(0.22, 0.28), 2)))
            max_vol = Decimal(str(round(rng.uniform(0.16, 0.20), 2)))
            permitted = ["EQUITY", "ETF", "GOV_BOND", "CORP_BOND", "MONEY_MARKET"]
            restricted = ["EQ_ENG"] if i % 3 == 0 else (["CB_HY"] if i % 3 == 1 else [])

        else:  # AGGRESSIVE
            obj_code = "GROWTH" if i % 2 == 0 else "AGGRESSIVE_GROWTH"
            horizon = rng.randint(12, 30)
            liq = "LOW" if i % 2 == 0 else "MEDIUM"
            cash_pct = Decimal(str(round(rng.uniform(0.03, 0.06), 2)))
            eq = Decimal(str(round(rng.uniform(0.40, 0.50), 2)))
            etf = Decimal(str(round(rng.uniform(0.22, 0.28), 2)))
            gov = Decimal(str(round(rng.uniform(0.08, 0.12), 2)))
            corp = Decimal(str(round(rng.uniform(0.08, 0.12), 2)))
            mm = max(Decimal("0.02"), (Decimal("1.00") - cash_pct - eq - etf - gov - corp).quantize(Decimal("0.01")))
            # Re-normalize cash slightly if needed so sum == 1.00
            diff = Decimal("1.00") - (cash_pct + eq + etf + gov + corp + mm)
            cash_pct = cash_pct + diff
            target_alloc = {
                "EQUITY": float(eq),
                "ETF": float(etf),
                "GOV_BOND": float(gov),
                "CORP_BOND": float(corp),
                "MONEY_MARKET": float(mm),
                "CASH": float(cash_pct),
            }
            max_conc = Decimal(str(round(rng.uniform(0.28, 0.35), 2)))
            max_vol = Decimal(str(round(rng.uniform(0.23, 0.28), 2)))
            permitted = ["EQUITY", "ETF", "GOV_BOND", "CORP_BOND", "MONEY_MARKET"]
            restricted = ["EQ_ENG"] if i % 5 == 0 else []

        client = Client(external_code=code, name=name, status="ACTIVE")
        db.add(client)
        db.flush()

        profile = ClientProfile(
            client_id=client.id,
            objective_id=objectives[obj_code].id,
            risk_tolerance=tier,
            horizon_years=horizon,
            liquidity_need=liq,
            target_allocation=target_alloc,
            max_asset_concentration=max_conc,
            max_portfolio_volatility=max_vol,
            min_cash_reserve_pct=q8(cash_pct * Decimal("0.80")),
            restricted_asset_symbols=restricted,
            permitted_categories=permitted,
            investment_restrictions={"esg_exclude_energy": "EQ_ENG" in restricted},
            is_valid=True,
        )
        db.add(profile)

        portfolio = Portfolio(
            client_id=client.id,
            simulation_run_id=simulation_run_id,
            initial_capital=initial_cap,
            cash_balance=initial_cap,
            total_value=initial_cap,
            version=1,
        )
        db.add(portfolio)
        db.flush()
        created.append((client, portfolio))

    db.flush()
    return created
