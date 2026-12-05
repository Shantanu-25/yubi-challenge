# Two-Year Market & Portfolio Simulation Design

## Synthetic Asset Universe
18 instruments across 6 categories (`EQUITY`, `GOV_BOND`, `CORP_BOND`, `ETF`, `MONEY_MARKET`, `CASH_EQUIVALENT`), each parameterized with expected annual return, annual volatility, risk class (`LOW`/`MEDIUM`/`HIGH`), and liquidity tier (`T0`/`T1`/`T2`).

## Seeded Market Dynamics (`MarketSimulator`)
- **RNG:** `numpy.random.Generator(PCG64(seed))` guarantees bit-for-bit reproducibility.
- **Trading Calendar:** 504 consecutive weekday trading sessions (2 years at 252 days/year).
- **Regime Switching:** 4-state Markov chain (`BULL`, `SIDEWAYS`, `BEAR`, `VOLATILITY_SHOCK`) adjusting equity/bond drift and volatility multipliers (`0.85x` to `2.35x`).
- **Interest Rates:** Discrete Vasicek mean-reverting process updating daily `risk_free_rate` (base `4.0%`), inversely impacting bond drift.
- **Cross-Asset Correlation:** Cholesky-decomposed positive-definite correlation matrix capturing intra-category co-movement and equity-Treasury negative correlation.
- **Transaction Costs:** Configurable slippage (`5 bps` default) and commission (`5 bps`, minimum `\$1.00`).

## Financial Formulas
- **NAV:** $V_t = C_t + \sum_i q_{i,t} P_{i,t}$ (exact `Decimal` with 8 decimal places).
- **Realized Return:** $R_{p,t} = (V_t - V_{t-1}) / V_{t-1}$; cumulative $R_{\text{cum},t} = V_t / V_0 - 1$.
- **Portfolio Variance & Volatility:** $\sigma_p^2 = w^\top \Sigma w$, $\Sigma = \text{Cov}(R_{\text{window}})\times 252$ (diagonal fallback if history $< 20$ days).
- **Sharpe Ratio:** $(R_{p,\text{ann}} - R_f) / \sigma_{\text{realized}}$ (returns `None` when history $< 20$ days or $\sigma_{\text{realized}} = 0$).
- **Max Drawdown:** $\min_\tau (V_\tau - \max_{s\le\tau} V_s) / \max_{s\le\tau} V_s$.
