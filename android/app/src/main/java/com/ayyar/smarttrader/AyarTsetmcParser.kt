package com.ayyar.smarttrader

import org.json.JSONArray
import org.json.JSONObject
import java.time.LocalDateTime

internal data class ParsedTsetmcQuote(val price: Double, val tradedAt: LocalDateTime)

internal object AyarTsetmcParser {
    const val CONFIRMED_INS_CODE = "34144395039913458"

    fun findAyarInstrument(payload: Any): String {
        val rows = when (payload) {
            is JSONArray -> payload
            is JSONObject -> payload.optJSONArray("instrumentSearch")
                ?: payload.optJSONArray("instrumentsearch")
                ?: throw IllegalArgumentException("TSETMC instrument-search array missing")
            else -> throw IllegalArgumentException("Unsupported TSETMC instrument-search payload")
        }
        val matches = (0 until rows.length()).mapNotNull { index ->
            rows.optJSONObject(index)?.takeIf { row ->
                normalizeName(row.optString("lVal18AFC")) == "عیار"
            }
        }
        require(matches.size == 1) { "TSETMC AYAR identity is missing or ambiguous" }
        val code = matches.single().optString("insCode")
        require(code == CONFIRMED_INS_CODE) { "TSETMC AYAR instrument code mismatch" }
        return code
    }

    fun isTradableMarketState(value: String): Boolean = normalizeName(value) == "مجاز"

    fun parseLiveQuote(root: JSONObject): ParsedTsetmcQuote {
        val quote = root.optJSONObject("closingPriceInfo")
            ?: throw IllegalArgumentException("TSETMC live quote payload missing")
        require(quote.optString("insCode") == CONFIRMED_INS_CODE) { "TSETMC live quote instrument code mismatch" }
        val price = quote.optDouble("pDrCotVal", Double.NaN)
        require(price.isFinite() && price > 0.0) { "TSETMC live quote price invalid" }
        return ParsedTsetmcQuote(price, parseTimestamp(quote.optInt("dEven", 0), quote.optInt("hEven", -1)))
    }

    fun parseDailyClose(root: JSONObject): ParsedTsetmcQuote {
        val close = root.optJSONObject("closingPriceDaily")
            ?: throw IllegalArgumentException("TSETMC daily-close payload missing")
        require(close.optString("insCode") == CONFIRMED_INS_CODE) { "TSETMC daily-close instrument code mismatch" }
        val price = close.optDouble("pClosing", Double.NaN)
        require(price.isFinite() && price > 0.0) { "TSETMC daily closing price invalid" }
        return ParsedTsetmcQuote(price, parseTimestamp(close.optInt("dEven", 0), close.optInt("hEven", -1)))
    }

    private fun normalizeName(value: String): String =
        value.replace("ي", "ی").replace("ى", "ی").replace("ك", "ک").trim()

    private fun parseTimestamp(date: Int, time: Int): LocalDateTime {
        val dateText = date.toString()
        require(dateText.length == 8 && time in 0..235959) { "TSETMC timestamp invalid" }
        val hour = time / 10000
        val minute = (time / 100) % 100
        val second = time % 100
        require(hour < 24 && minute < 60 && second < 60) { "TSETMC timestamp invalid" }
        return LocalDateTime.of(dateText.substring(0, 4).toInt(), dateText.substring(4, 6).toInt(),
            dateText.substring(6, 8).toInt(), hour, minute, second)
    }
}
