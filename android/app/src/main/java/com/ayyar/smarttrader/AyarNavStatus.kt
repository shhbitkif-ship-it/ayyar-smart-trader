package com.ayyar.smarttrader

import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import java.time.Instant

data class AyarNavUi(
    val label: String,
    val note: String,
    val ageSeconds: Long?
) {
    companion object {
        fun unavailable() = AyarNavUi(
            label = "در انتظار تأیید",
            note = "داده تازه و هم‌زمان NAV برای نماد عیار دریافت نشد؛ هیچ حبابی نمایش داده نمی‌شود.",
            ageSeconds = null
        )
    }
}

/**
 * NAV is deliberately status-only. TSETMC field meaning and NAV unit have not
 * been independently verified, so this parser never exposes NAV values or
 * calculates a premium/discount for the Android UI.
 */
internal fun parseAyarNavStatus(payload: String, nowEpochMillis: Long): AyarNavUi {
    return try {
        val root = JSONObject(payload)
        val status = root.optString("status", "")
        val source = root.optString("source", "")
        val insCode = root.optString("ins_code", "")
        val role = root.optString("market_data_role", "")
        if (root.optString("symbol", "") != "AYAR" ||
            !insCode.matches(Regex("\\d{8,20}")) ||
            source !in setOf("TSETMC", "TSETMC_GITHUB_ACTIONS_RELAY") ||
            role != "DISPLAY_ONLY" ||
            status !in setOf("LIVE", "PARTIAL") ||
            root.optString("currency_unit", "") != "RIAL" ||
            !root.has("execution_enabled") || root.opt("execution_enabled") != false ||
            !root.has("signal_eligible") || root.opt("signal_eligible") != false
        ) return AyarNavUi.unavailable()

        val redemptionNav = root.optDouble("redemption_nav", Double.NaN)
        val subscriptionNav = root.optDouble("subscription_nav", Double.NaN)
        if (!redemptionNav.isFinite() || redemptionNav <= 0.0 ||
            !subscriptionNav.isFinite() || subscriptionNav <= 0.0
        ) return AyarNavUi.unavailable()

        val retrievedAt = runCatching {
            Instant.parse(root.optString("retrieved_at")).toEpochMilli()
        }.getOrNull() ?: return AyarNavUi.unavailable()
        val relayAge = (nowEpochMillis - retrievedAt) / 1000
        if (relayAge !in -30L..900L) return AyarNavUi.unavailable()

        val quoteAt = runCatching {
            Instant.parse(root.optString("quote_at")).toEpochMilli()
        }.getOrNull() ?: return AyarNavUi.unavailable()
        val navAt = runCatching {
            Instant.parse(root.optString("nav_at")).toEpochMilli()
        }.getOrNull() ?: return AyarNavUi.unavailable()

        val quoteAge = (nowEpochMillis - quoteAt) / 1000
        val navAge = (nowEpochMillis - navAt) / 1000
        if (quoteAge !in -30L..1200L || navAge !in -30L..1200L ||
            kotlin.math.abs(quoteAt - navAt) > 5 * 60 * 1000L
        ) return AyarNavUi.unavailable()

        val ageLabel = if (navAge < 60) "کمتر از یک دقیقه قبل"
            else "حدود ${navAge / 60} دقیقه قبل"
        AyarNavUi(
            label = "داده تازه؛ صرفاً تشخیصی",
            note = "زمان NAV: $ageLabel. واحد و تفسیر NAV هنوز مستقلاً تأیید نشده؛ حباب محاسبه نمی‌شود.",
            ageSeconds = navAge.coerceAtLeast(0)
        )
    } catch (_: Exception) {
        AyarNavUi.unavailable()
    }
}

internal fun fetchAyarNavStatus(): AyarNavUi {
    val connection = URL(BuildConfig.API_BASE_URL + "/v1/market/ayar/snapshot")
        .openConnection() as HttpURLConnection
    connection.requestMethod = "GET"
    connection.connectTimeout = 8000
    connection.readTimeout = 10000
    try {
        if (connection.responseCode !in 200..299) return AyarNavUi.unavailable()
        val payload = connection.inputStream.bufferedReader().use { it.readText() }
        return parseAyarNavStatus(payload, System.currentTimeMillis())
    } finally {
        connection.disconnect()
    }
}
