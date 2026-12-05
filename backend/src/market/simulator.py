"""Seeded multi-regime synthetic market simulation engine."""

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
import math

import numpy as np

from market.universe import AssetSpec, DEFAULT_ASSET_UNIVERSE
from models.enums import MarketRegime
from utils.decimal_math import q8


@dataclass(frozen=True)
class SimulatedMarketBar:
    symbol: str
    trade_date: date
    day_index: int
    open_price: Decimal
    close_price: Decimal
    daily_return: Decimal
    regime: str
    risk_free_rate: Decimal


REGIME_TRANSITIONS: dict[str, tuple[list[str], list[float]]] = {
    MarketRegime.BULL: (
        [MarketRegime.BULL, MarketRegime.SIDEWAYS, MarketRegime.BEAR, MarketRegime.VOLATILITY_SHOCK],
        [0.955, 0.030, 0.010, 0.005],
    ),
    MarketRegime.SIDEWAYS: (
        [MarketRegime.SIDEWAYS, MarketRegime.BULL, MarketRegime.BEAR, MarketRegime.VOLATILITY_SHOCK],
        [0.920, 0.045, 0.025, 0.010],
    ),
    MarketRegime.BEAR: (
        [MarketRegime.BEAR, MarketRegime.SIDEWAYS, MarketRegime.BULL, MarketRegime.VOLATILITY_SHOCK],
        [0.910, 0.045, 0.025, 0.020],
    ),
    MarketRegime.VOLATILITY_SHOCK: (
        [MarketRegime.VOLATILITY_SHOCK, MarketRegime.BEAR, MarketRegime.SIDEWAYS, MarketRegime.BULL],
        [0.720, 0.160, 0.090, 0.030],
    ),
}

REGIME_PARAMS: dict[str, dict[str, float]] = {
    MarketRegime.BULL: {"eq_drift_add": 0.06, "bond_drift_add": 0.00, "vol_mult": 0.85},
    MarketRegime.SIDEWAYS: {"eq_drift_add": -0.02, "bond_drift_add": 0.005, "vol_mult": 0.95},
    MarketRegime.BEAR: {"eq_drift_add": -0.20, "bond_drift_add": 0.015, "vol_mult": 1.45},
    MarketRegime.VOLATILITY_SHOCK: {"eq_drift_add": -0.35, "bond_drift_add": -0.020, "vol_mult": 2.35},
}


def generate_trading_calendar(start_date: date, total_days: int) -> list[date]:
    """Generate consecutive weekday trading dates."""
    days: list[date] = []
    cur = start_date
    while len(days) < total_days:
        if cur.weekday() < 5:
            days.append(cur)
        cur += timedelta(days=1)
    return days


def _build_correlation_matrix(specs: list[AssetSpec]) -> np.ndarray:
    """Construct a positive-definite asset correlation matrix based on categories."""
    n = len(specs)
    corr = np.eye(n, dtype=np.float64)
    for i in range(n):
        for j in range(i + 1, n):
            ci, cj = specs[i].category, specs[j].category
            if ci == cj:
                if ci in ("EQUITY", "ETF"):
                    rho = 0.68
                elif ci in ("GOV_BOND", "CORP_BOND"):
                    rho = 0.62
                else:
                    rho = 0.50
            elif {ci, cj} <= {"EQUITY", "ETF"}:
                rho = 0.72
            elif {ci, cj} <= {"GOV_BOND", "CORP_BOND"}:
                rho = 0.45
            elif ("EQUITY" in (ci, cj) or "ETF" in (ci, cj)) and "GOV_BOND" in (ci, cj):
                rho = -0.22
            elif ("EQUITY" in (ci, cj) or "ETF" in (ci, cj)) and "CORP_BOND" in (ci, cj):
                rho = 0.25
            else:
                rho = 0.05
            corr[i, j] = rho
            corr[j, i] = rho
    # Guarantee positive definiteness via small ridge if needed
    eigvals = np.linalg.eigvalsh(corr)
    if np.min(eigvals) <= 1e-6:
        corr += np.eye(n) * (1e-4 - float(np.min(eigvals)))
        d = np.sqrt(np.diag(corr))
        corr = corr / np.outer(d, d)
    return corr


