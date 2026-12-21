# Demo Analytics Corp. (DEMO): research memo

> **DEMO MODE: this memo is built from SYNTHETIC fixture data about a FICTIONAL company. None of the figures describe a real business.**

_Generated 2026-12-21 15:07 UTC · revision 1 · status: published_

Each line is labelled **Fact** (stated by a cited source), **Calculation** (computed by FinSight from cited data; metric names in `code`) or **Interpretation** (analyst judgement, with the claims it builds on).

## Summary
- **C1** *Calculation*: Revenue grew 12.0% in FY2025. — `revenue_growth_fy2025`
- **C2** *Calculation*: FY2025 net margin was 10.4% on a gross margin of 60.0%. — `net_margin_fy2025` `gross_margin_fy2025`
- **C3** *Calculation*: Free cash flow was $167.0M in FY2025, 104.4% of net income. — `free_cash_flow_fy2025` `fcf_conversion_fy2025`

## Growth
- **C8** *Fact*: Reported revenue for FY2025 was $1.55B. — [7]
- **C4** *Calculation*: Revenue growth was 15.0% in FY2024. — `revenue_growth_fy2024`
- **C5** *Interpretation*: Revenue growth slowed compared with the prior year. — →C4 →C1
- **C6** *Calculation*: Net income grew 3.1% in FY2025. — `net_income_growth_fy2025`
- **C7** *Calculation*: In the latest reported quarter (Q3 ending 2026-09-30), revenue was up 10.2% on the same quarter a year earlier. — `revenue_growth_latest_quarter_yoy`

## Profitability
- **C9** *Calculation*: Gross margin was 60.0% in FY2025 versus 61.0% in FY2024. — `gross_margin_fy2025` `gross_margin_fy2024`
- **C10** *Interpretation*: Gross margins look broadly stable. — →C9
- **C11** *Calculation*: Operating margin was 14.0% in FY2025. — `operating_margin_fy2025`
- **C12** *Calculation*: Return on year-end equity was 11.5% in FY2025. — `return_on_equity_fy2025`

## Cash flow and balance sheet
- **C13** *Calculation*: Long-term debt was 0.3x equity at the end of FY2025. — `debt_to_equity_fy2025`
- **C14** *Interpretation*: Leverage appears modest. — →C13
- **C15** *Calculation*: Cash covered 0.8x of long-term debt. — `cash_to_debt_fy2025`

## Market performance
- **C16** *Calculation*: The share price return over 2025-12-22 to 2026-12-18 was 0.0%. — `price_return_period`
- **C17** *Calculation*: Annualised volatility was 27.6% with a maximum drawdown of -20.3%. — `volatility_annualized` `max_drawdown`
- **C18** *Calculation*: The shares traded at 30.2x trailing fiscal-year diluted earnings. — `pe_ratio`

## Management commentary
- **C19** *Fact*: Management: We added 140 net new customers this quarter and our largest customer is now below 9% of revenue. — [3]
- **C20** *Fact*: Management: We expect data-centre costs to stay elevated through the first half of next year while we migrate regions. — [3]
- **C21** *Fact*: Management: Gross margin was pressured by hosting costs. — [4]
- **C22** *Fact*: Management: Capital spending rose as we built out a second region. — [4]
- **C23** *Fact*: Management: Demo Analytics Corp. reported third-quarter revenue of $410.0 million and net income of $41.0 million. — [1]

## Risks and data gaps
- **C24** *Interpretation*: None of FinSight's rule-based risk screens were triggered by the latest data. — →C1 →C2 →C3

## Bullish and bearish findings

**Bullish**
- Revenue grew 12.0% in FY2025. (C1)
- FY2025 net margin was 10.4% on a gross margin of 60.0%. (C2)
- Free cash flow was $167.0M in FY2025, 104.4% of net income. (C3)
- In the latest reported quarter (Q3 ending 2026-09-30), revenue was up 10.2% on the same quarter a year earlier. (C7)
- Long-term debt was 0.3x equity at the end of FY2025. (C13)
- Leverage appears modest. (C14)
- Management: We added 140 net new customers this quarter and our largest customer is now below 9% of revenue. (C19)

**Bearish**
- Revenue growth slowed compared with the prior year. (C5)
- The share price return over 2025-12-22 to 2026-12-18 was 0.0%. (C16)
- Management: We expect data-centre costs to stay elevated through the first half of next year while we migrate regions. (C20)
- Management: Gross margin was pressured by hosting costs. (C21)

