package vn.datn.skindiary.ui

import android.graphics.Bitmap
import android.graphics.pdf.PdfRenderer
import android.os.ParcelFileDescriptor
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.ArrowBack
import androidx.compose.material.icons.automirrored.outlined.ArrowForward
import androidx.compose.material.icons.outlined.Description
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.round
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import vn.datn.skindiary.data.LocalPdf
import java.text.DateFormat
import java.util.Date
import kotlin.math.min
import kotlin.math.roundToInt

@Composable
fun PdfReaderScreen(pdf: LocalPdf, modifier: Modifier = Modifier) {
    val density = LocalDensity.current
    val screenWidth = LocalConfiguration.current.screenWidthDp.dp
    val targetWidthPx = with(density) { (screenWidth - 36.dp).roundToPx().coerceIn(640, 2200) }
    var page by remember(pdf.id) { mutableIntStateOf(0) }
    var pageInput by remember(pdf.id) { mutableStateOf("1") }
    var pageCount by remember(pdf.id) { mutableIntStateOf(0) }
    var bitmap by remember(pdf.id) { mutableStateOf<Bitmap?>(null) }
    var loading by remember(pdf.id) { mutableStateOf(true) }
    var error by remember(pdf.id) { mutableStateOf<String?>(null) }

    LaunchedEffect(pdf.file, page, targetWidthPx) {
        loading = true
        error = null
        bitmap = null
        runCatching {
            withContext(Dispatchers.IO) {
                ParcelFileDescriptor.open(pdf.file, ParcelFileDescriptor.MODE_READ_ONLY).use { descriptor ->
                    PdfRenderer(descriptor).use { renderer ->
                        check(renderer.pageCount > 0) { "PDF không có trang để hiển thị." }
                        val safePage = page.coerceIn(0, renderer.pageCount - 1)
                        renderer.openPage(safePage).use { sourcePage ->
                            val scale = min(2.5f, targetWidthPx.toFloat() / sourcePage.width)
                            val rendered = Bitmap.createBitmap(
                                (sourcePage.width * scale).roundToInt().coerceAtLeast(1),
                                (sourcePage.height * scale).roundToInt().coerceAtLeast(1),
                                Bitmap.Config.ARGB_8888,
                            )
                            sourcePage.render(rendered, null, null, PdfRenderer.Page.RENDER_MODE_FOR_DISPLAY)
                            if (pdf.whitePaper) normalizeReportPaper(rendered)
                            Triple(renderer.pageCount, safePage, rendered)
                        }
                    }
                }
            }
        }.onSuccess { result ->
            pageCount = result.first
            page = result.second
            pageInput = (page + 1).toString()
            bitmap = result.third
        }.onFailure { error = "Không mở được PDF này. Hãy tải lại bản gốc rồi thử lần nữa." }
        loading = false
    }

    Column(modifier.fillMaxSize().background(Color.White)) {
        Row(
            Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 9.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            Surface(color = Color.White, shape = RoundedCornerShape(12.dp)) {
                Box(Modifier.size(42.dp), contentAlignment = Alignment.Center) {
                    androidx.compose.material3.Icon(Icons.Outlined.Description, null, tint = Color(0xFF315D49))
                }
            }
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                Text("PDF LƯU TRÊN THIẾT BỊ", style = MaterialTheme.typography.labelSmall, color = Color(0xFF315D49))
                Text(pdf.title, style = MaterialTheme.typography.titleSmall, maxLines = 2)
                Text(pdf.subtitle, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 1)
            }
        }

        Box(
            Modifier.weight(1f).fillMaxWidth().padding(horizontal = 10.dp)
                .background(Color(0xFFE9EBE8), RoundedCornerShape(14.dp)),
            contentAlignment = Alignment.TopCenter,
        ) {
            when {
                loading -> CircularProgressIndicator(Modifier.align(Alignment.Center), color = Color(0xFF315D49))
                error != null -> Text(error.orEmpty(), Modifier.align(Alignment.Center).padding(24.dp), color = MaterialTheme.colorScheme.error)
                bitmap != null -> Column(
                    Modifier.fillMaxWidth().verticalScroll(rememberScrollState()),
                    horizontalAlignment = Alignment.CenterHorizontally,
                ) {
                    Surface(
                        modifier = Modifier.fillMaxWidth(.94f).padding(vertical = 10.dp),
                        color = Color.White,
                        shape = RoundedCornerShape(2.dp),
                        border = BorderStroke(1.dp, Color(0xFFC9CECA)),
                        shadowElevation = 3.dp,
                    ) {
                        Image(
                            bitmap!!.asImageBitmap(),
                            contentDescription = "Trang ${page + 1} của ${pdf.title}",
                            modifier = Modifier.fillMaxWidth(),
                            contentScale = ContentScale.FillWidth,
                        )
                    }
                }
            }
        }

        Row(Modifier.fillMaxWidth().padding(vertical = 10.dp), horizontalArrangement = Arrangement.Center) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                OutlinedButton(onClick = { if (page > 0) page-- }, enabled = !loading && page > 0, contentPadding = PaddingValues(horizontal = 7.dp)) {
                    androidx.compose.material3.Icon(Icons.AutoMirrored.Outlined.ArrowBack, "Trang trước", Modifier.size(18.dp))
                }
                Text("Trang", style = MaterialTheme.typography.labelSmall, maxLines = 1)
                OutlinedTextField(
                    value = pageInput,
                    onValueChange = { value -> if (value.length <= 5 && value.all(Char::isDigit)) pageInput = value },
                    modifier = Modifier.width(72.dp),
                    singleLine = true,
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number, imeAction = ImeAction.Done),
                    keyboardActions = KeyboardActions(onDone = { pageInput.toIntOrNull()?.let { page = (it - 1).coerceIn(0, (pageCount - 1).coerceAtLeast(0)) } }),
                )
                Text("/ ${pageCount.takeIf { it > 0 } ?: "…"}", style = MaterialTheme.typography.labelSmall, maxLines = 1, softWrap = false)
                OutlinedButton(onClick = { if (page < pageCount - 1) page++ }, enabled = !loading && pageCount > 0 && page < pageCount - 1, contentPadding = PaddingValues(horizontal = 7.dp)) {
                    androidx.compose.material3.Icon(Icons.AutoMirrored.Outlined.ArrowForward, "Trang sau", Modifier.size(18.dp))
                }
            }
        }
        Text(
            "Đã lưu ${DateFormat.getDateInstance(DateFormat.MEDIUM).format(Date(pdf.createdAt))} · ${(pdf.sizeBytes / (1024.0 * 1024.0)).let { String.format("%.1f MB", it) } }",
            Modifier.align(Alignment.CenterHorizontally).padding(bottom = 8.dp),
            style = MaterialTheme.typography.labelSmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
    }
}

/** Older in-app reports used a warm page fill. Whiten only pixels matching the page-corner paper color. */
private fun normalizeReportPaper(bitmap: Bitmap) {
    if (bitmap.width < 2 || bitmap.height < 2) return
    val paper = bitmap.getPixel(0, 0)
    val red = android.graphics.Color.red(paper)
    val green = android.graphics.Color.green(paper)
    val blue = android.graphics.Color.blue(paper)
    if (red < 245 || green < 245 || blue < 235) return
    val pixels = IntArray(bitmap.width * bitmap.height)
    bitmap.getPixels(pixels, 0, bitmap.width, 0, 0, bitmap.width, bitmap.height)
    for (index in pixels.indices) {
        val pixel = pixels[index]
        if (android.graphics.Color.red(pixel) == red &&
            android.graphics.Color.green(pixel) == green &&
            android.graphics.Color.blue(pixel) == blue
        ) pixels[index] = android.graphics.Color.WHITE
    }
    bitmap.setPixels(pixels, 0, bitmap.width, 0, 0, bitmap.width, bitmap.height)
}
