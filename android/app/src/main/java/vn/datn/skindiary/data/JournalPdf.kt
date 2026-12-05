package vn.datn.skindiary.data

import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.RectF
import android.graphics.Typeface
import android.graphics.pdf.PdfDocument
import java.io.OutputStream
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/** Creates a personal observation report. It describes saved entries and does not diagnose disease. */
object JournalPdf {
    private const val PAGE_WIDTH = 595
    private const val PAGE_HEIGHT = 842
    private const val LEFT = 42f
    private const val RIGHT = 553f
    private const val CONTENT_WIDTH = RIGHT - LEFT
    private const val CONTENT_BOTTOM = 780f

    fun write(scans: List<JournalScan>, output: OutputStream) {
        require(scans.isNotEmpty())
        val ordered = scans.sortedBy { it.capturedAt }
        val document = PdfDocument()
        var page: PdfDocument.Page? = null
        var pageNumber = 0
        var y = 82f
        var section = "TỔNG QUAN"

        val pine = Color.rgb(43, 86, 67)
        val ink = Color.rgb(38, 59, 53)
        val muted = Color.rgb(96, 107, 100)
        val paper = Color.WHITE
        val sage = Color.rgb(232, 237, 227)
        val rule = Color.rgb(218, 223, 214)
        val body = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            color = ink; textSize = 12f; typeface = Typeface.create("sans-serif", Typeface.NORMAL)
        }
        val small = Paint(body).apply { color = muted; textSize = 9.5f }
        val label = Paint(body).apply {
            color = pine; textSize = 9f; typeface = Typeface.create("sans-serif-medium", Typeface.BOLD)
        }
        val heading = Paint(body).apply {
            textSize = 22f; typeface = Typeface.create("serif", Typeface.NORMAL)
        }
        val subheading = Paint(body).apply {
            textSize = 15f; typeface = Typeface.create("sans-serif-medium", Typeface.NORMAL)
        }
        val pineFill = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = pine }
        val sageFill = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = sage }
        val white = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = Color.WHITE }
        val divider = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = rule; strokeWidth = 1f }

        fun formatDate(time: Long, pattern: String = "dd MMM yyyy · HH:mm"): String =
            SimpleDateFormat(pattern, Locale.forLanguageTag("vi-VN")).format(Date(time))

        fun finishPage() {
            page?.let { current ->
                val canvas = current.canvas
                canvas.drawLine(LEFT, 795f, RIGHT, 795f, divider)
                canvas.drawText("Nhật ký quan sát · Không thay thế đánh giá y khoa", LEFT, 814f, small)
                val numberPaint = Paint(small).apply { textAlign = Paint.Align.RIGHT }
                canvas.drawText("$pageNumber", RIGHT, 814f, numberPaint)
                document.finishPage(current)
            }
            page = null
        }

        fun startPage(name: String) {
            finishPage()
            pageNumber++
            section = name
            page = document.startPage(PdfDocument.PageInfo.Builder(PAGE_WIDTH, PAGE_HEIGHT, pageNumber).create())
            val canvas = page!!.canvas
            canvas.drawColor(paper)
            canvas.drawText("NHẬT KÝ DA", LEFT, 34f, label)
            val rightLabel = Paint(small).apply { textAlign = Paint.Align.RIGHT }
            canvas.drawText(section, RIGHT, 34f, rightLabel)
            canvas.drawLine(LEFT, 51f, RIGHT, 51f, divider)
            y = 80f
        }

        fun nextPageIfNeeded(height: Float) {
            if (y + height > CONTENT_BOTTOM) startPage("$section · tiếp")
        }

        fun wrappedText(value: String, paint: Paint, x: Float = LEFT, width: Float = CONTENT_WIDTH, lineHeight: Float = 18f) {
            value.split('\n').forEach { paragraph ->
                var remaining = paragraph.trim()
                if (remaining.isEmpty()) {
                    nextPageIfNeeded(lineHeight)
                    y += lineHeight
                    return@forEach
                }
                while (remaining.isNotEmpty()) {
                    nextPageIfNeeded(lineHeight)
                    var count = paint.breakText(remaining, true, width, null).coerceAtLeast(1)
                    if (count < remaining.length) {
                        val space = remaining.lastIndexOf(' ', count - 1)
                        if (space > count / 2) count = space
                    }
                    page!!.canvas.drawText(remaining.substring(0, count), x, y, paint)
                    y += lineHeight
                    remaining = remaining.substring(count).trimStart()
                }
            }
        }

        fun roundedCard(rect: RectF, radius: Float, fill: Paint) {
            page!!.canvas.drawRoundRect(rect, radius, radius, fill)
        }

        try {
            // Overview cover: identifies the source entries and sets a clear, non-diagnostic context.
            startPage("TỔNG QUAN")
            page!!.canvas.drawRoundRect(RectF(LEFT, 82f, RIGHT, 310f), 20f, 20f, pineFill)
            val whiteLabel = Paint(label).apply { color = Color.rgb(222, 233, 220) }
            page!!.canvas.drawText("BÁO CÁO CÁ NHÂN", LEFT + 22f, 113f, whiteLabel)
            val coverTitle = Paint(heading).apply { color = Color.WHITE; textSize = 27f }
            y = 156f
            wrappedText("Nhật ký theo dõi", coverTitle, LEFT + 22f, CONTENT_WIDTH - 44f, 34f)
            val namePaint = Paint(body).apply { color = Color.WHITE; textSize = 14f }
            wrappedText(ordered.first().name, namePaint, LEFT + 22f, CONTENT_WIDTH - 44f, 20f)
            val sitePaint = Paint(body).apply { color = Color.rgb(222, 233, 220); textSize = 11f }
            page!!.canvas.drawText(ordered.first().site, LEFT + 22f, 253f, sitePaint)
            page!!.canvas.drawLine(LEFT + 22f, 270f, RIGHT - 22f, 270f, Paint(divider).apply { color = Color.argb(88, 255, 255, 255) })
            val range = if (ordered.size == 1) formatDate(ordered.first().capturedAt, "dd/MM/yyyy")
                else "${formatDate(ordered.first().capturedAt, "dd/MM/yyyy")} — ${formatDate(ordered.last().capturedAt, "dd/MM/yyyy")}"
            page!!.canvas.drawText("${ordered.size} mốc ghi nhận", LEFT + 22f, 293f, sitePaint)
            val rightAlign = Paint(sitePaint).apply { textAlign = Paint.Align.RIGHT }
            page!!.canvas.drawText(range, RIGHT - 22f, 293f, rightAlign)

            y = 345f
            page!!.canvas.drawText("Trong tài liệu này", LEFT, y, label)
            y += 24f
            val intro = Paint(heading).apply { textSize = 17f }
            wrappedText("Ảnh và ghi chú được sắp xếp theo thời gian để bạn tiện xem lại hoặc trao đổi với nhân viên y tế.", intro, LEFT, CONTENT_WIDTH, 24f)
            y += 16f
            roundedCard(RectF(LEFT, y, RIGHT, y + 88f), 13f, sageFill)
            val noteLabel = Paint(label).apply { color = pine }
            page!!.canvas.drawText("LƯU Ý", LEFT + 15f, y + 23f, noteLabel)
            val notePaint = Paint(body).apply { textSize = 10.5f }
            val oldY = y
            y += 44f
            wrappedText("Đây là nhật ký quan sát do người dùng tạo, không phải kết quả chẩn đoán hay đánh giá mức độ nguy hiểm.", notePaint, LEFT + 15f, CONTENT_WIDTH - 30f, 15f)
            y = maxOf(y, oldY + 105f)

            ordered.forEachIndexed { index, scan ->
                startPage("MỐC ${index + 1} / ${ordered.size}")
                val indexPaint = Paint(label).apply { textSize = 10f }
                page!!.canvas.drawText("GHI NHẬN ${String.format(Locale.ROOT, "%02d", index + 1)}", LEFT, y, indexPaint)
                y += 27f
                val namePaintRecord = Paint(heading).apply { textSize = 21f }
                wrappedText(scan.name, namePaintRecord, LEFT, CONTENT_WIDTH, 27f)
                y += 2f
                wrappedText(scan.site, Paint(body).apply { color = muted; textSize = 11f }, LEFT, CONTENT_WIDTH, 17f)
                y += 5f
                wrappedText(formatDate(scan.capturedAt), Paint(body).apply { color = pine; textSize = 11f }, LEFT, CONTENT_WIDTH, 17f)
                y += 11f

                nextPageIfNeeded(330f)
                val frame = RectF(LEFT, y, RIGHT, y + 320f)
                roundedCard(frame, 14f, white)
                page!!.canvas.drawRoundRect(frame, 14f, 14f, Paint(divider).apply { style = Paint.Style.STROKE; strokeWidth = 1f })
                val bitmap = scan.bitmap()
                if (bitmap != null) {
                    try {
                        val maxWidth = CONTENT_WIDTH - 22f
                        val maxHeight = 298f
                        val scale = minOf(maxWidth / bitmap.width, maxHeight / bitmap.height)
                        val width = bitmap.width * scale
                        val height = bitmap.height * scale
                        val left = LEFT + (CONTENT_WIDTH - width) / 2f
                        val top = y + (320f - height) / 2f
                        page!!.canvas.drawBitmap(bitmap, null, RectF(left, top, left + width, top + height), Paint(Paint.ANTI_ALIAS_FLAG or Paint.FILTER_BITMAP_FLAG))
                    } finally {
                        bitmap.recycle()
                    }
                } else {
                    val missing = Paint(small).apply { textAlign = Paint.Align.CENTER }
                    page!!.canvas.drawText("Không đọc được ảnh của mốc này", PAGE_WIDTH / 2f, y + 163f, missing)
                }
                y += 338f

                nextPageIfNeeded(54f)
                roundedCard(RectF(LEFT, y, RIGHT, y + 39f), 9f, sageFill)
                page!!.canvas.drawText("GHI CHÚ CỦA NGƯỜI DÙNG", LEFT + 13f, y + 24f, noteLabel)
                y += 57f
                wrappedText(scan.note.ifBlank { "Không có ghi chú cho mốc này." }, body, LEFT, CONTENT_WIDTH, 19f)
                y += 17f
            }

            finishPage()
            document.writeTo(output)
        } finally {
            if (page != null) finishPage()
            document.close()
        }
    }
}
