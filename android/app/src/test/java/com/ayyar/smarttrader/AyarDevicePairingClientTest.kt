package com.ayyar.smarttrader

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class AyarDevicePairingClientTest {
    @Test
    fun registrationBodyContainsOnlyTheTwoBackendFields() {
        val body = JSONObject(
            AyarDevicePairingClient.registrationBody("one-time-token", "public-key")
        )
        assertEquals(setOf("pairing_token", "public_key"), body.keys().asSequence().toSet())
        assertEquals("one-time-token", body.getString("pairing_token"))
        assertEquals("public-key", body.getString("public_key"))
        assertFalse(body.has("device_id"))
        assertFalse(body.has("signature"))
    }

    @Test
    fun registrationBodyDoesNotPutTokenInAUrlOrHeaders() {
        val body = AyarDevicePairingClient.registrationBody("sensitive-token", "public-key")
        assertTrue(body.contains("\"pairing_token\""))
        assertTrue(body.contains("sensitive-token"))
        assertFalse(body.contains("https://"))
    }
}
