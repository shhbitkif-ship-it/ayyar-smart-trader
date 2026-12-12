package com.ayyar.smarttrader

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test
import java.time.Instant

class AyarNavStatusTest {
    private val now = 1_800_000_000_000L

    private fun payload(
        symbol: String = "AYAR",
        quoteOffsetSeconds: Long = 0,
        navOffsetSeconds: Long = 0,
        status: String = "LIVE",
        navValues: Boolean = true
    ): String {
        val quoteAt = Instant.ofEpochMilli(now - quoteOffsetSeconds * 1000).toString()
        val navAt = Instant.ofEpochMilli(now - navOffsetSeconds * 1000).toString()
        val navFields = if (navValues) {
            "\"redemption_nav\": 1250000, \"subscription_nav\": 1260000,"
        } else ""
        return """
            {
              "symbol": "$symbol",
              "status": "$status",
              "currency_unit": "RIAL",
              "quote_at": "$quoteAt",
              "nav_at": "$navAt",
              $navFields
              "signal_eligible": false,
              "execution_enabled": false
            }
        """.trimIndent()
    }

    @Test
    fun acceptsFreshAlignedAyarNavAsStatusOnly() {
        val result = parseAyarNavStatus(payload(), now)
        assertEquals("داده تازه؛ صرفاً تشخیصی", result.label)
        assertEquals(0L, result.ageSeconds)
        // NAV numbers are intentionally never exposed by the UI model.
        assertEquals(false, result.note.contains("1250000"))
    }

    @Test
    fun rejectsStaleNav() {
        val result = parseAyarNavStatus(payload(navOffsetSeconds = 1201), now)
        assertEquals(AyarNavUi.unavailable(), result)
    }

    @Test
    fun rejectsMisalignedQuoteAndNav() {
        val result = parseAyarNavStatus(payload(navOffsetSeconds = 301), now)
        assertEquals(AyarNavUi.unavailable(), result)
    }

    @Test
    fun rejectsWrongInstrumentAndMissingNavValues() {
        assertEquals(AyarNavUi.unavailable(), parseAyarNavStatus(payload(symbol = "TALA"), now))
        assertEquals(AyarNavUi.unavailable(), parseAyarNavStatus(payload(navValues = false), now))
    }

    @Test
    fun partialRelayIsNeverPromotedToTradingSignal() {
        val result = parseAyarNavStatus(payload(status = "PARTIAL"), now)
        assertEquals("داده تازه؛ صرفاً تشخیصی", result.label)
    }
}
