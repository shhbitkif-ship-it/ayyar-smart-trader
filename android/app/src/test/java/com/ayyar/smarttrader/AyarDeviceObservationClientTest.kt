package com.ayyar.smarttrader

import org.junit.Assert.assertEquals
import org.junit.Test

class AyarDeviceObservationClientTest {
    @Test
    fun observationIdMatchesBackendSha256Contract() {
        val bodyHash = AyarDeviceObservationClient.sha256Hex("{\"x\":1}".toByteArray(Charsets.UTF_8))
        assertEquals(
            "5041bf1f713df204784353e82f6a4a535931cb64f1f4b4a5aeaffcb720918b22",
            bodyHash
        )
        assertEquals(
            "335f531ab148e890610b3268a412043ba024a68add71bcbe69e545c1c80f8057",
            AyarDeviceObservationClient.observationId("2026-12-30T12:00:00Z", bodyHash)
        )
    }

    @Test
    fun relayResponseMustDeclareJsonContentType() {
        assertEquals(true, AyarDeviceObservationClient.isJsonContentType("application/json"))
        assertEquals(true, AyarDeviceObservationClient.isJsonContentType("Application/JSON; charset=utf-8"))
        assertEquals(false, AyarDeviceObservationClient.isJsonContentType("application/jsonp"))
        assertEquals(false, AyarDeviceObservationClient.isJsonContentType("text/plain"))
        assertEquals(false, AyarDeviceObservationClient.isJsonContentType(null))
    }

    @Test
    fun quoteRouteIsFixedToAyarInstrument() {
        assertEquals(
            "/api/ClosingPrice/GetClosingPriceInfo/34144395039913458",
            AyarDeviceObservationClient.QUOTE_PATH
        )
        assertEquals("cdn.tsetmc.com", AyarDeviceObservationClient.SOURCE_HOST)
    }
}
