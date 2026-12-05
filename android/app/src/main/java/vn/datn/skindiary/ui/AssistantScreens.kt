package vn.datn.skindiary.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.ArrowBack
import androidx.compose.material.icons.automirrored.outlined.ArrowForward
import androidx.compose.material.icons.automirrored.outlined.MenuBook
import androidx.compose.material.icons.automirrored.outlined.OpenInNew
import androidx.compose.material.icons.automirrored.outlined.Send
import androidx.compose.material.icons.outlined.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalUriHandler
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import vn.datn.skindiary.data.AssistantClient
import vn.datn.skindiary.data.AssistantReply
import vn.datn.skindiary.data.DownloadedPdf
import vn.datn.skindiary.data.KnowledgeCard
import vn.datn.skindiary.data.PdfDownloads
import androidx.compose.ui.platform.LocalContext
import androidx.compose.material.icons.outlined.DeleteOutline
import androidx.compose.material.icons.outlined.Download
import androidx.compose.material.icons.outlined.PictureAsPdf
import androidx.compose.material.icons.outlined.Visibility
import androidx.compose.material3.FilterChip
import androidx.compose.material3.IconButton
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.TextButton
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.ButtonDefaults
import java.text.DateFormat
import java.util.Date
import kotlinx.coroutines.launch

@Composable private fun SourceLink(title:String,url:String) {
    val handler=LocalUriHandler.current
    var failed by remember {mutableStateOf(false)}
    val valid=remember(url) {runCatching {java.net.URI(url).let {it.scheme=="https"&&!it.host.isNullOrBlank()}}.getOrDefault(false)}
    if(valid)TextButton(onClick={failed=runCatching {handler.openUri(url)}.isFailure},contentPadding=PaddingValues(0.dp)) {Icon(Icons.AutoMirrored.Outlined.OpenInNew,null,Modifier.size(18.dp));Spacer(Modifier.width(8.dp));Text(title.ifBlank {url},style=MaterialTheme.typography.bodyMedium)}
    else Text("Nguồn chưa có liên kết hợp lệ",style=MaterialTheme.typography.bodySmall)
    if(failed)Text("Không mở được liên kết trên thiết bị này.",style=MaterialTheme.typography.bodySmall,color=MaterialTheme.colorScheme.error)
}

