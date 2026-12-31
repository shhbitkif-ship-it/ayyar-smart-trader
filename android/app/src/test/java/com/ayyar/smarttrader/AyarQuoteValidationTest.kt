package com.ayyar.smarttrader

import java.time.Instant
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertNotNull
import org.junit.Test

class AyarQuoteValidationTest {
    private val now = Instant.parse("2026-12-31T15:31:00Z")

    private fun evaluate(
        code: String = "34144395039913458",
        quoteCode: String = code,
        price: Double = 6543210.0,
        date: Long = 20261231L,
        time: Long = 190000L,
        state: String = "مجاز"
    ) = AyarQuoteValidation.evaluate(
        instrumentCode = code,
        quoteInstrumentCode = quoteCode,
        lastPriceRial = price,
        dateValue = date,
        timeValue = time,
        instrumentState = state,
        now = now
    )

    @Test fun acceptsFreshVerifiedAyarQuoteAndConvertsRialToToman() {
        val result = evaluate()
        assertEquals("LIVE", result.status)
        assertEquals(654321.0, result.priceToman!!, 0.0001)
        assertNotNull(result.exchangeTimestamp)
    }

    @Test fun rejectsWrongInstrumentAndMismatchedQuoteIdentity() {
        assertEquals("UNAVAILABLE", evaluate(code = "11111111111111111").status)
        assertEquals("UNAVAILABLE", evaluate(quoteCode = "11111111111111111").status)
    }

    @Test fun rejectsInvalidOrNonFinitePrices() {
        assertEquals("UNAVAILABLE", evaluate(price = 0.0).status)
        assertEquals("UNAVAILABLE", evaluate(price = -1.0).status)
        assertEquals("UNAVAILABLE", evaluate(price = Double.NaN).status)
        assertEquals("UNAVAILABLE", evaluate(price = Double.POSITIVE_INFINITY).status)
    }

    @Test fun rejectsInvalidDateAndClockValues() {
        assertEquals("UNAVAILABLE", evaluate(date = 20260230L).status)
        assertEquals("UNAVAILABLE", evaluate(date = 2026123L).status)
        assertEquals("UNAVAILABLE", evaluate(time = 236000L).status)
        assertEquals("UNAVAILABLE", evaluate(time = 126060L).status)
    }

    @Test fun marksOldAndFutureQuotesStaleWithoutExposingPrice() {
        val old = evaluate(time = 180000L)
        assertEquals("STALE", old.status)
        assertNull(old.priceToman)

        val future = evaluate(time = 193100L)
        assertEquals("STALE", future.status)
        assertNull(future.priceToman)
    }

    @Test fun requiresExplicitlyAllowedMarketState() {
        val stopped = evaluate(state = "ممنوع-متوقف")
        assertEquals("MARKET_STATE_UNKNOWN", stopped.status)
        assertNull(stopped.priceToman)

        val unknown = evaluate(state = "")
        assertEquals("MARKET_STATE_UNKNOWN", unknown.status)

        val explicitlyNotPermitted = evaluate(state = "غیرمجاز")
        assertEquals("MARKET_STATE_UNKNOWN", explicitlyNotPermitted.status)
        assertNull(explicitlyNotPermitted.priceToman)
    }

    @Test fun acceptsFreshQuoteAtAgeBoundaryAndRejectsBeyondIt() {
        assertEquals("LIVE", evaluate(time = 185800L).status)
        assertEquals("STALE", evaluate(time = 185759L).status)
    }
}