class MarketSimulator:
    """Reproducible seeded synthetic market path generator."""

    def __init__(
        self,
        seed: int = 42,
        specs: list[AssetSpec] | None = None,
        initial_risk_free_rate: float = 0.04,
        stress_shock_prob: float = 0.0,
    ) -> None:
        self.seed = seed
        self.specs = specs or DEFAULT_ASSET_UNIVERSE
        self.rng = np.random.Generator(np.random.PCG64(seed))
        self.initial_rf = initial_risk_free_rate
        self.stress_shock_prob = stress_shock_prob
        self.corr = _build_correlation_matrix(self.specs)
        self.chol = np.linalg.cholesky(self.corr)

    def generate_series(
        self,
        start_date: date = date(2024, 1, 2),
        total_days: int = 504,
    ) -> list[list[SimulatedMarketBar]]:
        """Generate `total_days` of synchronized multi-asset price bars."""
        calendar = generate_trading_calendar(start_date, total_days)
        n = len(self.specs)
        dt = 1.0 / 252.0

        prices = np.array([float(s.base_price) for s in self.specs], dtype=np.float64)
        base_mu = np.array([float(s.expected_annual_return) for s in self.specs], dtype=np.float64)
        base_sigma = np.array([float(s.annual_volatility) for s in self.specs], dtype=np.float64)
        is_equity_like = np.array(
            [s.category in ("EQUITY", "ETF") for s in self.specs], dtype=bool
        )
        is_bond_like = np.array(
            [s.category in ("GOV_BOND", "CORP_BOND") for s in self.specs], dtype=bool
        )

        regime = MarketRegime.BULL.value
        rf = self.initial_rf
        all_days: list[list[SimulatedMarketBar]] = []

        for day_idx, trade_date in enumerate(calendar):
            if day_idx > 0:
                choices, probs = REGIME_TRANSITIONS[regime]
                regime = str(self.rng.choice(choices, p=probs))
                if self.stress_shock_prob > 0 and self.rng.random() < self.stress_shock_prob:
                    regime = MarketRegime.VOLATILITY_SHOCK.value

            # Vasicek discrete risk-free rate evolution
            drf = 0.35 * (0.04 - rf) * dt + 0.008 * math.sqrt(dt) * float(self.rng.standard_normal())
            rf = max(0.005, min(0.095, rf + drf))

            params = REGIME_PARAMS[regime]
            mu = base_mu.copy()
            mu[is_equity_like] += params["eq_drift_add"]
            mu[is_bond_like] += params["bond_drift_add"] - (drf * 5.0)
            sigma = base_sigma * params["vol_mult"]

            z = self.rng.standard_normal(n)
            correlated_z = self.chol @ z
            log_ret = (mu - 0.5 * (sigma ** 2)) * dt + sigma * math.sqrt(dt) * correlated_z

            # Occasional discrete shock in VOLATILITY_SHOCK regime
            if regime == MarketRegime.VOLATILITY_SHOCK.value and self.rng.random() < 0.15:
                shock_drop = -float(self.rng.uniform(0.02, 0.05))
                log_ret[is_equity_like] += shock_drop

            open_prices = prices.copy()
            new_prices = np.maximum(0.01, prices * np.exp(log_ret))
            simple_rets = (new_prices / open_prices) - 1.0
            prices = new_prices

            day_bars: list[SimulatedMarketBar] = []
            rf_dec = q8(Decimal(str(round(rf, 6))))
            for i, spec in enumerate(self.specs):
                day_bars.append(
                    SimulatedMarketBar(
                        symbol=spec.symbol,
                        trade_date=trade_date,
                        day_index=day_idx,
                        open_price=q8(Decimal(str(round(float(open_prices[i]), 6)))),
                        close_price=q8(Decimal(str(round(float(new_prices[i]), 6)))),
                        daily_return=q8(Decimal(str(round(float(simple_rets[i]), 8)))),
                        regime=regime,
                        risk_free_rate=rf_dec,
                    )
                )
            all_days.append(day_bars)

        return all_days