@Composable fun AssistantView(client:AssistantClient,consent:Boolean,initialQuestion:String="") {
    val preferences=androidx.compose.ui.platform.LocalContext.current.getSharedPreferences("assistant",0)
    var question by remember {mutableStateOf(initialQuestion)}
    var preview by remember {mutableStateOf(preferences.getBoolean("report_preview",false))}
    var publishedReady by remember {mutableStateOf(false)}
    var available by remember {mutableStateOf(false)}
    var reportReady by remember {mutableStateOf(false)}
    var showPreviewConsent by remember {mutableStateOf(false)}
    var reportNote by remember {mutableStateOf<String?>(null)}
    var exchanges by remember {mutableStateOf<List<Pair<String,AssistantReply>>>(emptyList())}
    var error by remember {mutableStateOf<String?>(null)}
    var busy by remember {mutableStateOf(false)}
    val scope=rememberCoroutineScope()
    val scroll=rememberScrollState()
    LaunchedEffect(consent) {if(consent){runCatching {client.health()}.onSuccess {publishedReady=it.optBoolean("kb_ready")};runCatching {client.reportStatus()}.onSuccess {available=it.optBoolean("available");reportReady=it.optBoolean("ready");if(available&&!reportReady)reportNote="Tài liệu đang được lập chỉ mục (${it.optInt("indexed")}/${it.optInt("total")}). Mở lại sau."}}else{preview=false;preferences.edit().remove("report_preview").apply()}}
    if(showPreviewConsent)AlertDialog(onDismissRequest={showPreviewConsent=false},title={Text("Dùng tài liệu cho bản báo cáo?")},text={Text("Hỏi đáp trên tài liệu đã nhập, có trích dẫn nguồn. Bộ câu hỏi và ngưỡng truy xuất chưa được kiểm định đầy đủ; đây là bản thử nghiệm, không dùng để quyết định điều trị.")},confirmButton={TextButton(onClick={preview=true;preferences.edit().putBoolean("report_preview",true).apply();exchanges=emptyList();showPreviewConsent=false}) {Text("Đồng ý dùng bản thử nghiệm")}},dismissButton={TextButton(onClick={showPreviewConsent=false}) {Text("Hủy")}})
    LaunchedEffect(consent) {if(!consent){question="";exchanges=emptyList();error=null}}
    LaunchedEffect(exchanges.size,busy) {scroll.scrollTo(scroll.maxValue)}
    BoxWithConstraints(Modifier.fillMaxSize().imePadding()) {
      val gutter=if(maxWidth>=600.dp)32.dp else 20.dp
      val contentWidth=if(maxWidth>820.dp)820.dp else maxWidth
      val assistantTitleSize=if(maxWidth<400.dp)26.sp else 34.sp
      Column(Modifier.width(contentWidth).fillMaxWidth().align(Alignment.TopCenter).padding(horizontal=gutter).padding(top=10.dp,bottom=14.dp),verticalArrangement=Arrangement.spacedBy(14.dp)) {
        if(consent&&available) {
            Column(Modifier.fillMaxWidth()) {
                Row(Modifier.fillMaxWidth(),verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.End) {
                    if(!preview) {
                        Text(if(publishedReady)"Kho kiến thức đã công bố" else "Kho chính thức chưa sẵn sàng",Modifier.weight(1f),style=MaterialTheme.typography.bodySmall)
                    }
                    TextButton(enabled=!busy&&reportReady,onClick={if(preview){preview=false;preferences.edit().putBoolean("report_preview",false).apply();exchanges=emptyList()}else showPreviewConsent=true}) {Text(if(preview)"Đổi kho" else "Dùng bản báo cáo")}
                }
                reportNote?.let {Text(it,style=MaterialTheme.typography.bodySmall)}
            }
        }
        Column(Modifier.weight(1f).verticalScroll(scroll),verticalArrangement=Arrangement.spacedBy(18.dp)) {
            if(!consent){
                Surface(color=Color(0xFF25483D),contentColor=Color.White,shape=RoundedCornerShape(24.dp),border=BorderStroke(1.dp,Color.White.copy(alpha=.28f))) {
                    Column(Modifier.fillMaxWidth().padding(22.dp),verticalArrangement=Arrangement.spacedBy(12.dp)) {
                        Icon(Icons.Outlined.Lock,null,Modifier.size(26.dp),tint=Color(0xFFDCE8D9))
                        Text("Hỏi đáp đang tắt",style=MaterialTheme.typography.headlineSmall.copy(fontSize=assistantTitleSize),color=Color.White)
                        Text("Chưa có quyền gửi câu hỏi. Bạn có thể bật quyền này trong Cài đặt.",style=MaterialTheme.typography.bodyMedium,color=Color.White.copy(alpha=.86f))
                    }
                }
            }
            else if(exchanges.isEmpty()) {
                Column(verticalArrangement=Arrangement.spacedBy(12.dp)) {
                    Row(verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(11.dp)) {
                        Surface(modifier=Modifier.size(42.dp),shape=RoundedCornerShape(14.dp),color=Color(0xFFE6EBDD),contentColor=MaterialTheme.colorScheme.primary) {
                            Box(contentAlignment=Alignment.Center) {Icon(Icons.Outlined.QuestionAnswer,null,Modifier.size(22.dp))}
                        }
                        Text(if(preview)"TÀI LIỆU BÁO CÁO" else "HỎI ĐÁP CÓ NGUỒN",style=MaterialTheme.typography.labelSmall.copy(letterSpacing=1.15.sp,fontWeight=FontWeight.SemiBold),color=MaterialTheme.colorScheme.primary)
                    }
                    Text("Một câu hỏi,\nmột điều hiểu thêm.",style=MaterialTheme.typography.headlineMedium.copy(fontSize=assistantTitleSize,lineHeight=assistantTitleSize*1.16f))
                    Text("Tìm hiểu từ tài liệu y khoa đã công bố. Mỗi câu trả lời đi kèm nguồn để bạn tự kiểm tra.",style=MaterialTheme.typography.bodyMedium,color=MaterialTheme.colorScheme.onSurfaceVariant)
                    Surface(color=Color(0xFFEFF1E9),shape=RoundedCornerShape(14.dp)) {
                        Row(Modifier.fillMaxWidth().padding(horizontal=13.dp,vertical=11.dp),verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(9.dp)) {
                            Icon(Icons.Outlined.Lock,null,Modifier.size(17.dp),tint=MaterialTheme.colorScheme.primary)
                            Text("Ảnh và nhật ký không được gửi cùng câu hỏi.",style=MaterialTheme.typography.bodySmall,color=MaterialTheme.colorScheme.onSurfaceVariant)
                        }
                    }
                }
                Column(verticalArrangement=Arrangement.spacedBy(2.dp)) {
                    Text("GỢI Ý BẮT ĐẦU",style=MaterialTheme.typography.labelSmall.copy(letterSpacing=1.05.sp),color=MaterialTheme.colorScheme.onSurfaceVariant,modifier=Modifier.padding(bottom=4.dp))
                    listOf("Bệnh vảy nến có những biểu hiện nào?","Dấu hiệu thường gặp của viêm da cơ địa là gì?","Bệnh ghẻ lây truyền như thế nào?").forEachIndexed {index,suggestion->
                        Surface(onClick={question=suggestion},color=Color.Transparent,contentColor=MaterialTheme.colorScheme.onSurface,shape=RoundedCornerShape(13.dp)) {
                            Row(Modifier.fillMaxWidth().defaultMinSize(minHeight=58.dp).padding(horizontal=9.dp,vertical=9.dp),verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(12.dp)) {
                                Surface(shape=RoundedCornerShape(9.dp),color=Color(0xFFE6EBDD),contentColor=MaterialTheme.colorScheme.primary) {Text("0${index+1}",Modifier.padding(horizontal=8.dp,vertical=6.dp),style=MaterialTheme.typography.labelMedium)}
                                Text(suggestion,Modifier.weight(1f),style=MaterialTheme.typography.bodyMedium)
                                Icon(Icons.Outlined.ArrowOutward,"Điền câu hỏi",Modifier.size(18.dp),tint=MaterialTheme.colorScheme.primary)
                            }
                        }
                        if(index<2)HorizontalDivider(color=MaterialTheme.colorScheme.outlineVariant.copy(alpha=.7f))
                    }
                }
            }
            exchanges.forEach {(asked,reply)->
                Surface(Modifier.align(Alignment.End).widthIn(max=300.dp),color=MaterialTheme.colorScheme.secondaryContainer,shape=RoundedCornerShape(16.dp,16.dp,4.dp,16.dp)) {Text(asked,Modifier.padding(16.dp),style=MaterialTheme.typography.bodyLarge)}
                Surface(modifier=Modifier.fillMaxWidth(),color=Color.White.copy(alpha=.74f),contentColor=MaterialTheme.colorScheme.onSurface,shape=RoundedCornerShape(20.dp),border=BorderStroke(1.dp,MaterialTheme.colorScheme.outlineVariant.copy(alpha=.8f))) {
                    Column(Modifier.padding(16.dp),verticalArrangement=Arrangement.spacedBy(10.dp)) {
                        Row(verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(8.dp)) {
                            Icon(if(reply.sources.isNotEmpty())Icons.Outlined.Verified else Icons.Outlined.Info,null,Modifier.size(18.dp),tint=MaterialTheme.colorScheme.primary)
                            Text(when(reply.status){"answered"->"TRẢ LỜI CÓ NGUỒN";"fallback"->"TRÍCH NGUỒN TRỰC TIẾP";"blocked"->"CẦN TRAO ĐỔI VỚI BÁC SĨ";"unavailable"->"CHƯA TẠO ĐƯỢC CÂU TRẢ LỜI";else->"CHƯA ĐỦ CĂN CỨ"},style=MaterialTheme.typography.labelSmall.copy(letterSpacing=.8.sp,fontWeight=FontWeight.SemiBold),color=MaterialTheme.colorScheme.primary)
                        }
                        Text(reply.answer,style=MaterialTheme.typography.bodyLarge)
                        reply.sources.forEach {source->CitationDetails(source)}
                        Text(reply.footer,style=MaterialTheme.typography.bodySmall,color=MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                }
                HorizontalDivider()
            }
            if(busy)Row(verticalAlignment=Alignment.CenterVertically) {CircularProgressIndicator(Modifier.size(18.dp),strokeWidth=2.dp);Spacer(Modifier.width(10.dp));Text("Đang kiểm tra nguồn…")}
            error?.let {Text(it,color=MaterialTheme.colorScheme.error)}
        }
        if(consent)Surface(color=Color.White.copy(alpha=.94f),shape=RoundedCornerShape(24.dp),border=androidx.compose.foundation.BorderStroke(1.dp,Color.White),tonalElevation=3.dp) {
            Row(Modifier.fillMaxWidth().padding(7.dp),verticalAlignment=Alignment.Bottom,horizontalArrangement=Arrangement.spacedBy(8.dp)) {
                OutlinedTextField(value=question,onValueChange={question=it.take(1600)},placeholder={Text("Câu hỏi của bạn")},modifier=Modifier.weight(1f),enabled=!busy,minLines=1,maxLines=4,shape=RoundedCornerShape(18.dp))
                FilledIconButton(enabled=!busy&&question.isNotBlank(),onClick={
                    if(!busy&&question.isNotBlank()){val submitted=question;busy=true;error=null;scope.launch {
                        runCatching {client.ask(submitted,preview)}.onSuccess {exchanges=exchanges+(submitted to it);question=""}.onFailure {error="Chưa gửi được câu hỏi. Nội dung vẫn ở đây; bạn có thể thử lại."}
                        busy=false
                    }}
                },modifier=Modifier.size(56.dp)) {Icon(Icons.AutoMirrored.Outlined.Send,"Gửi câu hỏi")}
            }
        }
      }
    }
}

@Composable private fun CitationDetails(source:String) {
    val lines=remember(source) {source.lines()}
    val metadata=lines.drop(1).dropLast(1).joinToString(" · ")
    val reference=Regex("^\\[\\d+\\]").find(source)?.value.orEmpty()
    val publisher=metadata.substringBefore(" · ").takeIf {it.isNotBlank()&&!it.startsWith("Phiên bản")&&!it.startsWith("tr.")} ?: "Nguồn tài liệu"
    val pages=Regex("tr\\.\\s*[0-9, ]+").find(metadata)?.value?.trim()
    var expanded by remember(source) {mutableStateOf(false)}
    Surface(onClick={expanded=!expanded},color=Color(0xFFEFF1E9),contentColor=MaterialTheme.colorScheme.onSurface,shape=RoundedCornerShape(13.dp),border=BorderStroke(1.dp,Color(0xFFE0E5DB))) {
        Column(Modifier.fillMaxWidth().padding(horizontal=12.dp,vertical=10.dp),verticalArrangement=Arrangement.spacedBy(8.dp)) {
            Row(verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(9.dp)) {
                Icon(Icons.AutoMirrored.Outlined.MenuBook,null,Modifier.size(18.dp),tint=MaterialTheme.colorScheme.primary)
                Column(Modifier.weight(1f),verticalArrangement=Arrangement.spacedBy(2.dp)) {
                    Text(listOfNotNull("$reference $publisher",pages).joinToString(" · "),style=MaterialTheme.typography.bodyMedium,fontWeight=FontWeight.Medium)
                    Text(if(expanded)"Ẩn chi tiết nguồn" else "Xem chi tiết trích dẫn",style=MaterialTheme.typography.labelSmall,color=MaterialTheme.colorScheme.onSurfaceVariant)
                }
                Icon(if(expanded)Icons.Outlined.ExpandLess else Icons.Outlined.ExpandMore,if(expanded)"Ẩn chi tiết nguồn" else "Xem chi tiết nguồn",Modifier.size(21.dp),tint=MaterialTheme.colorScheme.primary)
            }
            if(expanded) {
                HorizontalDivider(color=MaterialTheme.colorScheme.outlineVariant)
                Text(lines.dropLast(1).joinToString("\n"),style=MaterialTheme.typography.bodySmall,color=MaterialTheme.colorScheme.onSurfaceVariant)
                SourceLink("Mở tài liệu gốc",lines.last())
            }
        }
    }
}

@Composable fun KnowledgeStatus(
    client: AssistantClient,
    consent: Boolean,
    onChat: () -> Unit,
    onOpenPdf: (DownloadedPdf) -> Unit,
) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var status by remember { mutableStateOf<String?>(null) }
    var loaded by remember { mutableStateOf(false) }
    var busy by remember { mutableStateOf(false) }
    var cards by remember { mutableStateOf(emptyList<KnowledgeCard>()) }
    var sections by remember { mutableStateOf(emptyList<String>()) }
    var selectedCard by remember { mutableStateOf<KnowledgeCard?>(null) }
    var totalChunks by remember { mutableIntStateOf(0) }
    var downloaded by remember { mutableStateOf(PdfDownloads.list(context)) }
    var showDownloads by remember { mutableStateOf(false) }
    var cataloguePage by remember { mutableIntStateOf(0) }
    var downloadsPage by remember { mutableIntStateOf(0) }
    var downloadingId by remember { mutableStateOf<String?>(null) }
    var receivedBytes by remember { mutableLongStateOf(0L) }
    var expectedBytes by remember { mutableLongStateOf(-1L) }
    var pendingDelete by remember { mutableStateOf<DownloadedPdf?>(null) }
    val pine = Color(0xFF25483D)
    val pageSize = 6

    suspend fun loadCatalogue() {
        if (busy) return
        busy = true
        status = null
        runCatching { client.catalogue() }
            .onSuccess { cards = it; loaded = true; cataloguePage = 0; status = if (it.isEmpty()) "Kho đang phục vụ chưa có tài liệu để hiển thị." else "Đã tải ${it.size} tài liệu." }
            .onFailure { status = "Không tải được danh sách. Hãy kiểm tra kết nối rồi thử lại." }
        busy = false
    }

    LaunchedEffect(consent, showDownloads) {
        if (!consent) {
            cards = emptyList(); sections = emptyList(); selectedCard = null
            totalChunks = 0; loaded = false; status = null
        } else if (!showDownloads && !loaded && !busy) loadCatalogue()
    }
    LaunchedEffect(downloaded.size) {
        val lastPage = ((downloaded.size + pageSize - 1) / pageSize - 1).coerceAtLeast(0)
        if (downloadsPage > lastPage) downloadsPage = lastPage
    }

    Surface(
        color = Color(0xFFE8EDE3), contentColor = Color(0xFF263B35),
        shape = RoundedCornerShape(26.dp), border = BorderStroke(1.dp, Color.White.copy(alpha = .92f)),
    ) {
        Column(Modifier.fillMaxWidth().padding(horizontal = 20.dp, vertical = 19.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                Text("THƯ VIỆN · TÀI LIỆU Y KHOA", Modifier.weight(1f), style = MaterialTheme.typography.labelSmall.copy(letterSpacing = 1.05.sp, fontWeight = FontWeight.SemiBold), color = pine)
                Icon(Icons.Outlined.AutoStories, null, Modifier.size(21.dp), tint = pine)
            }
            Text("Tài liệu gốc,\nluôn trong tầm tay.", style = MaterialTheme.typography.headlineMedium)
            Text("Tải PDF nguyên bản về máy, mở và quản lý ngay trong ứng dụng.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }

    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        FilterChip(
            selected = !showDownloads,
            onClick = { showDownloads = false; selectedCard = null },
            label = { Text("Khám phá") },
            leadingIcon = { Icon(Icons.Outlined.AutoStories, null, Modifier.size(17.dp)) },
        )
        FilterChip(
            selected = showDownloads,
            onClick = { showDownloads = true; downloaded = PdfDownloads.list(context) },
            label = { Text("Đã tải · ${downloaded.size}") },
            leadingIcon = { Icon(Icons.Outlined.FolderOpen, null, Modifier.size(17.dp)) },
        )
    }

    if (showDownloads) {
        Text("LƯU TRÊN THIẾT BỊ NÀY", style = MaterialTheme.typography.labelSmall.copy(letterSpacing = 1.sp, fontWeight = FontWeight.SemiBold), color = pine)
        if (downloaded.isEmpty()) {
            Surface(color = Color.White.copy(alpha = .82f), shape = RoundedCornerShape(22.dp), border = BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant)) {
                Column(Modifier.fillMaxWidth().padding(22.dp), verticalArrangement = Arrangement.spacedBy(9.dp)) {
                    Icon(Icons.Outlined.PictureAsPdf, null, Modifier.size(28.dp), tint = pine)
                    Text("Kệ PDF đang trống", style = MaterialTheme.typography.titleLarge)
                    Text("Tải tài liệu ở mục Khám phá. Bản gốc sẽ được giữ trong ứng dụng để mở cả khi ngoại tuyến.", style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    TextButton(onClick = { showDownloads = false }) { Text("Khám phá tài liệu") }
                }
            }
        } else {
            val totalSize = downloaded.sumOf { it.sizeBytes }
            val pageCount = (downloaded.size + pageSize - 1) / pageSize
            val safePage = downloadsPage.coerceAtMost((pageCount - 1).coerceAtLeast(0))
            Text("${downloaded.size} tài liệu · ${formatPdfBytes(totalSize)}", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            downloaded.drop(safePage * pageSize).take(pageSize).forEach { pdf ->
                DownloadedPdfCard(pdf, onOpen = { onOpenPdf(pdf) }, onDelete = { pendingDelete = pdf })
            }
            if (pageCount > 1) LibraryPagination(safePage, pageCount, downloaded.size, pageSize) { downloadsPage = it }
        }
    } else if (!consent) {
        Surface(color = Color.White.copy(alpha = .82f), shape = RoundedCornerShape(22.dp), border = BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant)) {
            Column(Modifier.fillMaxWidth().padding(22.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(9.dp)) {
                    Icon(Icons.Outlined.Lock, null, Modifier.size(20.dp), tint = pine)
                    Text("Chưa bật kết nối kho trực tuyến", style = MaterialTheme.typography.titleMedium)
                }
                Text("Bạn vẫn mở được các PDF đã tải ở mục Đã tải. Để xem danh sách công bố và hỏi đáp có nguồn, hãy bật quyền gửi câu hỏi trong Cài đặt.", style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
                Button(onClick = onChat, modifier = Modifier.fillMaxWidth().heightIn(min = 52.dp), shape = RoundedCornerShape(15.dp), colors = ButtonDefaults.buttonColors(containerColor = pine, contentColor = Color.White)) { Text("Xem quyền hỏi đáp") }
            }
        }
    } else if (selectedCard == null) {
        if (cards.isEmpty() && (loaded || !busy)) {
            Surface(color = Color.White.copy(alpha = .82f), shape = RoundedCornerShape(22.dp), border = BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant)) {
                Column(Modifier.fillMaxWidth().padding(20.dp), verticalArrangement = Arrangement.spacedBy(9.dp)) {
                    Text(if (loaded) "KHO ĐANG PHỤC VỤ" else "KẾT NỐI KHO TÀI LIỆU", style = MaterialTheme.typography.labelSmall.copy(letterSpacing = 1.1.sp), color = pine)
                    Text(if (loaded) "Chưa có tài liệu được công bố" else "Chưa lấy được danh sách", style = MaterialTheme.typography.titleLarge)
                    Text(if (loaded) "Tài liệu sẽ xuất hiện sau khi được duyệt và công bố." else "Kiểm tra kết nối rồi thử lại.", style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
        }
        if (busy && cards.isEmpty()) {
            Row(Modifier.fillMaxWidth().padding(vertical = 12.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                CircularProgressIndicator(Modifier.size(19.dp), strokeWidth = 2.dp, color = pine)
                Text("Đang tải danh sách tài liệu…", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }
        status?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = if (it.startsWith("Không") || it.startsWith("Chưa")) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onSurfaceVariant) }
        if (!busy && !loaded) OutlinedButton(onClick = { scope.launch { loadCatalogue() } }, modifier = Modifier.fillMaxWidth()) {
            Icon(Icons.Outlined.Refresh, null); Spacer(Modifier.width(7.dp)); Text("Thử tải lại")
        }
        if (cards.isNotEmpty()) {
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                Text("${cards.size} tài liệu", Modifier.weight(1f), style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
                TextButton(enabled = !busy, onClick = { scope.launch { loadCatalogue() } }, contentPadding = PaddingValues(horizontal = 8.dp, vertical = 0.dp)) {
                    Icon(Icons.Outlined.Refresh, null, Modifier.size(16.dp)); Spacer(Modifier.width(5.dp)); Text("Làm mới")
                }
            }
        }
        val pageCount = (cards.size + pageSize - 1) / pageSize
        val safePage = cataloguePage.coerceAtMost((pageCount - 1).coerceAtLeast(0))
        cards.drop(safePage * pageSize).take(pageSize).forEachIndexed { pageOffset, card ->
            val index = safePage * pageSize + pageOffset
            val metadata = listOfNotNull(card.publisher, card.publicationYear?.let { "$it" }, "${card.chunkCount} đoạn", card.pages.takeIf { it.isNotEmpty() }?.let { "tr. ${it.first()}–${it.last()}" }).joinToString(" · ")
            val featured = index == 0
            Surface(
                enabled = !busy,
                onClick = { busy = true; sections = emptyList(); status = null; scope.launch {
                    runCatching { client.libraryDocument(card.id) }
                        .onSuccess { page -> sections = page.chunks; totalChunks = page.totalChunks; selectedCard = card }
                        .onFailure { status = "Chưa mở được nội dung tài liệu. Hãy thử lại." }
                    busy = false
                } },
                modifier = Modifier.fillMaxWidth(),
                color = if (featured) pine else Color.White.copy(alpha = .78f),
                contentColor = if (featured) Color.White else MaterialTheme.colorScheme.onSurface,
                shape = RoundedCornerShape(if (featured) 22.dp else 17.dp),
                border = BorderStroke(1.dp, if (featured) Color.White.copy(alpha = .24f) else MaterialTheme.colorScheme.outlineVariant),
            ) {
                Column(Modifier.fillMaxWidth().padding(if (featured) 19.dp else 15.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                        if (featured) Text("01", style = MaterialTheme.typography.headlineMedium, color = Color(0xFFDCE8D9))
                        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                            if (featured) Text("TÀI LIỆU NỔI BẬT", style = MaterialTheme.typography.labelSmall.copy(letterSpacing = 1.sp), color = Color(0xFFDCE8D9))
                            Text(card.title, style = if (featured) MaterialTheme.typography.titleLarge else MaterialTheme.typography.titleMedium)
                        }
                        Icon(Icons.AutoMirrored.Outlined.ArrowForward, null, tint = if (featured) Color.White else pine)
                    }
                    Text(metadata, style = MaterialTheme.typography.bodySmall, color = if (featured) Color.White.copy(alpha = .82f) else MaterialTheme.colorScheme.onSurfaceVariant)
                    PdfDownloadAction(
                        card = card,
                        downloaded = downloaded.firstOrNull { it.id == card.id },
                        downloading = downloadingId == card.id,
                        received = receivedBytes,
                        total = expectedBytes,
                        featured = featured,
                        onDownload = {
                            if (downloadingId == null) scope.launch {
                                downloadingId = card.id; receivedBytes = 0; expectedBytes = -1
                                runCatching { PdfDownloads.download(context, card) { received, total -> receivedBytes = received; expectedBytes = total } }
                                    .onSuccess { downloaded = PdfDownloads.list(context); status = "Đã lưu bản PDF gốc trong ứng dụng." }
                                    .onFailure { status = it.message ?: "Không tải được PDF. Hãy thử lại." }
                                downloadingId = null
                            }
                        },
                        onOpen = { pdf -> onOpenPdf(pdf) },
                        onDelete = { pdf -> pendingDelete = pdf },
                    )
                }
            }
        }
        if (pageCount > 1) LibraryPagination(safePage, pageCount, cards.size, pageSize) { cataloguePage = it }
    } else {
        TextButton(onClick = { selectedCard = null; sections = emptyList(); status = null }, contentPadding = PaddingValues(horizontal = 0.dp, vertical = 4.dp)) {
            Icon(Icons.AutoMirrored.Outlined.ArrowBack, null); Spacer(Modifier.width(6.dp)); Text("Danh sách tài liệu")
        }
        Surface(color = Color.White.copy(alpha = .84f), shape = RoundedCornerShape(21.dp), border = BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant)) {
            Column(Modifier.fillMaxWidth().padding(18.dp), verticalArrangement = Arrangement.spacedBy(7.dp)) {
                Text("TÀI LIỆU ĐANG ĐỌC", style = MaterialTheme.typography.labelSmall.copy(letterSpacing = 1.1.sp), color = pine)
                Text(selectedCard!!.title, style = MaterialTheme.typography.titleLarge)
                Text(listOfNotNull(selectedCard!!.publisher, selectedCard!!.publicationYear?.let { "$it" }).joinToString(" · "), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                PdfDownloadAction(
                    card = selectedCard!!,
                    downloaded = downloaded.firstOrNull { it.id == selectedCard!!.id },
                    downloading = downloadingId == selectedCard!!.id,
                    received = receivedBytes, total = expectedBytes, featured = false,
                    onDownload = {
                        val card = selectedCard!!
                        if (downloadingId == null) scope.launch {
                            downloadingId = card.id; receivedBytes = 0; expectedBytes = -1
                            runCatching { PdfDownloads.download(context, card) { received, total -> receivedBytes = received; expectedBytes = total } }
                                .onSuccess { downloaded = PdfDownloads.list(context); status = "Đã lưu bản PDF gốc trong ứng dụng." }
                                .onFailure { status = it.message ?: "Không tải được PDF. Hãy thử lại." }
                            downloadingId = null
                        }
                    },
                    onOpen = onOpenPdf,
                    onDelete = { pendingDelete = it },
                )
                SourceLink("Mở nguồn tài liệu", selectedCard!!.sourceUrl)
                LinearProgressIndicator(progress = { if (totalChunks == 0) 0f else sections.size.toFloat() / totalChunks.toFloat() }, modifier = Modifier.fillMaxWidth(), color = pine, trackColor = Color(0xFFE6EBE1))
                Text("Đang hiển thị ${sections.size} / $totalChunks đoạn", style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }
        sections.forEach { section ->
            val parts = section.split("\n\nNguồn: ", limit = 2)
            Surface(color = Color.White.copy(alpha = .72f), shape = RoundedCornerShape(17.dp), border = BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant)) {
                Column(Modifier.fillMaxWidth().padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text(parts[0], style = MaterialTheme.typography.bodyLarge)
                    if (parts.size == 2) {
                        val sourceLines = parts[1].lines()
                        if (sourceLines.size > 1) Text(sourceLines.dropLast(1).joinToString(" · "), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        sourceLines.lastOrNull()?.let { SourceLink("Mở nguồn gốc", it) }
                    }
                }
            }
        }
        if (sections.size < totalChunks) Button(enabled = !busy, onClick = { busy = true; scope.launch {
            runCatching { client.libraryDocument(selectedCard!!.id, sections.size) }
                .onSuccess { sections += it.chunks }
                .onFailure { status = "Chưa tải thêm được nội dung. Hãy thử lại." }
            busy = false
        } }, modifier = Modifier.fillMaxWidth().heightIn(min = 52.dp), shape = RoundedCornerShape(15.dp), colors = ButtonDefaults.buttonColors(containerColor = pine, contentColor = Color.White)) {
            Text(if (busy) "Đang tải…" else "Tải thêm đoạn")
        }
        status?.let { Text(it, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall) }
    }

    if (consent) Surface(onClick = onChat, color = Color(0xFFECEFE7), contentColor = MaterialTheme.colorScheme.onSurface, shape = RoundedCornerShape(18.dp), border = BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant)) {
        Row(Modifier.fillMaxWidth().padding(horizontal = 15.dp, vertical = 13.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            Surface(modifier = Modifier.size(38.dp), shape = RoundedCornerShape(12.dp), color = Color.White.copy(alpha = .75f), contentColor = pine) {
                Box(contentAlignment = Alignment.Center) { Icon(Icons.Outlined.QuestionAnswer, null, Modifier.size(20.dp)) }
            }
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                Text("Cần hỏi thêm?", style = MaterialTheme.typography.titleSmall)
                Text("Mở trợ lý có trích dẫn nguồn.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
            Icon(Icons.AutoMirrored.Outlined.ArrowForward, null, tint = pine)
        }
    }

    pendingDelete?.let { pdf ->
        AlertDialog(
            onDismissRequest = { pendingDelete = null },
            title = { Text("Xóa bản PDF đã tải?") },
            text = { Text("“${pdf.title}” sẽ bị xóa khỏi thiết bị này. Bạn có thể tải lại sau.") },
            confirmButton = {
                TextButton(onClick = {
                    runCatching { PdfDownloads.delete(context, pdf) }
                        .onSuccess { downloaded = PdfDownloads.list(context); status = "Đã xóa bản PDF khỏi thiết bị." }
                        .onFailure { status = it.message ?: "Không xóa được file PDF." }
                    pendingDelete = null
                }) { Text("Xóa bản tải") }
            },
            dismissButton = { TextButton(onClick = { pendingDelete = null }) { Text("Giữ lại") } },
        )
    }
}

@Composable
private fun LibraryPagination(page: Int, pageCount: Int, totalItems: Int, pageSize: Int, onPageChange: (Int) -> Unit) {
    val first = page * pageSize + 1
    val last = minOf(totalItems, (page + 1) * pageSize)
    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        IconButton(enabled = page > 0, onClick = { onPageChange(page - 1) }) {
            Icon(Icons.AutoMirrored.Outlined.ArrowBack, "Trang trước")
        }
        Text("Trang ${page + 1} / $pageCount · $first–$last / $totalItems", Modifier.weight(1f), style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 1, textAlign = androidx.compose.ui.text.style.TextAlign.Center)
        IconButton(enabled = page < pageCount - 1, onClick = { onPageChange(page + 1) }) {
            Icon(Icons.AutoMirrored.Outlined.ArrowForward, "Trang sau")
        }
    }
}

@Composable
private fun PdfDownloadAction(
    card: KnowledgeCard,
    downloaded: DownloadedPdf?,
    downloading: Boolean,
    received: Long,
    total: Long,
    featured: Boolean,
    onDownload: () -> Unit,
    onOpen: (DownloadedPdf) -> Unit,
    onDelete: (DownloadedPdf) -> Unit,
) {
    val content = if (featured) Color.White else Color(0xFF25483D)
    if (downloading) {
        Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            if (total > 0) LinearProgressIndicator(progress = { (received.toFloat() / total).coerceIn(0f, 1f) }, modifier = Modifier.fillMaxWidth(), color = if (featured) Color.White else content, trackColor = content.copy(alpha = .2f))
            else LinearProgressIndicator(modifier = Modifier.fillMaxWidth(), color = if (featured) Color.White else content, trackColor = content.copy(alpha = .2f))
            Text(if (total > 0) "Đang tải ${formatPdfBytes(received)} / ${formatPdfBytes(total)}" else "Đang tải · ${formatPdfBytes(received)}", style = MaterialTheme.typography.labelSmall, color = if (featured) Color.White else content)
        }
    } else if (downloaded != null) {
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            FilledTonalButton(onClick = { onOpen(downloaded) }, modifier = Modifier.weight(1f)) {
                Icon(Icons.Outlined.PictureAsPdf, null); Spacer(Modifier.width(8.dp)); Text("Mở PDF · ${formatPdfBytes(downloaded.sizeBytes)}")
            }
            IconButton(onClick = { onDelete(downloaded) }) { Icon(Icons.Outlined.DeleteOutline, "Xóa bản tải", tint = if (featured) Color.White else content) }
        }
    } else {
        OutlinedButton(onClick = onDownload, modifier = Modifier.fillMaxWidth(), border = BorderStroke(1.dp, content.copy(alpha = .46f))) {
            Icon(Icons.Outlined.Download, null, tint = content); Spacer(Modifier.width(8.dp)); Text("Tải PDF gốc", color = content)
        }
    }
}

@Composable
private fun DownloadedPdfCard(pdf: DownloadedPdf, onOpen: () -> Unit, onDelete: () -> Unit) {
    Surface(color = Color.White.copy(alpha = .88f), shape = RoundedCornerShape(19.dp), border = BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant)) {
        Column(Modifier.fillMaxWidth().padding(15.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Row(verticalAlignment = Alignment.Top, horizontalArrangement = Arrangement.spacedBy(11.dp)) {
                Surface(color = Color(0xFFE8EDE3), shape = RoundedCornerShape(12.dp)) {
                    Box(Modifier.size(41.dp), contentAlignment = Alignment.Center) { Icon(Icons.Outlined.PictureAsPdf, null, tint = Color(0xFF25483D)) }
                }
                Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    Text(pdf.title, style = MaterialTheme.typography.titleSmall)
                    Text(listOfNotNull(pdf.publisher, formatPdfBytes(pdf.sizeBytes), DateFormat.getDateInstance(DateFormat.MEDIUM).format(Date(pdf.downloadedAt))).joinToString(" · "), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
            Row(verticalAlignment = Alignment.CenterVertically) {
                FilledTonalButton(onClick = onOpen, modifier = Modifier.weight(1f)) { Icon(Icons.Outlined.Visibility, null); Spacer(Modifier.width(8.dp)); Text("Mở trong app") }
                IconButton(onClick = onDelete) { Icon(Icons.Outlined.DeleteOutline, "Xóa bản tải", tint = MaterialTheme.colorScheme.error) }
            }
        }
    }
}

private fun formatPdfBytes(bytes: Long): String = when {
    bytes >= 1024L * 1024L -> String.format("%.1f MB", bytes / (1024.0 * 1024.0))
    bytes >= 1024L -> String.format("%.0f KB", bytes / 1024.0)
    else -> "$bytes B"
}
