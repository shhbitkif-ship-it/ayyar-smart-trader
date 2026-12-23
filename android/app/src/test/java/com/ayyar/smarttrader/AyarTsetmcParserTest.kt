package com.ayyar.smarttrader

import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertThrows
import org.junit.Test
import java.time.LocalDateTime

class AyarTsetmcParserTest {
    private fun instrument(name: String = "عيار", code: String = AyarTsetmcParser.CONFIRMED_INS_CODE) =
        JSONObject().put("lVal18AFC", name).put("insCode", code)

    @Test fun findsConfirmedInstrumentInArrayPayload() {
        val payload = JSONArray().put(instrument("صندوق طلا")).put(instrument())
        assertEquals(AyarTsetmcParser.CONFIRMED_INS_CODE, AyarTsetmcParser.findAyarInstrument(payload))
    }

    @Test fun findsConfirmedInstrumentInObjectPayload() {
        val payload = JSONObject().put("instrumentSearch", JSONArray().put(instrument()))
        assertEquals(AyarTsetmcParser.CONFIRMED_INS_CODE, AyarTsetmcParser.findAyarInstrument(payload))
    }

    @Test fun normalizesArabicYehBeforeMatching() {
        val payload = JSONArray().put(instrument("عيار"))
        assertEquals(AyarTsetmcParser.CONFIRMED_INS_CODE, AyarTsetmcParser.findAyarInstrument(payload))
    }

    @Test fun rejectsWrongInstrumentCode() {
        assertThrows(IllegalArgumentException::class.java) {
            AyarTsetmcParser.findAyarInstrument(JSONArray().put(instrument(code = "123456789")))
        }
    }

    @Test fun rejectsAmbiguousInstrumentSearch() {
        assertThrows(IllegalArgumentException::class.java) {
            AyarTsetmcParser.findAyarInstrument(JSONArray().put(instrument()).put(instrument()))
        }
    }

    @Test fun acceptsOnlyExactTradableMarketState() {
        assertEquals(true, AyarTsetmcParser.isTradableMarketState("مجاز"))
        assertEquals(true, AyarTsetmcParser.isTradableMarketState(" مجاز "))
        assertEquals(false, AyarTsetmcParser.isTradableMarketState(""))
        assertEquals(false, AyarTsetmcParser.isTradableMarketState("غیرمجاز"))
        assertEquals(false, AyarTsetmcParser.isTradableMarketState("ممنوع-متوقف"))
        assertEquals(false, AyarTsetmcParser.isTradableMarketState("مجاز-متوقف"))
        assertEquals(false, AyarTsetmcParser.isTradableMarketState("مجاز-محفوظ"))
    }

    @Test fun parsesLiveQuoteOnlyForConfirmedInstrument() {
        val root = JSONObject().put("closingPriceInfo", JSONObject()
            .put("insCode", AyarTsetmcParser.CONFIRMED_INS_CODE)
            .put("pDrCotVal", 652807.0).put("dEven", 20261221).put("hEven", 175959))
        val quote = AyarTsetmcParser.parseLiveQuote(root)
        assertEquals(652807.0, quote.price, 0.0)
        assertEquals(LocalDateTime.of(2026, 12, 21, 17, 59, 59), quote.tradedAt)
    }

    @Test fun parsesDailyCloseSeparatelyFromLiveQuote() {
        val root = JSONObject().put("closingPriceDaily", JSONObject()
            .put("insCode", AyarTsetmcParser.CONFIRMED_INS_CODE)
            .put("pClosing", 653050.0).put("dEven", 20261221).put("hEven", 175959))
        val quote = AyarTsetmcParser.parseDailyClose(root)
        assertEquals(653050.0, quote.price, 0.0)
        assertEquals(LocalDateTime.of(2026, 12, 21, 17, 59, 59), quote.tradedAt)
    }

    @Test fun rejectsWrongCodeAndInvalidPriceInQuotePayloads() {
        val wrongCode = JSONObject().put("closingPriceInfo", JSONObject()
            .put("insCode", "123456789").put("pDrCotVal", 10).put("dEven", 20261221).put("hEven", 120000))
        assertThrows(IllegalArgumentException::class.java) { AyarTsetmcParser.parseLiveQuote(wrongCode) }

        val zeroPrice = JSONObject().put("closingPriceDaily", JSONObject()
            .put("insCode", AyarTsetmcParser.CONFIRMED_INS_CODE)
            .put("pClosing", 0).put("dEven", 20261221).put("hEven", 120000))
        assertThrows(IllegalArgumentException::class.java) { AyarTsetmcParser.parseDailyClose(zeroPrice) }
    }

    @Test fun rejectsInvalidTimestamps() {
        val root = JSONObject().put("closingPriceInfo", JSONObject()
            .put("insCode", AyarTsetmcParser.CONFIRMED_INS_CODE)
            .put("pDrCotVal", 652807).put("dEven", 20261221).put("hEven", 126099))
        assertThrows(IllegalArgumentException::class.java) { AyarTsetmcParser.parseLiveQuote(root) }
    }
}
