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

    @Test
    fun canonicalJsonMatchesBackendFloatNotation() {
        val value = JSONObject()
            .put("wholeFloat", 1.0)
            .put("smallPlain", 0.0001)
            .put("smallExponent", 0.00001)
            .put("largePlain", 1.0e15)
            .put("largeExponent", 1.0e16)
        assertEquals(
            """{"largeExponent":1e+16,"largePlain":1000000000000000.0,"smallExponent":1e-05,"smallPlain":0.0001,"wholeFloat":1.0}""",
            AyarDeviceIdentity.canonicalJson(value)
        )
    }

    @Test(expected = IllegalArgumentException::class)
    fun canonicalJsonRejectsNonFiniteNumbers() {
        AyarDeviceIdentity.canonicalJson(Double.NaN)
    }
    @Test
    fun canonicalJsonMatchesCrossLanguageGoldenVector() {
        val value = JSONObject(
            """{"z":"پسته","a":[1,1.0,0.0001,0.00001,1e15,1e16],"nested":{"b":"line\\nbreak","a":"slash/quote\\\""}}"""
        )
        assertEquals(
            """{"a":[1,1.0,0.0001,1e-05,1000000000000000.0,1e+16],"nested":{"a":"slash/quote\\\"","b":"line\\nbreak"},"z":"پسته"}""",
            AyarDeviceIdentity.canonicalJson(value)
        )
    }

}
