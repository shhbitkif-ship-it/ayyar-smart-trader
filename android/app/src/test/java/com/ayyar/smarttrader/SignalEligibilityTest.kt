package com.ayyar.smarttrader

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class SignalEligibilityTest {
    private fun validSource(interval: String) = SignalSourceEvidence(
        interval = interval,
        marketStatus = "LIVE",
        analysisReady = true,
        sourceQuality = "CONVERGED",
        consensusStatus = "CONVERGED",
        latestTimestampMatch = true,
        overlapCandles = 8,
        maxOhlcSpreadPct = 0.12,
        dataQualityStatus = "CLEAN"
    )

    private fun validEvidence() = SignalGateEvidence(
        httpStatus = 200,
        responseSymbol = "xau",
        signal = "BUY",
        serverEligible = true,
        marketDataStatus = "LIVE",
        signalQualityStatus = "PASSED",
        executionEnabledFieldPresent = true,
        executionEnabled = false,
        stabilityStatus = "CONFIRMED",
        stabilityConfirmed = true,
        confirmations = 2,
        requiredConfirmations = 2,
        entry = 4200.0,
        stopLoss = 4190.0,
        takeProfit = 4220.0,
        sources = listOf(validSource("15m"), validSource("60m"), validSource("1d"))
    )

    @Test fun acceptsOnlyFullyVerifiedDirectionalSignal() {
        assertTrue(SignalEligibility.isEligible(validEvidence()))
    }

    @Test fun rejectsWrongMissingOrAliasedResponseSymbol() {
        assertFalse(SignalEligibility.isEligible(validEvidence().copy(responseSymbol = "AYAR")))
        assertFalse(SignalEligibility.isEligible(validEvidence().copy(responseSymbol = "XAUUSD")))
        assertFalse(SignalEligibility.isEligible(validEvidence().copy(responseSymbol = "")))
        assertFalse(SignalEligibility.isEligible(validEvidence().copy(responseSymbol = "XAU")))
    }

    @Test fun rejectsServerIneligibleSignal() {
        assertFalse(SignalEligibility.isEligible(validEvidence().copy(serverEligible = false)))
    }

    @Test fun rejectsStaleOrNonLiveSource() {
        val sources = validEvidence().sources.toMutableList()
        sources[1] = sources[1].copy(marketStatus = "STALE")
        assertFalse(SignalEligibility.isEligible(validEvidence().copy(sources = sources)))
    }

    @Test fun rejectsTimestampDisagreement() {
        val sources = validEvidence().sources.toMutableList()
        sources[0] = sources[0].copy(latestTimestampMatch = false)
        assertFalse(SignalEligibility.isEligible(validEvidence().copy(sources = sources)))
    }

    @Test fun rejectsExcessiveSourceSpread() {
        val sources = validEvidence().sources.toMutableList()
        sources[2] = sources[2].copy(maxOhlcSpreadPct = 0.51)
        assertFalse(SignalEligibility.isEligible(validEvidence().copy(sources = sources)))
    }

    @Test fun rejectsMissingOrDuplicateTimeframe() {
        val duplicate = listOf(validSource("15m"), validSource("60m"), validSource("60m"))
        assertFalse(SignalEligibility.isEligible(validEvidence().copy(sources = duplicate)))
        assertFalse(SignalEligibility.isEligible(validEvidence().copy(sources = duplicate.take(2))))
    }

    @Test fun rejectsEnabledExecutionAndMissingExecutionFlag() {
        assertFalse(SignalEligibility.isEligible(validEvidence().copy(executionEnabled = true)))
        assertFalse(SignalEligibility.isEligible(validEvidence().copy(executionEnabledFieldPresent = false)))
    }

    @Test fun rejectsUnconfirmedStabilityAndInvalidRiskLevels() {
        assertFalse(SignalEligibility.isEligible(validEvidence().copy(stabilityConfirmed = false)))
        assertFalse(SignalEligibility.isEligible(validEvidence().copy(stopLoss = 4210.0)))
        assertFalse(SignalEligibility.isEligible(validEvidence().copy(takeProfit = Double.NaN)))
    }

    @Test fun rejectsNonSuccessHttpAndUnknownSignal() {
        assertFalse(SignalEligibility.isEligible(validEvidence().copy(httpStatus = 503)))
        assertFalse(SignalEligibility.isEligible(validEvidence().copy(signal = "HOLD")))
    }

    @Test fun acceptsFullyVerifiedSellWithMirroredRiskLevels() {
        val sell = validEvidence().copy(
            signal = "SELL",
            entry = 4200.0,
            stopLoss = 4210.0,
            takeProfit = 4180.0
        )
        assertTrue(SignalEligibility.isEligible(sell))
    }

    @Test fun rejectsInsufficientOverlapAndNonFiniteSpread() {
        val lowOverlap = validEvidence().sources.toMutableList()
        lowOverlap[0] = lowOverlap[0].copy(overlapCandles = 2)
        assertFalse(SignalEligibility.isEligible(validEvidence().copy(sources = lowOverlap)))

        val invalidSpread = validEvidence().sources.toMutableList()
        invalidSpread[1] = invalidSpread[1].copy(maxOhlcSpreadPct = Double.POSITIVE_INFINITY)
        assertFalse(SignalEligibility.isEligible(validEvidence().copy(sources = invalidSpread)))
    }

    @Test fun rejectsNonCleanConsensusAndUnreadyAnalysis() {
        val dirty = validEvidence().sources.toMutableList()
        dirty[0] = dirty[0].copy(dataQualityStatus = "DEGRADED")
        assertFalse(SignalEligibility.isEligible(validEvidence().copy(sources = dirty)))

        val unready = validEvidence().sources.toMutableList()
        unready[2] = unready[2].copy(analysisReady = false)
        assertFalse(SignalEligibility.isEligible(validEvidence().copy(sources = unready)))
    }
}
