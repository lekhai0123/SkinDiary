package vn.datn.skindiary.ui

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.DeleteOutline
import androidx.compose.material.icons.outlined.FolderOpen
import androidx.compose.material.icons.outlined.PictureAsPdf
import androidx.compose.material.icons.outlined.SaveAlt
import androidx.compose.material.icons.outlined.Visibility
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import vn.datn.skindiary.data.JournalPdfExport
import vn.datn.skindiary.data.JournalPdfExports
import vn.datn.skindiary.data.LocalPdf
import java.text.DateFormat
import java.util.Date

@Composable
fun JournalPdfExportsScreen(
    onOpen: (LocalPdf) -> Unit,
    onSaveCopy: (LocalPdf) -> Unit,
) {
    val context = LocalContext.current
    var files by remember { mutableStateOf(JournalPdfExports.list(context)) }
    var deleteTarget by remember { mutableStateOf<JournalPdfExport?>(null) }
    val pine = Color(0xFF25483D)

    Column(
        Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 18.dp, vertical = 16.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp),
    ) {
        Surface(color = Color(0xFFE8EDE3), contentColor = Color(0xFF263B35), shape = RoundedCornerShape(25.dp), border = BorderStroke(1.dp, Color.White)) {
            Column(Modifier.fillMaxWidth().padding(20.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                        Text("HỒ SƠ CỦA BẠN", style = MaterialTheme.typography.labelSmall.copy(letterSpacing = 1.15.sp, fontWeight = FontWeight.SemiBold), color = pine)
                        Text("PDF đã xuất", style = MaterialTheme.typography.headlineMedium)
                    }
                    Icon(Icons.Outlined.FolderOpen, null, Modifier.size(25.dp), tint = pine)
                }
                Text("Mở lại báo cáo, lưu một bản sao ra thư mục bạn chọn hoặc xóa file không còn cần.", style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
                Text("${files.size} file · ${formatExportSize(files.sumOf { it.sizeBytes })} đang lưu trong ứng dụng", style = MaterialTheme.typography.labelMedium, color = pine)
            }
        }

        if (files.isEmpty()) {
            Surface(color = Color.White.copy(alpha = .88f), contentColor = MaterialTheme.colorScheme.onSurface, shape = RoundedCornerShape(22.dp), border = BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant)) {
                Column(Modifier.fillMaxWidth().padding(23.dp), verticalArrangement = Arrangement.spacedBy(10.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                    Icon(Icons.Outlined.PictureAsPdf, null, Modifier.size(36.dp), tint = pine)
                    Text("Chưa có báo cáo PDF", style = MaterialTheme.typography.titleLarge)
                    Text("Vào Theo dõi, chọn một vùng da rồi nhấn “Xuất nhật ký vùng này · PDF”. Báo cáo sẽ được lưu tại đây.", style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
        } else {
            files.forEach { pdf ->
                Surface(color = Color.White.copy(alpha = .92f), shape = RoundedCornerShape(19.dp), border = BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant)) {
                    Column(Modifier.fillMaxWidth().padding(15.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                        Row(verticalAlignment = Alignment.Top, horizontalArrangement = Arrangement.spacedBy(11.dp)) {
                            Surface(color = Color(0xFFE8EDE3), shape = RoundedCornerShape(12.dp)) {
                                Box(Modifier.size(43.dp), contentAlignment = Alignment.Center) { Icon(Icons.Outlined.PictureAsPdf, null, tint = pine) }
                            }
                            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                                Text(pdf.title, style = MaterialTheme.typography.titleSmall)
                                Text(pdf.subtitle, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                                Text("${DateFormat.getDateTimeInstance(DateFormat.MEDIUM, DateFormat.SHORT).format(Date(pdf.createdAt))} · ${formatExportSize(pdf.sizeBytes)}", style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                            }
                        }
                        Column(verticalArrangement = Arrangement.spacedBy(5.dp)) {
                            FilledTonalButton(onClick = { onOpen(pdf.asLocalPdf()) }, modifier = Modifier.fillMaxWidth()) {
                                Icon(Icons.Outlined.Visibility, null); Spacer(Modifier.width(7.dp)); Text("Mở trong app")
                            }
                            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                                OutlinedButton(onClick = { onSaveCopy(pdf.asLocalPdf()) }, modifier = Modifier.weight(1f)) {
                                    Icon(Icons.Outlined.SaveAlt, null); Spacer(Modifier.width(5.dp)); Text("Lưu bản sao")
                                }
                                IconButton(onClick = { deleteTarget = pdf }) { Icon(Icons.Outlined.DeleteOutline, "Xóa PDF", tint = MaterialTheme.colorScheme.error) }
                            }
                        }
                    }
                }
            }
        }

        Surface(color = Color(0xFFF1EEE6), shape = RoundedCornerShape(15.dp)) {
            Text("PDF được lưu riêng trong vùng ứng dụng nhưng không được mã hóa. “Lưu bản sao” tạo file giống hệt để bạn chọn thư mục ngoài.", Modifier.padding(14.dp), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }

    deleteTarget?.let { pdf ->
        AlertDialog(
            onDismissRequest = { deleteTarget = null },
            title = { Text("Xóa báo cáo PDF?") },
            text = { Text("“${pdf.title}” sẽ bị xóa khỏi thiết bị này. Thao tác này không xóa ảnh và ghi chú trong nhật ký.") },
            confirmButton = {
                TextButton(onClick = {
                    runCatching { JournalPdfExports.delete(context, pdf) }
                    files = JournalPdfExports.list(context)
                    deleteTarget = null
                }) { Text("Xóa PDF") }
            },
            dismissButton = { TextButton(onClick = { deleteTarget = null }) { Text("Giữ lại") } },
        )
    }
}

private fun formatExportSize(bytes: Long): String = when {
    bytes >= 1024L * 1024L -> String.format("%.1f MB", bytes / (1024.0 * 1024.0))
    bytes >= 1024L -> String.format("%.0f KB", bytes / 1024.0)
    else -> "$bytes B"
}
