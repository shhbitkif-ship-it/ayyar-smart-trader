package com.ayyar.smarttrader

import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL

/**
 * One-time, HTTPS-only device enrollment.
 *
 * The pairing token is supplied by the caller for this request only; it is
 * never persisted, logged, or placed in a URL. This client is intentionally
 * not wired into the UI until the Worker/backend endpoint is configured.
 */
class AyarDevicePairingClient(
    private val apiBaseUrl: String = BuildConfig.API_BASE_URL,
    private val identity: AyarDeviceIdentity = AyarDeviceIdentity()
) {
    data class Registration(val deviceId: String, val status: String)

    fun register(pairingToken: String): Registration {
        require(pairingToken.toByteArray(Charsets.UTF_8).size >= 32) {
            "A valid one-time pairing token is required"
        }
        val endpoint = URL(apiBaseUrl.trimEnd('/') + "/v1/relay/devices/register")
        require(endpoint.protocol == "https" && endpoint.userInfo == null &&
            endpoint.query == null && endpoint.ref == null
        ) { "Device registration requires a clean HTTPS API origin" }

        val body = registrationBody(pairingToken, identity.publicKeyBase64())
            .toByteArray(Charsets.UTF_8)
        require(body.size <= MAX_REQUEST_BYTES) { "Pairing request is too large" }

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
            val statusCode = connection.responseCode
            val stream = if (statusCode in 200..299) connection.inputStream
                else connection.errorStream
            val response = stream?.use { input ->
                val bytes = input.readNBytes(MAX_RESPONSE_BYTES + 1)
                require(bytes.size <= MAX_RESPONSE_BYTES) { "Pairing response is too large" }
                bytes.toString(Charsets.UTF_8)
            }.orEmpty()
            check(statusCode in 200..299) { "Device registration rejected (HTTP $statusCode)" }

            val json = JSONObject(response)
            val deviceId = json.optString("device_id", "")
            val state = json.optString("status", "")
            check(deviceId.isNotBlank() && state == "REGISTERED") {
                "Device registration response is incomplete"
            }
            check(json.opt("signal_eligible") == false &&
                json.opt("execution_enabled") == false
            ) { "Registration response did not preserve research-only safety flags" }
            return Registration(deviceId, state)
        } finally {
            connection.disconnect()
        }
    }

    companion object {
        const val MAX_REQUEST_BYTES = 8192
        const val MAX_RESPONSE_BYTES = 8192
        const val CONNECT_TIMEOUT_MS = 8000
        const val READ_TIMEOUT_MS = 10000

        internal fun registrationBody(pairingToken: String, publicKeyBase64: String): String {
            require(pairingToken.isNotBlank())
            require(publicKeyBase64.isNotBlank())
            return JSONObject()
                .put("pairing_token", pairingToken)
                .put("public_key", publicKeyBase64)
                .toString()
        }
    }
}
