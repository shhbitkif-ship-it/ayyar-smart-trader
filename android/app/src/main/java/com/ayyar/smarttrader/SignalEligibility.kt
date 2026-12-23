package com.ayyar.smarttrader

data class SignalSourceEvidence(
    val interval: String,
    val marketStatus: String,
    val analysisReady: Boolean,
    val sourceQuality: String,
    val consensusStatus: String,
    val latestTimestampMatch: Boolean,
    val overlapCandles: Int,
    val maxOhlcSpreadPct: Double,
    val dataQualityStatus: String
)

data class SignalGateEvidence(
    val httpStatus: Int,
    val responseSymbol: String,
    val signal: String,
    val serverEligible: Boolean,
    val marketDataStatus: String,
    val signalQualityStatus: String,
    val executionEnabledFieldPresent: Boolean,
    val executionEnabled: Boolean,
    val stabilityStatus: String,
    val stabilityConfirmed: Boolean,
    val confirmations: Int,
    val requiredConfirmations: Int,
    val entry: Double,
    val stopLoss: Double,
    val takeProfit: Double,
    val sources: List<SignalSourceEvidence>
)

object SignalEligibility {
    private val requiredIntervals = setOf("15m", "60m", "1d")

    fun isEligible(e: SignalGateEvidence): Boolean {
        if (e.httpStatus !in 200..299 ||
            e.responseSymbol != "xau" ||
            !e.serverEligible ||
            e.signal !in setOf("BUY", "SELL") ||
            e.marketDataStatus != "LIVE" ||
            e.signalQualityStatus != "PASSED" ||
            !e.executionEnabledFieldPresent ||
            e.executionEnabled ||
            e.stabilityStatus != "CONFIRMED" ||
            !e.stabilityConfirmed ||
            e.confirmations < 2 ||
            e.requiredConfirmations != 2
        ) return false

        val directionalPrices = e.entry.isFinite() && e.stopLoss.isFinite() &&
            e.takeProfit.isFinite() && e.entry > 0 && e.stopLoss > 0 && e.takeProfit > 0 &&
            (if (e.signal == "BUY") e.stopLoss < e.entry && e.takeProfit > e.entry
            else e.stopLoss > e.entry && e.takeProfit < e.entry)
        if (!directionalPrices || e.sources.size != requiredIntervals.size) return false

        val seen = mutableSetOf<String>()
        return e.sources.all { source ->
            source.interval in requiredIntervals &&
                seen.add(source.interval) &&
                source.marketStatus == "LIVE" &&
                source.analysisReady &&
                source.sourceQuality == "CONVERGED" &&
                source.consensusStatus == "CONVERGED" &&
                source.latestTimestampMatch &&
                source.overlapCandles >= 3 &&
                source.maxOhlcSpreadPct.isFinite() &&
                source.maxOhlcSpreadPct <= 0.5 &&
                source.dataQualityStatus == "CLEAN"
        } && seen == requiredIntervals
    }
}
