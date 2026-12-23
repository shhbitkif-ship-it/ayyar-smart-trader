# Ayyar AI Council Architecture

## Status

Design-only proposal. This document does not enable signals, trading, external model calls, or production deployment.

## Product constraints

- Primary instrument: Iranian gold ETF AYAR (عیار), identified only by the verified TSETMC instrument code already maintained by the application.
- Iranian reference prices and global XAU/USD are context/research feeds only. They must never be substituted for an AYAR executable quote or AYAR OHLC candles.
- No paid subscriptions, paid model APIs, API keys, or mandatory external AI services.
- Missing, stale, inconsistent, or unverified market data must result in WAIT / NO_TRADE.
- No agent may place orders, enable execution, or bypass the deterministic risk/data-quality gates.
- Changes are developed on isolated branches and require CI plus explicit human approval before merge or deployment.

## Architecture principle

The Council is an advisory orchestration layer around deterministic, testable analysis modules. It is not a collection of autonomous agents with independent network access. Runtime market decisions must not depend on a hosted LLM being available.

The existing FastAPI backend and Cloudflare Worker remain the service boundary. The first implementation should reuse the current Python standard library, Pydantic, existing market-data adapters, and existing tests. Do not add a model SDK or new paid dependency.

## Roles

### Runtime market-analysis roles

1. **Data Integrity Auditor** — checks instrument identity, source attribution, timestamps, freshness, sequence order, OHLC consistency, duplicate records, and gaps. It can veto all downstream analysis.
2. **Technical Analyst** — computes deterministic trend, momentum, volatility, and support/resistance features only from validated AYAR data. It returns WAIT when validated AYAR OHLC is unavailable.
3. **Microstructure Analyst** — describes order-book depth, spread, imbalance, and trade-tape observations. Untimestamped or stale snapshots are marked observational only and cannot authorize a trade.
4. **Strategy Evaluator** — compares pre-registered strategy rules on the same validated dataset, including fees, spread, slippage, out-of-sample and walk-forward results. It cannot tune parameters on the evaluation window.
5. **Risk Auditor** — independently checks proposed entry/stop/target geometry, position risk, daily loss, drawdown, portfolio exposure, and instrument/contract assumptions.
6. **Independent Challenger** — attempts to falsify the proposed direction by listing missing evidence, contradictory features, and failure conditions. It is a veto/review role, not a second source of prices.
7. **Council Coordinator** — combines the structured outputs, preserves disagreements, and produces an explainable WAIT/BUY-candidate/SELL-candidate result. It cannot override a veto.

### Engineering and release roles (offline CI)

- **Code Reviewer** checks diffs, boundaries, error handling, and maintainability.
- **Security Reviewer** checks secrets, permissions, input validation, dependency changes, and unsafe network paths.
- **Test Auditor** checks unit, integration, regression, and production read-only smoke tests.
- These roles run during development/CI, not in the live trading decision path.

## Data flow

1. Market adapters fetch data and attach source, instrument ID, source timestamp, retrieval timestamp, unit, and status.
2. Data Integrity Auditor validates identity and quality.
3. If validation fails, the Council returns WAIT immediately; other analysts may provide diagnostics but no directional candidate.
4. Technical, microstructure, and strategy roles analyze the same immutable snapshot.
5. Risk Auditor and Independent Challenger evaluate the candidate independently.
6. Coordinator creates a signed-by-content (hash-linked) audit record with inputs, outputs, rule version, and veto reasons.
7. The existing deterministic Decision Gate is the only component allowed to emit a user-visible candidate. Execution remains disabled.

## Standard agent result contract

Each role returns a schema-validated object containing:

- `agent_id`, `agent_version`, `instrument`, and `timeframe`
- `source_ids`, `source_timestamps`, and `retrieved_at`
- `data_status`: LIVE, PARTIAL, STALE, HISTORICAL, DISPLAY_ONLY, or UNAVAILABLE
- `assessment`: structured features and observations (not free-form claims alone)
- `candidate`: BUY, SELL, WAIT, or NOT_APPLICABLE
- `blockers`: explicit machine-readable veto reasons
- `explanation`: short human-readable rationale
- `reproducibility`: strategy/rule version and input snapshot hash

A confidence score must not be presented as a probability of profit. If retained for ranking research candidates, its definition and calibration must be explicit.

## Decision policy

- Data-integrity veto has absolute priority.
- Any missing AYAR instrument identity, verified quote/candle provenance, or freshness requirement forces WAIT.
- A majority vote cannot override a failed data, risk, or security gate.
- Disagreement between directional analysts forces WAIT until resolved by new evidence or a separately tested rule.
- BUY/SELL candidates require pre-registered strategy agreement, independent challenge clearance, and risk clearance.
- The Council is advisory only. No broker integration or automatic order path is part of this design.

## Cost and dependency policy

- No outbound LLM/API calls in production.
- No paid model or data service.
- Local deterministic Python modules are the first-line agents.
- Optional free web chat models may be used manually for code review or research; their output is untrusted commentary and must be checked against repository code, tests, and authoritative data.
- Any future local model must be optional, offline-capable, resource-bounded, and excluded from the safety-critical decision gate unless independently validated.
- Do not add dependencies until an actual requirement and free licensing/maintenance status are reviewed.

## Observability and evaluation

For each Council run, record:
- input snapshot hash and market-data provenance;
- each role's version, result, latency, and veto reasons;
- final decision and exact gate that allowed or blocked it;
- later outcome labels only after the outcome window closes.

Evaluate each analyst independently and the Council as a whole using chronological out-of-sample and walk-forward tests. Track false positives, missed setups, expectancy after realistic costs, maximum drawdown, stability by market regime, data rejection rates, and disagreement frequency. Never use in-sample win rate alone as evidence of quality.

## Implementation phases

1. **Architecture and contracts** — this document; no runtime behavior change.
2. **Data Integrity Auditor** — pure functions and fixtures for identity, freshness, units, timestamps, OHLC and gap checks.
3. **Structured analyst modules** — technical, microstructure, and strategy outputs using immutable validated snapshots.
4. **Risk Auditor and Challenger** — independent veto checks and disagreement reporting.
5. **Coordinator and audit trail** — deterministic aggregation with WAIT-first behavior.
6. **Shadow evaluation** — compare Council output with existing logic without changing the app's displayed decision.
7. **Controlled UI integration** — only after tests, data validation, and human approval; no order execution.

## Explicit non-goals

- No merge or deployment of the existing Android PR as part of this design task.
- No automatic trading.
- No paid API, API secret, or hosted model dependency.
- No treating global XAU/USD or general Iranian gold reference quotes as AYAR trade prices.
- No synthetic candles, interpolated gaps, guessed NAV, or guessed exchange timestamps.
