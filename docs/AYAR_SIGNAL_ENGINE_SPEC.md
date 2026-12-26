# AYAR-specific analysis and signal engine — research specification

## Scope and safety

- The only intended instrument is the Iranian gold ETF AYAR (عیار).
- This engine is separate from the existing XAU/USD strategy. XAU/USD, USD/IRT, 18k gold, other ETFs, and NAV context may explain the market but must never be substituted for AYAR candles or used as equivalent-instrument confirmation.
- This is a research specification. It does not authorize live signals, orders, or deployment. `execution_enabled` remains false.
- Until every data and strategy gate below passes, the public decision is `WAIT` / `NO_TRADE`, with no entry, stop, or target.

## Proposed analysis stack

| Layer | Initial research interval | Purpose |
|---|---:|---|
| Execution setup | 5 minutes | Identify a completed-bar setup without look-ahead |
| Trend confirmation | 15 minutes | Require directional alignment |
| Market regime | 60 minutes | Block range-bound, disorderly, or extreme-volatility conditions |
| Context only | Daily | Broad trend/context; never fill missing intraday data |

Initial candidate features (not yet calibrated): EMA 9/21/50, RSI 14, MACD 12/26/9, ATR 14, session VWAP, and volume relative to a rolling baseline. All features must be calculated from AYAR's own validated candles. No indicator is a standalone buy/sell trigger.

## Candidate decision logic

A research BUY candidate may be considered only when:
1. AYAR instrument identity is exact and the exchange session is confirmed open.
2. 5m, 15m, and 60m candles are completed, strictly ordered, gap-free for the evaluation window, and have verified source timestamps.
3. 5m trend/momentum is positive, 15m trend agrees, and 60m regime is tradeable.
4. Spread, displayed depth, recent traded value, and volume pass calibrated liquidity limits.
5. The quote, order book, trade tape, and NAV observations are time-aligned within instrument-specific tolerances.
6. No suspension, auction, price-limit lock, abnormal jump, or stale-data condition is present.

A SELL candidate is evaluated only against an existing paper position and the same valid market-data gates. It must not be interpreted as permission to short the ETF.

The first implementation should use a deterministic confluence score and explicit vetoes, not a model probability. Thresholds, weights, stop distance, and target multiple remain research parameters until walk-forward testing selects them. Never label a score as a probability.

## Risk and trade-plan research

- Model the actual AYAR trading fees, spread, slippage, tick size, lot size, and price limits before calculating net expectancy.
- Candidate initial risk ceiling: 0.5% of paper-account equity per trade; daily loss stop: 1.5%. These are conservative research defaults, not user-specific advice, and must remain configurable.
- Stops and targets must be rounded to verified exchange tick size and checked against price limits.
- If the estimated net reward/risk after all costs is below 1.5, return WAIT.
- A stop/target plan is never produced when any price, timestamp, cost, or market-state input is missing.

## Data acceptance gates — blockers today

1. Exact AYAR symbol/ISIN identity from the exchange source.
2. Several full trading sessions of exchange-timestamped intraday AYAR candles.
3. Historical trade completeness reconciled to official daily trade counts/volume/value; duplicates, cancellations, and missing records quantified.
4. Validated NAV units and publication timestamp, plus synchronized premium/discount calculation.
5. Exchange session calendar, holidays, halts, auctions, price limits, and tick/lot rules.
6. Order-book timestamp behavior and realistic spread/depth/liquidity checks.
7. Actual fee and slippage model.
8. Out-of-sample and walk-forward results across trending, ranging, and volatile periods, including costs and drawdown.

Current TSETMC quote, NAV, and microstructure endpoints are diagnostic/read-only and explicitly signal-ineligible. They do not yet satisfy the intraday history, completeness, or cost-model gates. Therefore the engine must currently return WAIT.

## Validation and release sequence

1. Implement pure, deterministic indicator and decision functions with unit tests for gaps, duplicates, stale bars, incomplete bars, market closure, missing NAV, poor liquidity, and invalid costs.
2. Add a separate AYAR research endpoint that accepts only server-verified AYAR data; never weaken the XAU/USD path.
3. Replay verified historical sessions and run walk-forward/out-of-sample tests. Do not fill or interpolate missing candles.
4. Publish diagnostics and paper-only candidate signals only after data gates pass; keep live execution disabled.
5. Require explicit review before any future change to signal eligibility or execution policy.

## Current status

`WAIT` is the only permitted AYAR decision. No validated AYAR-specific intraday candle pipeline or complete cost model has been accepted yet. This specification intentionally does not generate BUY/SELL signals or claim that a profitable strategy has been found.
