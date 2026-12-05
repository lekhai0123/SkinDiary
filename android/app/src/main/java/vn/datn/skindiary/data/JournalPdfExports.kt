package vn.datn.skindiary.data

import android.content.Context
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.io.File
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.UUID

data class LocalPdf(
    val id: String,
    val title: String,
    val subtitle: String,
    val createdAt: Long,
    val sizeBytes: Long,
    val file: File,
    val whitePaper: Boolean = false,
)

data class JournalPdfExport(
    val id: String,
    val title: String,
    val subtitle: String,
    val createdAt: Long,
    val sizeBytes: Long,
    val file: File,
) {
    fun asLocalPdf() = LocalPdf(id, title, subtitle, createdAt, sizeBytes, file, whitePaper = true)
}

object JournalPdfExports {
    private fun directory(context: Context) = File(context.filesDir, "pdf-nhat-ky-da-xuat")

    suspend fun create(context: Context, scans: List<JournalScan>): JournalPdfExport = withContext(Dispatchers.IO) {
        require(scans.isNotEmpty()) { "Không có mốc ảnh để xuất." }
        val dir = directory(context)
        check(dir.exists() || dir.mkdirs()) { "Không tạo được thư mục PDF trên thiết bị." }
        val ordered = scans.sortedBy { it.capturedAt }
        val first = ordered.first()
        val id = UUID.randomUUID().toString()
        val createdAt = System.currentTimeMillis()
        val title = "Nhật ký da — ${first.name}"
        val subtitle = "${first.site} · ${ordered.size} mốc ảnh"
        val stamp = SimpleDateFormat("yyyyMMdd_HHmm", Locale.ROOT).format(Date(createdAt))
        val safeName = first.name.lowercase(Locale.ROOT).replace(Regex("[^a-z0-9]+"), "-").trim('-').take(28).ifBlank { "vung-da" }
        val file = File(dir, "nhat-ky-$safeName-$stamp-$id.pdf")
        val part = File(dir, "$id.part")
        val metadata = File(dir, "$id.json")
        try {
            part.outputStream().buffered().use { JournalPdf.write(ordered, it) }
            check(part.renameTo(file)) { "Không lưu được bản PDF trong ứng dụng." }
            val record = JSONObject()
                .put("id", id)
                .put("title", title)
                .put("subtitle", subtitle)
                .put("created_at", createdAt)
                .put("scan_count", ordered.size)
                .put("file_name", file.name)
            metadata.writeText(record.toString(), Charsets.UTF_8)
            JournalPdfExport(id, title, subtitle, createdAt, file.length(), file)
        } catch (error: Throwable) {
            part.delete()
            file.delete()
            metadata.delete()
            throw error
        }
    }

    fun list(context: Context): List<JournalPdfExport> = directory(context).listFiles { file -> file.extension == "json" }
        .orEmpty()
        .mapNotNull { metadata ->
            runCatching {
                val json = JSONObject(metadata.readText(Charsets.UTF_8))
                val file = File(directory(context), json.getString("file_name"))
                if (!file.isFile) return@runCatching null
                JournalPdfExport(
                    id = json.getString("id"),
                    title = json.getString("title"),
                    subtitle = json.getString("subtitle"),
                    createdAt = json.getLong("created_at"),
                    sizeBytes = file.length(),
                    file = file,
                )
            }.getOrNull()
        }
        .sortedByDescending { it.createdAt }

    fun delete(context: Context, pdf: JournalPdfExport) {
        val dir = directory(context)
        val file = File(dir, pdf.file.name)
        check(!file.exists() || file.delete()) { "Không xóa được bản PDF." }
        File(dir, "${pdf.id}.json").delete()
    }
}

fun DownloadedPdf.asLocalPdf() = LocalPdf(
    id = id,
    title = title,
    subtitle = publisher ?: "Tài liệu nguồn",
    createdAt = downloadedAt,
    sizeBytes = sizeBytes,
    file = file,
)
