"""Domain enums for APMS models and schemas."""

from enum import StrEnum


class ClientStatus(StrEnum):
    ACTIVE = "ACTIVE"
    SUSPENDED = "SUSPENDED"


class RiskTolerance(StrEnum):
    CONSERVATIVE = "CONSERVATIVE"
    MODERATE = "MODERATE"
    AGGRESSIVE = "AGGRESSIVE"


class LiquidityNeed(StrEnum):
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"


class AssetCategory(StrEnum):
    EQUITY = "EQUITY"
    GOV_BOND = "GOV_BOND"
    CORP_BOND = "CORP_BOND"
    ETF = "ETF"
    MONEY_MARKET = "MONEY_MARKET"
    CASH_EQUIVALENT = "CASH_EQUIVALENT"


class RiskClass(StrEnum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


class LiquidityTier(StrEnum):
    T0 = "T0"
    T1 = "T1"
    T2 = "T2"


class MarketRegime(StrEnum):
    BULL = "BULL"
    BEAR = "BEAR"
    SIDEWAYS = "SIDEWAYS"
    VOLATILITY_SHOCK = "VOLATILITY_SHOCK"


class SimulationStatus(StrEnum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    PAUSED = "PAUSED"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class OrderSide(StrEnum):
    BUY = "BUY"
    SELL = "SELL"


class ProposedOrderStatus(StrEnum):
    PENDING = "PENDING"
    RISK_REJECTED = "RISK_REJECTED"
    COMPLIANCE_APPROVED = "COMPLIANCE_APPROVED"
    COMPLIANCE_REJECTED = "COMPLIANCE_REJECTED"
    EXECUTED = "EXECUTED"
    FAILED = "FAILED"


class ComplianceDecision(StrEnum):
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class AgentStatus(StrEnum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"
    SKIPPED = "SKIPPED"
