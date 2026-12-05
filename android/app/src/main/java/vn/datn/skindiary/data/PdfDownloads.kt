package vn.datn.skindiary.data

import android.content.Context
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import java.security.MessageDigest
import java.util.Locale

data class DownloadedPdf(
    val id: String,
    val title: String,
    val publisher: String?,
    val sourceUrl: String,
    val downloadedAt: Long,
    val sizeBytes: Long,
    val file: File,
)

/** Keeps the source PDF bytes unchanged in app-private storage; no shared-storage permission is needed. */
object PdfDownloads {
    private const val MAX_BYTES = 160L * 1024L * 1024L
    private fun directory(context: Context) = File(context.filesDir, "thu-vien-pdf")

    suspend fun download(
        context: Context,
        card: KnowledgeCard,
        onProgress: (received: Long, total: Long) -> Unit,
    ): DownloadedPdf = withContext(Dispatchers.IO) {
        val uri = java.net.URI(card.sourceUrl)
        require(uri.scheme.equals("https", true) && !uri.host.isNullOrBlank()) { "Nguồn PDF phải dùng HTTPS." }

        val dir = directory(context)
        check(dir.exists() || dir.mkdirs()) { "Không tạo được thư mục tài liệu trên thiết bị." }
        val key = digest(card.id)
        val target = File(dir, "$key.pdf")
        val metadata = File(dir, "$key.json")
        val part = File(dir, "$key.part")
        val metadataPart = File(dir, "$key.json.part")
        val connection = (URL(card.sourceUrl).openConnection() as HttpURLConnection).apply {
            connectTimeout = 20_000
            readTimeout = 60_000
            instanceFollowRedirects = true
            setRequestProperty("Accept", "application/pdf,application/octet-stream;q=0.9,*/*;q=0.1")
            setRequestProperty("User-Agent", "SkinDiary/1.0")
        }

        try {
            check(connection.responseCode in 200..299) { "Nguồn từ chối tải PDF (${connection.responseCode})." }
            check(connection.url.protocol.equals("https", true)) { "Nguồn chuyển hướng khỏi kết nối HTTPS." }
            val total = connection.contentLengthLong
            check(total <= MAX_BYTES || total < 0) { "PDF lớn hơn giới hạn tải 160 MB." }
            var received = 0L
            val header = ByteArray(1024)
            var headerCount = 0
            connection.inputStream.buffered().use { input ->
                part.outputStream().buffered().use { output ->
                    val buffer = ByteArray(64 * 1024)
                    while (true) {
                        val count = input.read(buffer)
                        if (count < 0) break
                        received += count
                        check(received <= MAX_BYTES) { "PDF lớn hơn giới hạn tải 160 MB." }
                        if (headerCount < header.size) {
                            val take = minOf(count, header.size - headerCount)
                            buffer.copyInto(header, headerCount, 0, take)
                            headerCount += take
                        }
                        output.write(buffer, 0, count)
                        onProgress(received, total)
                    }
                }
            }
            val headerText = header.copyOf(headerCount).toString(Charsets.ISO_8859_1)
            check(headerText.contains("%PDF-")) { "Nguồn này không trả về file PDF; file chưa được lưu." }
            check(received > 0L) { "Nguồn trả về file rỗng." }

            val savedAt = System.currentTimeMillis()
            val record = JSONObject()
                .put("id", card.id)
                .put("title", card.title)
                .put("publisher", card.publisher)
                .put("source_url", card.sourceUrl)
                .put("downloaded_at", savedAt)
                .put("size_bytes", received)
            metadataPart.writeText(record.toString(), Charsets.UTF_8)
            part.copyTo(target, overwrite = true)
            check(metadataPart.renameTo(metadata)) { "Không lưu được thông tin quản lý file PDF." }
            DownloadedPdf(card.id, card.title, card.publisher, card.sourceUrl, savedAt, received, target)
        } catch (error: Throwable) {
            part.delete()
            metadataPart.delete()
            throw error
        } finally {
            connection.disconnect()
        }
    }

    fun list(context: Context): List<DownloadedPdf> = directory(context).listFiles { file -> file.extension == "json" }
        .orEmpty()
        .mapNotNull { metadata ->
            runCatching {
                val json = JSONObject(metadata.readText(Charsets.UTF_8))
                val file = File(directory(context), metadata.nameWithoutExtension + ".pdf")
                if (!file.isFile) return@runCatching null
                DownloadedPdf(
                    id = json.getString("id"),
                    title = json.getString("title"),
                    publisher = json.optString("publisher").takeIf { it.isNotBlank() && it != "null" },
                    sourceUrl = json.getString("source_url"),
                    downloadedAt = json.getLong("downloaded_at"),
                    sizeBytes = file.length(),
                    file = file,
                )
            }.getOrNull()
        }
        .sortedByDescending { it.downloadedAt }

    fun delete(context: Context, pdf: DownloadedPdf) {
        val dir = directory(context)
        val metadata = File(dir, digest(pdf.id) + ".json")
        val file = File(dir, digest(pdf.id) + ".pdf")
        check(!file.exists() || file.delete()) { "Không xóa được bản PDF trên thiết bị." }
        metadata.delete()
    }

    private fun digest(value: String): String = MessageDigest.getInstance("SHA-256")
        .digest(value.toByteArray(Charsets.UTF_8))
        .joinToString("") { "%02x".format(Locale.ROOT, it.toInt() and 0xff) }
}
