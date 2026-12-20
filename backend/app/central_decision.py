"""Fail-closed central policy for research-only analyst reports.

The output is a watchlist classification, never a trading signal. Market-data
provenance must be supplied by an independent validator; analyst reports
cannot self-certify their own input data.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence


REQUIRED_ANALYSTS = {"trend", "momentum", "volatility", "volume"}


def _wait(reason: str, analysts: list[dict] | None = None) -> dict:
    return {
        "status": "WAIT",
        "classification": "WAIT",
        "reason": reason,
        "analysts": analysts or [],
        "decision_eligible": False,
        "signal_eligible": False,
        "execution_enabled": False,
    }


def evaluate_research_decision(
    market_report: Mapping | None,
    risk_report: Mapping | None,
    data_validation: Mapping | None,
) -> dict:
    """Combine four market reviewers, portfolio risk and an external data gate."""
    if not isinstance(market_report, Mapping):
        return _wait("Market analyst report is missing or invalid.")
    if not isinstance(risk_report, Mapping):
        return _wait("Portfolio risk report is missing or invalid.")
    if not isinstance(data_validation, Mapping):
        return _wait("Independent market-data validation is missing.")
    if market_report.get("status") != "RESEARCH_ONLY":
        return _wait("Market analyst report is not marked research-ready.")

    # The validator, not the analysts, must certify every required property.
    required_data_checks = (
        data_validation.get("symbol") == "AYAR",
        data_validation.get("symbol_verified") is True,
        data_validation.get("source_verified") is True,
        data_validation.get("freshness_verified") is True,
        data_validation.get("price_unit_verified") is True,
        data_validation.get("ohlc_verified") is True,
    )
    if not all(required_data_checks):
        return _wait("AYAR identity, source, freshness, price unit or OHLC validation is not fully verified.")

    analysts = market_report.get("analysts")
    if (
        not isinstance(analysts, Sequence)
        or isinstance(analysts, (str, bytes))
        or len(analysts) != len(REQUIRED_ANALYSTS)
    ):
        return _wait("Market analyst results are missing, duplicated or malformed.")
    by_name = {
        item.get("analyst"): item
        for item in analysts
        if isinstance(item, Mapping) and isinstance(item.get("analyst"), str)
    }
    if set(by_name) != REQUIRED_ANALYSTS:
        return _wait("The four required independent market analysts are not all present.")
    if any(by_name[name].get("status") != "READY" for name in REQUIRED_ANALYSTS):
        return _wait("At least one market analyst is not ready.", list(analysts))

    trend = by_name["trend"].get("opinion")
    momentum = by_name["momentum"].get("opinion")
    volatility = by_name["volatility"].get("opinion")
    if trend not in {"BULLISH", "BEARISH"} or trend != momentum:
        return _wait("Trend and momentum do not provide the same directional opinion.", list(analysts))
    if volatility == "RISK_HIGH":
        return _wait("High volatility blocks even a research watch.", list(analysts))
    if volatility != "RISK_NORMAL":
        return _wait("Volatility state is unknown or unsupported.", list(analysts))
    if by_name["volume"].get("opinion") not in {"NORMAL", "ABOVE_AVERAGE", "BELOW_AVERAGE"}:
        return _wait("Volume confirmation is unavailable.", list(analysts))

    if (
        risk_report.get("status") != "READY"
        or risk_report.get("allowed_by_limits") is not True
        or risk_report.get("portfolio_inputs_verified") is not True
    ):
        return _wait("Portfolio risk is unavailable, unverified or a portfolio limit is breached.", list(analysts))

    classification = "WATCH_LONG" if trend == "BULLISH" else "WATCH_SHORT"
    return {
        "status": "RESEARCH_ONLY",
        "classification": classification,
        "reason": "All research checks passed. This is not a buy/sell signal and requires manual review.",
        "analysts": list(analysts),
        "portfolio_risk": {
            "status": risk_report.get("status"),
            "opinion": risk_report.get("opinion"),
            "portfolio_inputs_verified": True,
        },
        "data_validation": {
            "symbol": "AYAR",
            "symbol_verified": True,
            "source_verified": True,
            "freshness_verified": True,
            "price_unit_verified": True,
            "ohlc_verified": True,
        },
        "decision_eligible": False,
        "signal_eligible": False,
        "execution_enabled": False,
    }
