package com.ayyar.smarttrader

import android.util.Base64
import org.json.JSONArray
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.net.HttpURLConnection
import java.net.URL
import java.security.MessageDigest
import java.time.Instant

/**
 * Sends a single fixed-route AYAR quote observation signed by the per-install
 * Android Keystore identity. This client is deliberately not wired to UI.
 */
class AyarDeviceObservationClient(
    private val apiBaseUrl: String = BuildConfig.API_BASE_URL,
    private val identity: AyarDeviceIdentity = AyarDeviceIdentity()
) {
    data class Submission(val accepted: Boolean, val observationId: String)

    fun submitQuote(
        deviceId: String,
        sourceBody: ByteArray,
        httpStatus: Int,
        contentType: String?
    ): Submission {
        require(deviceId.isNotBlank()) { "Registered device ID is required" }
        require(httpStatus == 200) { "Only successful TSETMC responses can be relayed" }
        require(contentType?.lowercase()?.startsWith("application/json") == true) {
            "TSETMC response must be JSON"
        }
        require(sourceBody.isNotEmpty() && sourceBody.size <= MAX_SOURCE_BODY_BYTES) {
            "TSETMC response size is outside the permitted range"
        }

        val raw = sourceBody.toString(Charsets.UTF_8)
        val payload: Any = when {
            raw.trimStart().startsWith("{") -> JSONObject(raw)
            raw.trimStart().startsWith("[") -> JSONArray(raw)
            else -> throw IllegalArgumentException("TSETMC response JSON shape is invalid")
        }
        val retrievedAt = Instant.now().toString()
        val bodyHash = sha256Hex(sourceBody)
        val observationId = observationId(retrievedAt, bodyHash)

        val envelope = JSONObject()
            .put("device_id", deviceId)
            .put("schema_version", "1")
            .put("provider", "TSETMC")
            .put("instrument_code", INSTRUMENT_CODE)
            .put("observation_type", "QUOTE")
            .put("source_host", SOURCE_HOST)
            .put("source_path", QUOTE_PATH)
            .put("http_status", httpStatus)
            .put("content_type", contentType)
            .put("retrieved_at", retrievedAt)
            .put("exchange_timestamp", JSONObject.NULL)
            .put("response_bytes", sourceBody.size)
            .put("source_body_sha256", bodyHash)
            .put("source_body_base64", Base64.encodeToString(sourceBody, Base64.NO_WRAP))
            .put("observation_id", observationId)
            .put("payload", payload)

        // The backend canonicalizes every field except the detached signature.
        envelope.put("signature", identity.signCanonicalJson(envelope))
        val response = postEnvelope(deviceId, envelope.toString())
        val accepted = response.optBoolean("accepted", false)
        check(response.opt("signal_eligible") == false &&
            response.opt("execution_enabled") == false) {
            "Relay response did not preserve research-only safety flags"
        }
        check(accepted) { "Relay rejected the observation: ${response.optString("reason", "unknown")}" }
        check(response.optString("observation_id") == observationId) {
            "Relay response observation ID does not match the submitted envelope"
        }
        return Submission(true, observationId)
    }

    private fun postEnvelope(deviceId: String, jsonBody: String): JSONObject {
        val origin = URL(apiBaseUrl)
        require(origin.protocol == "https" && origin.userInfo == null &&
            origin.query == null && origin.ref == null &&
            (origin.path.isNullOrEmpty() || origin.path == "/")
        ) { "Observation relay requires a clean HTTPS API origin" }
        require(DEVICE_ID_PATTERN.matches(deviceId)) { "Invalid registered device ID" }
        val endpoint = URL(origin, "/v1/relay/devices/$deviceId/observations")
        val body = jsonBody.toByteArray(Charsets.UTF_8)
        require(body.size <= MAX_ENVELOPE_BYTES) { "Signed envelope is too large" }

        val connection = endpoint.openConnection() as HttpURLConnection
        connection.requestMethod = "POST"
        connection.connectTimeout = CONNECT_TIMEOUT_MS
        connection.readTimeout = READ_TIMEOUT_MS
        connection.instanceFollowRedirects = false
        connection.doOutput = true
        connection.setRequestProperty("Content-Type", "application/json")
        connection.setRequestProperty("Accept", "application/json")
        connection.setFixedLengthStreamingMode(body.size)
        try {
            connection.outputStream.use { it.write(body) }
            val status = connection.responseCode
            val responseContentType = connection.getHeaderField("Content-Type")
            if (status in 200..299) {
                check(isJsonContentType(responseContentType)) {
                    "Relay response Content-Type must be application/json"
                }
            }
            val stream = if (status in 200..299) connection.inputStream else connection.errorStream
            val responseText = stream?.use { input ->
                val output = ByteArrayOutputStream()
                val buffer = ByteArray(1024)
                while (true) {
                    val count = input.read(buffer)
                    if (count < 0) break
                    require(output.size() + count <= MAX_RESPONSE_BYTES) {
                        "Relay response is too large"
                    }
                    output.write(buffer, 0, count)
                }
                output.toByteArray().toString(Charsets.UTF_8)
            }.orEmpty()
            check(status in 200..299) { "Relay rejected the request (HTTP $status)" }
            return JSONObject(responseText)
        } finally {
            connection.disconnect()
        }
    }

    companion object {
        const val INSTRUMENT_CODE = "34144395039913458"
        const val SOURCE_HOST = "cdn.tsetmc.com"
        const val QUOTE_PATH = "/api/ClosingPrice/GetClosingPriceInfo/34144395039913458"
        const val MAX_SOURCE_BODY_BYTES = 512_000
        const val MAX_ENVELOPE_BYTES = 1_500_000
        const val MAX_RESPONSE_BYTES = 8192
        const val CONNECT_TIMEOUT_MS = 8000
        const val READ_TIMEOUT_MS = 10000
        private val DEVICE_ID_PATTERN = Regex("^[A-Za-z0-9_-]{16,128}$")

        internal fun isJsonContentType(value: String?): Boolean =
            value?.substringBefore(';')?.trim()?.equals("application/json", ignoreCase = true) == true

        internal fun sha256Hex(bytes: ByteArray): String =
            MessageDigest.getInstance("SHA-256").digest(bytes).joinToString("") {
                "%02x".format(it)
            }

        internal fun observationId(retrievedAt: String, bodyHash: String): String {
            val material = listOf(
                "TSETMC", INSTRUMENT_CODE, "QUOTE", QUOTE_PATH, retrievedAt, bodyHash
            ).joinToString("|")
            return sha256Hex(material.toByteArray(Charsets.UTF_8))
        }
    }
}
