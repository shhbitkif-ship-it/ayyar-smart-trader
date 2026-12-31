"""Fail-closed identity gate for the AYAR gold ETF.

The ISIN is cross-checked against public instrument reference sources, but the
production adapter must still verify the complete identity against TSETMC/IME
reference payloads before enabling any data pipeline.
"""
from __future__ import annotations

from dataclasses import dataclass
import unicodedata

AYAR_SYMBOL = "عیار"
AYAR_ISIN = "IRTKMOFD0001"
AYAR_FUND_NAME = "صندوق طلای عیار مفید"


@dataclass(frozen=True)
class InstrumentIdentity:
    symbol: str
    isin: str
    instrument_name: str


def _normalize(value: str) -> str:
    value = unicodedata.normalize("NFKC", value or "")
    return " ".join(value.replace("ي", "ی").replace("ك", "ک").split())


def validate_ayar_identity(identity: InstrumentIdentity | None) -> str | None:
    """Return a blocker reason; never infer identity from symbol text alone."""
    if identity is None:
        return "AYAR_INSTRUMENT_IDENTITY_MISSING"
    if not isinstance(identity, InstrumentIdentity):
        return "AYAR_INSTRUMENT_IDENTITY_INVALID"
    if not all(isinstance(value, str) and value.strip() for value in (
        identity.symbol, identity.isin, identity.instrument_name
    )):
        return "AYAR_INSTRUMENT_IDENTITY_INCOMPLETE"
    if _normalize(identity.symbol) != AYAR_SYMBOL:
        return "INSTRUMENT_SYMBOL_MISMATCH"
    if identity.isin.strip().upper() != AYAR_ISIN:
        return "INSTRUMENT_ISIN_MISMATCH"
    if _normalize(identity.instrument_name) != AYAR_FUND_NAME:
        return "INSTRUMENT_NAME_MISMATCH"
    return None
