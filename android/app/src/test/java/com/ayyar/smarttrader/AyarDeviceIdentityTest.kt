package com.ayyar.smarttrader

import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class AyarDeviceIdentityTest {
    @Test
    fun canonicalJsonSortsObjectKeysRecursively() {
        val nested = JSONObject().put("z", 2).put("a", true)
        val value = JSONObject()
            .put("payload", nested)
            .put("device_id", "device-1")
            .put("items", JSONArray().put(JSONObject().put("b", 1).put("a", "x")))

        assertEquals(
            """{"device_id":"device-1","items":[{"a":"x","b":1}],"payload":{"a":true,"z":2}}""",
            AyarDeviceIdentity.canonicalJson(value)
        )
    }

    @Test
    fun canonicalJsonEscapesStringsAndKeepsJsonTypes() {
        val value = JSONObject()
            .put("quote", "a\"b")
            .put("nil", JSONObject.NULL)
            .put("enabled", false)
            .put("fraction", 1.25)
        val encoded = AyarDeviceIdentity.canonicalJson(value)

        assertTrue(encoded.contains("\"quote\":\"a\\\"b\""))
        assertTrue(encoded.contains("\"nil\":null"))
        assertTrue(encoded.contains("\"enabled\":false"))
        assertTrue(encoded.contains("\"fraction\":1.25"))
    }

    @Test(expected = IllegalArgumentException::class)
    fun canonicalJsonRejectsNonFiniteNumbers() {
        AyarDeviceIdentity.canonicalJson(JSONObject().put("bad", Double.NaN))
    }
}
