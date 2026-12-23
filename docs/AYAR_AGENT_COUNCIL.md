# AYAR Analysis Agent Council

The AYAR signal path is implemented as a deterministic, free, local-to-Worker specialist council. It does not call paid LLM APIs and does not send market data to an external AI service.

Endpoint: `GET /v1/signals/ayar/latest`

## Agents

1. **Data Quality Agent** — verifies exact AYAR instrument identity, live TSETMC snapshot status, quote/NAV timestamp freshness, and at least 60 valid, ordered daily closes.
2. **Technical Analysis Agent** — evaluates daily EMA20/EMA50 trend and RSI(14). Its output is a technical candidate, not an authorized trade.
3. **Liquidity Agent** — checks configured spread and order-book depth limits. Verified daily turnover is mandatory; a trade-tape sample or unverified provider field is not substituted.
4. **NAV & Premium Agent** — checks premium/discount against redemption NAV with a configurable maximum absolute deviation.
5. **Risk Manager Agent** — enforces the risk ceiling and requires a valid technical setup and live price.
6. **Council Coordinator** — returns BUY/SELL only if every hard gate passes; otherwise returns NO_TRADE.

## Safety and data policy

- AYAR is the only instrument analyzed by this endpoint. XAUUSD signals are never copied or relabeled as AYAR.
- Price and NAV are sourced from TSETMC; daily history is TSETMC closing-price history, converted from rial to toman for analysis.
- Daily history is not intraday OHLC. The engine is therefore a daily-timeframe research signal, not a scalping engine.
- Missing, stale, ambiguous, malformed, or insufficient data blocks a directional signal.
- Liquidity thresholds must be explicitly configured. Verified daily turnover must be available; otherwise the liquidity agent blocks the signal.
- All outputs are analysis-only and `execution_enabled=false`. Paper-only mode remains in force; no broker order endpoint is called.
- The default maximum absolute NAV premium is 1.5%; operators may tighten it using `AYAR_MAX_ABS_NAV_PREMIUM_PCT`.
- Configure `AYAR_MAX_SPREAD_BPS`, `AYAR_MIN_BID_DEPTH_RIAL`, and `AYAR_MIN_ASK_DEPTH_RIAL` before the liquidity agent can pass.

## Next validation work

- Confirm the TSETMC quote/NAV timestamp behavior during live Tehran trading hours.
- Identify a trustworthy, semantically documented daily traded-value field before enabling liquidity approval.
- Build an AYAR-specific out-of-sample walk-forward report with fees and slippage.
- Keep signal approval blocked until these validations pass.
