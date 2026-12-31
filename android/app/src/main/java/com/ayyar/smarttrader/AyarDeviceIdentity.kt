package com.ayyar.smarttrader

import android.os.Build
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import java.security.KeyPairGenerator
import java.security.KeyStore
import java.security.Signature
import java.security.spec.NamedParameterSpec
import org.json.JSONArray
import org.json.JSONObject

/**
 * Per-install Ed25519 identity backed by Android Keystore.
 *
 * Ed25519 Keystore support is required (Android 13 / API 33+). On older
 * devices this deliberately fails closed rather than storing a software
 * private key or embedding a shared secret in the APK.
 */
class AyarDeviceIdentity(
    private val alias: String = DEFAULT_ALIAS
) {
    companion object {
        const val DEFAULT_ALIAS = "ayyar.relay.ed25519.v1"

        private fun canonicalNumber(value: Number): String {
            val raw = value.toString()
            val doubleValue = value.toDouble()
            require(doubleValue.isFinite()) { "Non-finite JSON number" }
            if (doubleValue == 0.0 && raw.startsWith("-")) return "-0.0"
            if (value is Byte || value is Short || value is Int || value is Long) return raw

            // Match Python json.dumps(float): plain decimal for exponents -4..15.
            val decimal = java.math.BigDecimal(raw).stripTrailingZeros()
            val exponent = decimal.precision() - decimal.scale() - 1
            if (exponent in -4..15) {
                val plain = decimal.toPlainString()
                return if (plain.contains(".")) plain else "$plain.0"
            }
            val mantissa = decimal.movePointLeft(exponent).stripTrailingZeros().toPlainString()
            val sign = if (exponent >= 0) "+" else "-"
            val digits = kotlin.math.abs(exponent).toString().padStart(2, '0')
            return "${mantissa}e${sign}${digits}"
        }

        fun canonicalJson(value: Any?): String = when (value) {
            null, JSONObject.NULL -> "null"
            is JSONObject -> {
                val keys = value.keys().asSequence().toList().sorted()
                keys.joinToString(prefix = "{", postfix = "}", separator = ",") { key ->
                    JSONObject.quote(key) + ":" + canonicalJson(value.get(key))
                }
            }
            is JSONArray -> (0 until value.length()).joinToString(
                prefix = "[", postfix = "]", separator = ","
            ) { index -> canonicalJson(value.get(index)) }
            is String -> JSONObject.quote(value)
            is Boolean -> value.toString()
            is Number -> canonicalNumber(value)
            else -> throw IllegalArgumentException("Unsupported canonical JSON value")
        }
    }

    private fun requireSupportedPlatform() {
        check(Build.VERSION.SDK_INT >= 33) {
            "Secure Ed25519 Android Keystore support requires Android 13 or newer"
        }
    }

    private fun keyStore(): KeyStore = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }

    fun ensureKeyPair() {
        requireSupportedPlatform()
        val store = keyStore()
        if (store.containsAlias(alias)) return

        val generator = KeyPairGenerator.getInstance("Ed25519", "AndroidKeyStore")
        val spec = KeyGenParameterSpec.Builder(alias, KeyProperties.PURPOSE_SIGN)
            .setAlgorithmParameterSpec(NamedParameterSpec("Ed25519"))
            .setDigests(KeyProperties.DIGEST_NONE)
            .build()
        generator.initialize(spec)
        generator.generateKeyPair()
    }

    fun publicKeyBase64(): String {
        ensureKeyPair()
        val encoded = keyStore().getCertificate(alias)?.publicKey?.encoded
            ?: error("Android Keystore public key is unavailable")
        // Ed25519 SubjectPublicKeyInfo must end with the 32-byte raw public key.
        require(encoded.size >= 32)
        val raw = encoded.copyOfRange(encoded.size - 32, encoded.size)
        return Base64.encodeToString(raw, Base64.NO_WRAP)
    }

    fun signCanonicalJson(json: JSONObject): String {
        ensureKeyPair()
        val privateKey = keyStore().getKey(alias, null) as? java.security.PrivateKey
            ?: error("Android Keystore private key is unavailable")
        val signer = Signature.getInstance("Ed25519")
        signer.initSign(privateKey)
        signer.update(canonicalJson(json).toByteArray(Charsets.UTF_8))
        return Base64.encodeToString(signer.sign(), Base64.NO_WRAP)
    }

    fun hasIdentity(): Boolean = runCatching {
        keyStore().containsAlias(alias)
    }.getOrDefault(false)

    fun deleteIdentity() {
        runCatching {
            val store = keyStore()
            if (store.containsAlias(alias)) store.deleteEntry(alias)
        }.getOrThrow()
    }
}
