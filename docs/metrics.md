# Metric catalogue

All metrics are computed by `finsight.analysis` with plain Python arithmetic. Each one
records its formula and the evidence ids of its inputs. If an input is missing or the result
would be meaningless, the value is `n/a` with a note. Nothing is estimated or filled in.

| Category | Metric (name prefix) | Formula |
|---|---|---|
| Growth | `revenue_growth_fy*`, `net_income_growth_fy*`, `eps_growth_fy*` | (this year − last year) / last year; n/a if last year ≤ 0 |
| Growth | `revenue_cagr_Ny_fy*` | (end / start)^(1/N) − 1, N ≤ 3 |
| Growth | `revenue_growth_latest_quarter_yoy` | latest quarter vs same quarter a year earlier |
| Profitability | `gross_margin_fy*`, `operating_margin_fy*`, `net_margin_fy*` | profit line / revenue |
| Profitability | `return_on_equity_fy*`, `return_on_assets_fy*` | net income / year-end equity or assets |
| Cash flow | `free_cash_flow_fy*` | operating cash flow − capital expenditures |
| Cash flow | `fcf_margin_fy*`, `fcf_conversion_fy*` | FCF / revenue, FCF / net income |
| Leverage | `debt_to_equity_fy*` | long-term debt / equity |
| Leverage | `liabilities_to_assets_fy*`, `cash_to_debt_fy*` | liabilities / assets, cash / long-term debt |
| Market | `last_close`, `high_52w`, `low_52w`, `price_vs_period_high`, `price_return_period` | from daily closes |
| Market | `volatility_annualized` | stdev of daily log returns × √252 (needs ≥ 20 prices) |
| Market | `max_drawdown` | min(close / running peak − 1) |
| Valuation | `pe_ratio` | last close / latest fiscal-year diluted EPS; n/a if EPS ≤ 0 |

Ratios are stored as fractions (0.12 = 12%). Fiscal years are named after the calendar
year they end in.

## Risk flags

Rules in `finsight/analysis/risk.py`, applied to the latest fiscal year:

| Code | Rule | Severity |
|---|---|---|
| `net_loss` | net margin < 0 | high |
| `revenue_decline_severe` / `revenue_decline` | growth < −10% / between −10% and 0 | high / medium |
| `earnings_decline` | net income growth < −10% | medium |
| `negative_free_cash_flow` | FCF < 0 | medium |
| `weak_cash_conversion` | FCF / net income < 0.5 | low |
| `high_leverage_severe` / `high_leverage` | debt / equity > 4 / between 2 and 4 | high / medium |
| `low_cash_coverage` | cash / long-term debt < 0.25 | low |
| `gross_margin_compression`, `operating_margin_compression` | margin fell > 2 percentage points | medium |
| `high_volatility` | annualised volatility > 50% | medium |
| `deep_drawdown` | max drawdown < −30% | medium |

These are screening heuristics, not verdicts. Some do not suit every industry. For example,
banks naturally have liabilities above 90% of assets, which is why there is no
liabilities-to-assets flag.
