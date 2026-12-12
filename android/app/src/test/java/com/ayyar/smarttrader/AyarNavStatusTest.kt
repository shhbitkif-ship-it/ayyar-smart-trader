package com.ayyar.smarttrader

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Test
import java.time.Instant

class AyarNavStatusTest {
    private val now = 1_800_000_000_000L

    private fun payload(
        symbol: String = "AYAR",
        quoteOffsetSeconds: Long = 0,
        navOffsetSeconds: Long = 0,
        relayOffsetSeconds: Long = 0,
        status: String = "LIVE",
        navValues: Boolean = true,
        includeSafetyFlags: Boolean = true
    ): String {
        val quoteAt = Instant.ofEpochMilli(now - quoteOffsetSeconds * 1000).toString()
        val navAt = Instant.ofEpochMilli(now - navOffsetSeconds * 1000).toString()
        val retrievedAt = Instant.ofEpochMilli(now - relayOffsetSeconds * 1000).toString()
        return JSONObject().apply {
            put("symbol", symbol)
            put("source", "TSETMC")
            put("ins_code", "1234567890")
            put("market_data_role", "DISPLAY_ONLY")
            put("status", status)
            put("currency_unit", "RIAL")
            put("quote_at", quoteAt)
            put("nav_at", navAt)
            put("retrieved_at", retrievedAt)
            if (navValues) {
                put("redemption_nav", 1250000)
                put("subscription_nav", 1260000)
            }
            if (includeSafetyFlags) {
                put("signal_eligible", false)
                put("execution_enabled", false)
            }
        }.toString()
    }

    @Test
    fun acceptsFreshAlignedAyarNavAsStatusOnly() {
        val result = parseAyarNavStatus(payload(), now)
        assertEquals("داده تازه؛ صرفاً تشخیصی", result.label)
        assertEquals(0L, result.ageSeconds)
        assertEquals(false, result.note.contains("1250000"))
    }

    @Test
    fun rejectsStaleNav() {
        assertEquals(AyarNavUi.unavailable(),
            parseAyarNavStatus(payload(navOffsetSeconds = 1201), now))
    }

    @Test
    fun rejectsMisalignedQuoteAndNav() {
        assertEquals(AyarNavUi.unavailable(),
            parseAyarNavStatus(payload(navOffsetSeconds = 301), now))
    }

    @Test
    fun rejectsWrongInstrumentAndMissingNavValues() {
        assertEquals(AyarNavUi.unavailable(),
            parseAyarNavStatus(payload(symbol = "TALA"), now))
        assertEquals(AyarNavUi.unavailable(),
            parseAyarNavStatus(payload(navValues = false), now))
    }

    @Test
    fun partialRelayWithCompleteFreshNavRemainsDiagnosticOnly() {
        val result = parseAyarNavStatus(payload(status = "PARTIAL"), now)
        assertEquals("داده تازه؛ صرفاً تشخیصی", result.label)
        assertEquals(false, result.note.contains("خرید"))
    }

    @Test
    fun partialRelayWithoutNavIsUnavailable() {
        assertEquals(AyarNavUi.unavailable(),
            parseAyarNavStatus(payload(status = "PARTIAL", navValues = false), now))
    }

    @Test
    fun rejectsPayloadWhenSafetyFlagsAreMissing() {
        assertEquals(AyarNavUi.unavailable(),
            parseAyarNavStatus(payload(includeSafetyFlags = false), now))
    }

    @Test
    fun rejectsStaleRelayCapture() {
        assertEquals(AyarNavUi.unavailable(),
            parseAyarNavStatus(payload(relayOffsetSeconds = 901), now))
    }
}
