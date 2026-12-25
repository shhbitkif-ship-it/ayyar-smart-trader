from app.instrument_identity import InstrumentIdentity, validate_ayar_identity


def valid_identity():
    return InstrumentIdentity("عیار", "IRTKMOFD0001", "صندوق طلای عیار مفید")


def test_accepts_exact_ayar_identity():
    assert validate_ayar_identity(valid_identity()) is None


def test_rejects_missing_identity():
    assert validate_ayar_identity(None) == "AYAR_INSTRUMENT_IDENTITY_MISSING"


def test_rejects_symbol_only_identity():
    identity = InstrumentIdentity("عیار", "", "صندوق طلای عیار مفید")
    assert validate_ayar_identity(identity) == "AYAR_INSTRUMENT_IDENTITY_INCOMPLETE"


def test_rejects_wrong_symbol():
    identity = InstrumentIdentity("نماد دیگر", "IRTKMOFD0001", "صندوق طلای عیار مفید")
    assert validate_ayar_identity(identity) == "INSTRUMENT_SYMBOL_MISMATCH"


def test_rejects_wrong_isin():
    identity = InstrumentIdentity("عیار", "IRTKMOFD9999", "صندوق طلای عیار مفید")
    assert validate_ayar_identity(identity) == "INSTRUMENT_ISIN_MISMATCH"


def test_rejects_wrong_fund_name():
    identity = InstrumentIdentity("عیار", "IRTKMOFD0001", "نام صندوق نامعتبر")
    assert validate_ayar_identity(identity) == "INSTRUMENT_NAME_MISMATCH"


def test_normalizes_arabic_y and_kaf_and_whitespace():
    identity = InstrumentIdentity("عيار", "irtkmofd0001", "صندوق  طلای مفید")
    # The normalized name intentionally must still match the exact canonical fund name.
    assert validate_ayar_identity(identity) == "INSTRUMENT_NAME_MISMATCH"


def test_normalizes_arabic_symbol_characters():
    identity = InstrumentIdentity("عيار", "IRTKMOFD0001", "صندوق طلای عیار مفید")
    assert validate_ayar_identity(identity) is None
