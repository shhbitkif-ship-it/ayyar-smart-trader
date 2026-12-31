package com.ayyar.smarttrader

import java.time.DateTimeException
import java.time.Instant
import java.time.LocalDateTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.time.format.ResolverStyle
import java.util.Locale

data class AyarQuoteValidationResult(
    val status: String,
    val priceToman: Double?,
    val exchangeTimestamp: String?,
    val reason: String
)

object AyarQuoteValidation {
    private const val EXPECTED_INSTRUMENT_CODE = "34144395039913458"
    private val exchangeZone: ZoneId = ZoneId.of("Asia/Tehran")
    private val timestampFormatter = DateTimeFormatter
        .ofPattern("uuuuMMddHHmmss", Locale.US)
        .withResolverStyle(ResolverStyle.STRICT)

    fun evaluate(
        instrumentCode: String,
        quoteInstrumentCode: String,
        lastPriceRial: Double,
        dateValue: Long,
        timeValue: Long,
        instrumentState: String,
        now: Instant,
        maxAgeSeconds: Long = 180,
        maxFutureSkewSeconds: Long = 30
    ): AyarQuoteValidationResult {
        if (instrumentCode != EXPECTED_INSTRUMENT_CODE ||
            quoteInstrumentCode != instrumentCode
        ) return unavailable("شناسه نماد یا قیمت با عیار تطابق ندارد.")

        if (!lastPriceRial.isFinite() || lastPriceRial <= 0.0 ||
            dateValue !in 10_000_000L..99_999_999L ||
            timeValue !in 0L..235_959L ||
            timeValue % 100L > 59L ||
            (timeValue / 100L) % 100L > 59L
        ) return unavailable("قیمت یا زمان آخرین معامله نامعتبر است.")

        val exchangeInstant = try {
            val dateText = dateValue.toString()
            val timeText = timeValue.toString().padStart(6, '0')
            LocalDateTime.parse(dateText + timeText, timestampFormatter)
                .atZone(exchangeZone)
                .toInstant()
        } catch (_: DateTimeException) {
            return unavailable("تاریخ یا ساعت بورس قابل‌تفسیر نیست.")
        }

        val ageSeconds = try {
            java.time.Duration.between(exchangeInstant, now).seconds
        } catch (_: ArithmeticException) {
            return unavailable("اختلاف زمان قابل محاسبه نیست.")
        }

        if (ageSeconds < -maxFutureSkewSeconds || ageSeconds > maxAgeSeconds) {
            return AyarQuoteValidationResult(
                status = "STALE",
                priceToman = null,
                exchangeTimestamp = exchangeInstant.toString(),
                reason = "زمان آخرین معامله خارج از محدوده تازگی مجاز است."
            )
        }

        val allowed = instrumentState.contains("مجاز") &&
            listOf("غیرمجاز", "ممنوع", "متوقف", "تعلیق").none { instrumentState.contains(it) }
        if (!allowed) {
            return AyarQuoteValidationResult(
                status = "MARKET_STATE_UNKNOWN",
                priceToman = null,
                exchangeTimestamp = exchangeInstant.toString(),
                reason = "وضعیت مجاز نماد تأیید نشد."
            )
        }

        return AyarQuoteValidationResult(
            status = "LIVE",
            priceToman = lastPriceRial / 10.0,
            exchangeTimestamp = exchangeInstant.toString(),
            reason = "قیمت، هویت نماد، زمان و وضعیت نماد معتبر است."
        )
    }

    private fun unavailable(reason: String) = AyarQuoteValidationResult(
        status = "UNAVAILABLE",
        priceToman = null,
        exchangeTimestamp = null,
        reason = reason
    )
}
