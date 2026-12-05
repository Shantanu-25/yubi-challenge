"""Configurable synthetic asset universe definitions."""

from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class AssetSpec:
    symbol: str
    name: str
    category: str
    risk_class: str
    liquidity_tier: str
    expected_annual_return: Decimal
    annual_volatility: Decimal
    base_price: Decimal
    allow_fractional: bool = True


DEFAULT_ASSET_UNIVERSE: list[AssetSpec] = [
    # Equities (6)
    AssetSpec("EQ_TECH", "US Large-Cap Tech Index", "EQUITY", "HIGH", "T1", Decimal("0.115"), Decimal("0.240"), Decimal("185.00")),
    AssetSpec("EQ_HLTH", "Global Healthcare Equity", "EQUITY", "MEDIUM", "T1", Decimal("0.090"), Decimal("0.165"), Decimal("142.00")),
    AssetSpec("EQ_FIN", "Diversified Financials", "EQUITY", "MEDIUM", "T1", Decimal("0.088"), Decimal("0.190"), Decimal("98.50")),
    AssetSpec("EQ_IND", "Industrial Leaders Equity", "EQUITY", "MEDIUM", "T1", Decimal("0.085"), Decimal("0.180"), Decimal("115.00")),
    AssetSpec("EQ_ENG", "Global Energy Producers", "EQUITY", "HIGH", "T2", Decimal("0.095"), Decimal("0.260"), Decimal("76.00")),
    AssetSpec("EQ_CONS", "Consumer Staples Equity", "EQUITY", "MEDIUM", "T1", Decimal("0.075"), Decimal("0.130"), Decimal("108.00")),
    # Government Bonds (3)
    AssetSpec("GB_SHORT", "Short-Term Treasury (1-3Y)", "GOV_BOND", "LOW", "T0", Decimal("0.044"), Decimal("0.025"), Decimal("100.00")),
    AssetSpec("GB_10Y", "10-Year Treasury Bond", "GOV_BOND", "LOW", "T1", Decimal("0.048"), Decimal("0.075"), Decimal("100.00")),
    AssetSpec("GB_TIPS", "Inflation-Protected Treasury", "GOV_BOND", "LOW", "T1", Decimal("0.046"), Decimal("0.055"), Decimal("100.00")),
    # Corporate Bonds (3)
    AssetSpec("CB_SHORT", "Short-Duration IG Corporate", "CORP_BOND", "LOW", "T1", Decimal("0.052"), Decimal("0.035"), Decimal("100.00")),
    AssetSpec("CB_IG", "Investment Grade Corporate", "CORP_BOND", "MEDIUM", "T1", Decimal("0.058"), Decimal("0.068"), Decimal("100.00")),
    AssetSpec("CB_HY", "High Yield Corporate Bond", "CORP_BOND", "HIGH", "T2", Decimal("0.078"), Decimal("0.125"), Decimal("95.00")),
    # Exchange-Traded Funds (3)
    AssetSpec("ETF_SP500", "Core S&P 500 Equity ETF", "ETF", "MEDIUM", "T0", Decimal("0.095"), Decimal("0.165"), Decimal("450.00")),
    AssetSpec("ETF_DIV", "Dividend Aristocrats ETF", "ETF", "MEDIUM", "T0", Decimal("0.082"), Decimal("0.135"), Decimal("135.00")),
    AssetSpec("ETF_GLOBAL", "Developed Markets ETF", "ETF", "MEDIUM", "T0", Decimal("0.084"), Decimal("0.175"), Decimal("82.00")),
    # Money Market Instruments (2)
    AssetSpec("MM_TBILL", "Treasury Bill Money Market", "MONEY_MARKET", "LOW", "T0", Decimal("0.042"), Decimal("0.006"), Decimal("10.00")),
    AssetSpec("MM_PRIME", "Prime Institutional MMF", "MONEY_MARKET", "LOW", "T0", Decimal("0.045"), Decimal("0.008"), Decimal("10.00")),
    # Cash Equivalent (1)
    AssetSpec("CASH_SWEEP", "USD Overnight Cash Equivalent", "CASH_EQUIVALENT", "LOW", "T0", Decimal("0.040"), Decimal("0.002"), Decimal("1.00")),
]