## Calculations used

| Metric | Value | Formula | Sources |
|---|---|---|---|
| `revenue_growth_fy2024` | 15.0% | (Revenue FY2024 - Revenue FY2023) / Revenue FY2023 | [5] [8] |
| `gross_margin_fy2024` | 61.0% | Gross profit FY2024 / Revenue FY2024 | [8] |
| `revenue_growth_fy2025` | 12.0% | (Revenue FY2025 - Revenue FY2024) / Revenue FY2024 | [7] [8] |
| `net_income_growth_fy2025` | 3.1% | (Net income FY2025 - Net income FY2024) / Net income FY2024 | [7] [8] |
| `gross_margin_fy2025` | 60.0% | Gross profit FY2025 / Revenue FY2025 | [7] |
| `operating_margin_fy2025` | 14.0% | Operating income FY2025 / Revenue FY2025 | [7] |
| `net_margin_fy2025` | 10.4% | Net income FY2025 / Revenue FY2025 | [7] |
| `free_cash_flow_fy2025` | $167.0M | Cash from operations FY2025 - Capital expenditures FY2025 | [7] |
| `fcf_conversion_fy2025` | 104.4% | Free cash flow FY2025 / Net income FY2025 | [7] |
| `return_on_equity_fy2025` | 11.5% | Net income FY2025 / Stockholders' equity FY2025 | [7] |
| `debt_to_equity_fy2025` | 0.3x | Long-term debt FY2025 / Stockholders' equity FY2025 | [7] |
| `cash_to_debt_fy2025` | 0.8x | Cash and equivalents FY2025 / Long-term debt FY2025 | [7] |
| `revenue_growth_latest_quarter_yoy` | 10.2% | (Revenue Q3 ending 2026-09-30 - Revenue same quarter prior year) / Revenue same quarter prior year | [6] |
| `price_return_period` | 0.0% | last_close / first_close - 1 | [2] |
| `volatility_annualized` | 27.6% | stdev(ln(close_t / close_t-1)) * sqrt(252) | [2] |
| `max_drawdown` | -20.3% | min(close / running_max(close) - 1) | [2] |
| `pe_ratio` | 30.2x | last_close / diluted EPS FY2025 | [2] [7] |

## Critic verification

2 review round(s). Final round: 24/24 claims verified (100%).

- Revision 0: C1 unsupported: numbers not found in the cited sources: ['25.0%'] (fixed in a later revision)

## Sources

1. [DEMO DATA] [EV-ERL-7014d8a55e] DEMO 8-K — Q3 FY2026 earnings press release (8-K Exhibit 99.1), filed 2026-10-29, Q3 FY2026 <demo://sec/8-K/2026-10-29/ex99-1>
2. [DEMO DATA] [EV-MKT-4da1e828e8] DEMO — Daily price history (synthetic), period ending 2026-12-18 <demo://market/daily-prices>
3. [DEMO DATA] [EV-TRN-c3f41afe42] DEMO — Q3 FY2026 earnings call: CEO prepared remarks, filed 2026-10-29, Q3 FY2026 <demo://transcripts/Q3FY2026/ceo>
4. [DEMO DATA] [EV-TRN-c5b2c7f871] DEMO — Q3 FY2026 earnings call: CFO remarks, filed 2026-10-29, Q3 FY2026 <demo://transcripts/Q3FY2026/cfo>
5. [DEMO DATA] [EV-XBRL-117f2fb502] DEMO 10-K — XBRL financial data, 10-K FY2023, filed 2024-02-23, FY2023 <demo://xbrl/10-K/FY2023>
6. [DEMO DATA] [EV-XBRL-29ec8863d3] DEMO 10-Q — XBRL financial data, 10-Q Q3 FY2026, filed 2026-11-05, Q3 FY2026 <demo://xbrl/10-Q/Q3FY2026>
7. [DEMO DATA] [EV-XBRL-931814cdbc] DEMO 10-K — XBRL financial data, 10-K FY2025, filed 2026-02-20, FY2025 <demo://xbrl/10-K/FY2025>
8. [DEMO DATA] [EV-XBRL-ef14e9b216] DEMO 10-K — XBRL financial data, 10-K FY2024, filed 2025-02-21, FY2024 <demo://xbrl/10-K/FY2024>

---
*This memo is an automated research summary for educational purposes only. It is not investment advice, not a recommendation to buy, sell or hold any security, and does not account for any individual's circumstances. Verify all figures against the cited sources.*
