package vn.datn.skindiary.data

import android.content.Context
import android.util.Base64
import java.net.HttpURLConnection
import java.net.URI
import java.net.URL
import vn.datn.skindiary.BuildConfig

/** Persisted API origin for USB, emulator, LAN, or a temporary HTTPS tunnel. */
class BackendEndpoint(context: Context) {
    private val preferences = context.applicationContext.getSharedPreferences("backend_endpoint", Context.MODE_PRIVATE)
    private val tokenCipher = HealthCipher(alias = "skin-diary-tunnel-token-v1")

    fun current(): String = preferences.getString(KEY, BuildConfig.BACKEND_BASE_URL) ?: BuildConfig.BACKEND_BASE_URL
    fun accessToken(): String? = runCatching {
        preferences.getString(TOKEN_KEY, null)?.let { encrypted ->
            String(tokenCipher.decrypt(Base64.decode(encrypted, Base64.NO_WRAP)), Charsets.UTF_8)
        }
    }.getOrNull() ?: BuildConfig.BACKEND_ACCESS_TOKEN.takeIf { it.isNotBlank() }

    fun save(value: String, token: String): String {
        val normalized = value.trim().trimEnd('/')
        val uri = URI(normalized)
        require(uri.isAbsolute && uri.host != null && uri.userInfo == null && uri.query == null && uri.fragment == null) {
            "Nhập địa chỉ gốc của máy chủ, không kèm đường dẫn hay thông tin đăng nhập."
        }
        val localHttp = uri.scheme == "http" && uri.host.lowercase() in LOCAL_HTTP_HOSTS
        require(uri.scheme == "https" || localHttp) {
            "Máy chủ bên ngoài phải dùng HTTPS. HTTP chỉ được phép với localhost hoặc Android Emulator."
        }
        require(uri.path.isNullOrEmpty() || uri.path == "/") {
            "Chỉ nhập địa chỉ gốc, ví dụ https://ten-tunnel.trycloudflare.com"
        }
        val cleanToken = token.trim()
        if (!localHttp) require(cleanToken.matches(Regex("[A-Fa-f0-9]{64}"))) {
            "Tunnel cần khóa truy cập 64 ký tự hex trong server/infra/runtime/cloudflare-api-token.txt."
        }
        val encryptedToken = if (cleanToken.isEmpty()) null else Base64.encodeToString(
            tokenCipher.encrypt(cleanToken.toByteArray(Charsets.UTF_8)), Base64.NO_WRAP
        )
        val editor = preferences.edit().putString(KEY, normalized)
        if (encryptedToken == null) editor.remove(TOKEN_KEY) else editor.putString(TOKEN_KEY, encryptedToken)
        require(editor.commit()) { "Không lưu được cấu hình máy chủ." }
        return normalized
    }

    fun exchange(path: String, body: String?): String {
        require(path.startsWith("/api/"))
        val connection = URL(current() + path).openConnection() as HttpURLConnection
        try {
            connection.connectTimeout = 8000
            connection.readTimeout = 190000
            connection.setRequestProperty("Accept", "application/json")
            accessToken()?.let { connection.setRequestProperty("X-DATN-Tunnel-Token", it) }
            if (body != null) {
                connection.requestMethod = "POST"
                connection.doOutput = true
                connection.setRequestProperty("Content-Type", "application/json; charset=utf-8")
                connection.outputStream.use { it.write(body.toByteArray(Charsets.UTF_8)) }
            }
            val responseCode = connection.responseCode
            val stream = if (responseCode in 200..299) connection.inputStream else connection.errorStream
            val response = stream?.bufferedReader(Charsets.UTF_8)?.use { it.readText() }.orEmpty()
            check(responseCode in 200..299) { "Máy chủ từ chối yêu cầu ($responseCode)." }
            return response
        } finally {
            connection.disconnect()
        }
    }

    private companion object {
        const val KEY = "origin_v2"
        const val TOKEN_KEY = "encrypted_access_token_v2"
        val LOCAL_HTTP_HOSTS = setOf("127.0.0.1", "localhost", "10.0.2.2", "10.0.3.2")
    }
}
