package vn.datn.skindiary

import android.app.Activity
import android.os.Build
import android.os.Bundle
import android.graphics.Bitmap
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.semantics.contentDescription
import vn.datn.skindiary.data.JournalRepository
import vn.datn.skindiary.data.JournalScan
import vn.datn.skindiary.data.BackendEndpoint
import vn.datn.skindiary.data.JournalPdfExports
import vn.datn.skindiary.data.LocalPdf
import vn.datn.skindiary.data.asLocalPdf
import vn.datn.skindiary.media.CameraScreen
import vn.datn.skindiary.media.Images
import vn.datn.skindiary.ui.*
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.animation.*
import androidx.compose.animation.core.*
import androidx.compose.foundation.background
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.ArrowBack
import androidx.compose.material.icons.automirrored.outlined.Chat
import androidx.compose.material.icons.automirrored.outlined.ArrowForward
import androidx.compose.material.icons.automirrored.outlined.FactCheck
import androidx.compose.material.icons.automirrored.outlined.MenuBook
import androidx.compose.material.icons.outlined.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.rotate
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.tooling.preview.Preview
import androidx.core.view.WindowInsetsControllerCompat
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import vn.datn.skindiary.domain.*

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge(
            statusBarStyle = SystemBarStyle.light(android.graphics.Color.TRANSPARENT, android.graphics.Color.TRANSPARENT),
            navigationBarStyle = SystemBarStyle.light(android.graphics.Color.TRANSPARENT, android.graphics.Color.TRANSPARENT),
        )
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
            window.navigationBarDividerColor = android.graphics.Color.TRANSPARENT
        }
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            window.isNavigationBarContrastEnforced = false
        }
        setContent { DiaryTheme { DiaryApp() } }
    }
}

private val Pine = Color(0xFF315D49)
private val Warm = Color(0xFFFAF7F0)
private val Ink = Color(0xFF263B35)
private val Soft = Color(0xFFE6EBDD)
private val Muted = Color(0xFF5B6863)
private val DiarySerif = FontFamily(Font(R.font.lora))

@Composable
fun DiaryTheme(content: @Composable () -> Unit) {
    MaterialTheme(colorScheme = lightColorScheme(
        primary = Pine, onPrimary = Color.White,
        background = Warm, onBackground = Ink,
        surface = Warm, onSurface = Ink,
        surfaceVariant = Soft, onSurfaceVariant = Muted,
        secondaryContainer = Soft, onSecondaryContainer = Pine,
        surfaceContainerHighest = Soft, outline = Muted,
        surfaceContainerHigh = Color(0xFFF3F1EA), surfaceContainer = Color(0xFFF3F1EA),
        surfaceContainerLow = Color(0xFFF8F6F0),
        outlineVariant = Color(0xFFDFE4DD),
    ), typography = Typography(
        headlineLarge = TextStyle(fontFamily=DiarySerif,fontWeight=FontWeight.Normal,fontSize=32.sp,lineHeight=40.sp),
        headlineMedium = TextStyle(fontFamily=DiarySerif,fontWeight=FontWeight.Normal,fontSize=28.sp,lineHeight=36.sp),
        titleLarge = TextStyle(fontWeight=FontWeight.Medium,fontSize=22.sp,lineHeight=28.sp),
        titleMedium = TextStyle(fontWeight=FontWeight.Medium,fontSize=18.sp,lineHeight=24.sp),
        bodyLarge = TextStyle(fontSize=16.sp,lineHeight=25.sp),
        bodyMedium = TextStyle(fontSize=15.sp,lineHeight=23.sp),
        bodySmall = TextStyle(fontSize=13.sp,lineHeight=19.sp),
    ), content = content)
}

private enum class Screen { Onboarding, Home, Capture, Result, Detail, Screening, Library, ExportedPdfs, PdfReader, Settings, Chat, Camera, PhotoReview }

@Composable
private fun DiaryTopBar(screen:Screen,onBack:()->Unit,onSettings:()->Unit) {
    val title=when(screen) {
        Screen.Home->"Nhật ký da"
        Screen.Detail->"Dòng thời gian ảnh"
        Screen.Chat->"Hỏi đáp có nguồn"
        Screen.Library->"Thư viện y khoa"
        Screen.ExportedPdfs->"PDF đã xuất"
        Screen.PdfReader->"Đọc tài liệu PDF"
        Screen.Settings->"Quyền riêng tư"
        Screen.Screening->"Kiểm tra dấu hiệu"
        Screen.PhotoReview->"Ảnh quan sát"
        Screen.Result->"Kết quả tham khảo"
        Screen.Capture->"Ghi nhận mới"
        else->"Nhật ký da"
    }
    val mainTab = screen in listOf(Screen.Home,Screen.Detail,Screen.Chat,Screen.Library)
    val transparent = screen==Screen.Home
    val foreground = if(transparent) Color.White else Ink
    val accent = if(transparent) Color.White else Pine
    Surface(
        modifier=(if(transparent) Modifier.fillMaxWidth() else Modifier.fillMaxWidth().background(Color(0xEEF5F1E8))).statusBarsPadding(),
        color=if(transparent) Color.Transparent else Color(0xEEF5F1E8),contentColor=foreground,
        shape=RoundedCornerShape(bottomStart=22.dp,bottomEnd=22.dp),
        border=if(transparent) BorderStroke(0.dp,Color.Transparent) else BorderStroke(1.dp,Color.White.copy(alpha=.9f)),
        shadowElevation=if(transparent) 0.dp else 3.dp,
    ) {
        Row(Modifier.fillMaxWidth().height(64.dp).padding(horizontal=12.dp),verticalAlignment=Alignment.CenterVertically) {
            if(mainTab) {
                Surface(
                    modifier=Modifier.size(42.dp),
                    shape=RoundedCornerShape(14.dp),
                    color=if(transparent) Color.White.copy(alpha=.18f) else Pine.copy(alpha=.10f),
                    contentColor=accent,
                ) {
                    Box(contentAlignment=Alignment.Center) {
                        Icon(Icons.Outlined.AutoStories,"Nhật ký da",modifier=Modifier.size(23.dp))
                    }
                }
                Spacer(Modifier.width(12.dp))
            } else {
                IconButton(onClick=onBack,modifier=Modifier.size(44.dp)) { Icon(Icons.AutoMirrored.Outlined.ArrowBack,"Về trang chủ",tint=Pine) }
                Spacer(Modifier.width(4.dp))
            }
            Column(Modifier.weight(1f),verticalArrangement=Arrangement.spacedBy(1.dp)) {
                Text("NHẬT KÝ ẤM ÁP",style=MaterialTheme.typography.labelSmall.copy(letterSpacing=1.25.sp,fontWeight=FontWeight.SemiBold),color=accent.copy(alpha=.88f))
                Text(title,style=MaterialTheme.typography.titleMedium.copy(fontFamily=DiarySerif),color=foreground,maxLines=1)
            }
            if(screen!=Screen.Settings&&screen!=Screen.PdfReader) IconButton(onClick=onSettings,modifier=Modifier.size(44.dp)) { Icon(Icons.Outlined.Tune,"Cài đặt",tint=accent) }
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class, ExperimentalAnimationApi::class)
@Composable
fun DiaryApp() {
    val context=LocalContext.current
    val view=LocalView.current
    val imeVisible=WindowInsets.ime.getBottom(androidx.compose.ui.platform.LocalDensity.current)>0
    val backendEndpoint=remember { BackendEndpoint(context) }
    val repository=remember { JournalRepository(context,backendOrigin=backendEndpoint::current,backendToken=backendEndpoint::accessToken) }
    DisposableEffect(repository) {onDispose {repository.close()}}
    val assistant=remember { vn.datn.skindiary.data.AssistantClient(repository::textConsent,backendEndpoint::exchange) }
    var screen by remember { mutableStateOf(if(repository.onboardingDone()) Screen.Home else Screen.Onboarding) }
    var activePdf by remember { mutableStateOf<LocalPdf?>(null) }
    var readerBackScreen by remember { mutableStateOf(Screen.Library) }
    var exportedPdfsReturn by remember { mutableStateOf(Screen.Detail) }
    SideEffect {
        val window=(view.context as? Activity)?.window
        if(window!=null) WindowInsetsControllerCompat(window,view).isAppearanceLightStatusBars=screen!=Screen.Home
    }
    var storage by remember { mutableStateOf(repository.storageConsent()) }
    var textConsent by remember { mutableStateOf(repository.textConsent()) }
    var demoMode by remember { mutableStateOf(false) }
    var chatPrefill by remember {mutableStateOf("")}
    var showTextConsent by remember {mutableStateOf(false)}
    fun openChat(question:String="") {chatPrefill=question;if(textConsent)screen=Screen.Chat else showTextConsent=true}
    var photo by remember { mutableStateOf<Bitmap?>(null) }
    var scans by remember { mutableStateOf<List<JournalScan>>(emptyList()) }
    var selectedLesion by remember { mutableStateOf<String?>(null) }
    var journalError by remember { mutableStateOf<String?>(null) }
    var showSave by remember { mutableStateOf(false) }
    var showStorageConsent by remember {mutableStateOf(false)}
    var exportScans by remember {mutableStateOf<List<JournalScan>>(emptyList())}
    var showExport by remember {mutableStateOf(false)}
    var exportingPdf by remember { mutableStateOf(false) }
    var copyTarget by remember { mutableStateOf<LocalPdf?>(null) }
    var saveBusy by remember { mutableStateOf(false) }
    var showClear by remember { mutableStateOf(false) }
    var result by remember { mutableStateOf<AnalysisResult?>(null) }
    var ruleStatus by remember { mutableStateOf<Boolean?>(null) }
    var scanCount by remember { mutableIntStateOf(0) }
    var saved by remember { mutableStateOf(false) }
    var reducedMotion by rememberSaveable { mutableStateOf(context.getSharedPreferences("appearance",0).getBoolean("reduced_motion",false)) }
    var backendUrl by remember { mutableStateOf(backendEndpoint.current()) }
    var backendToken by remember { mutableStateOf(backendEndpoint.accessToken().orEmpty()) }
    val snack = remember { SnackbarHostState() }
    val scope = rememberCoroutineScope()
    fun message(value: String) { scope.launch { snack.showSnackbar(value) } }
    fun reload() { scope.launch { runCatching { repository.load() }.onSuccess { scans=it; journalError=null }.onFailure { journalError="Không đọc được nhật ký máy chủ: hãy kiểm tra kết nối. Nếu lỗi khóa mã hóa, dữ liệu sẽ không bị ghi đè." } } }
    LaunchedEffect(Unit) { reload() }
    fun setConsents(nextStorage:Boolean,nextText:Boolean) { repository.setConsent(nextStorage,nextText); storage=nextStorage; textConsent=nextText }
    fun newCapture(lesion:String?=null) { result=null; ruleStatus=null; saved=false; photo=null; selectedLesion=lesion; screen=if(demoMode) Screen.Capture else Screen.Camera }
    val picker=rememberLauncherForActivityResult(ActivityResultContracts.PickVisualMedia()) { uri ->
        if(uri!=null) scope.launch {
            runCatching { Images.read(context,uri) }.onSuccess { photo=it; result=null; ruleStatus=null; screen=Screen.PhotoReview }.onFailure { message("Không đọc được ảnh. Hãy chọn ảnh khác.") }
        }
    }
    val filePicker=rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) {uri->
        if(uri!=null)scope.launch {
            runCatching {Images.read(context,uri)}.onSuccess {photo=it;result=null;ruleStatus=null;saved=false;screen=Screen.PhotoReview}.onFailure {message("Không đọc được tệp ảnh. Hãy chọn ảnh JPEG hoặc PNG khác.")}
        }
    }
    fun pickImage() { if(demoMode)newCapture() else { result=null;ruleStatus=null;photo=null; picker.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly)) } }
    val exportPicker=rememberLauncherForActivityResult(ActivityResultContracts.CreateDocument("application/pdf")) {uri->
        val source=copyTarget;copyTarget=null
        if(uri!=null&&source!=null)scope.launch {
            runCatching {kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) {
                context.contentResolver.openOutputStream(uri)?.use { output -> source.file.inputStream().buffered().use { input -> input.copyTo(output) } }?:error("Không mở được file đích")
            }}.onSuccess {message("Đã lưu bản sao PDF nguyên vẹn")}.onFailure {message("Không lưu được bản sao PDF. Hãy thử lại.")}
        }
    }
    if(showExport)AlertDialog(
        onDismissRequest={if(!exportingPdf){showExport=false;exportScans=emptyList()}},
        title={Text("Tạo PDF nhật ký?")},
        text={Text("PDF gồm ảnh, vị trí và ghi chú của vùng đang xem. Bản lưu trong app không được mã hóa như nhật ký ảnh; app giữ file trong vùng riêng trên thiết bị rồi mở trực tiếp. Bạn có thể quản lý hoặc lưu một bản sao ra thư mục ngoài.")},
        confirmButton={TextButton(enabled=!exportingPdf,onClick={
            val chosen=exportScans.toList();showExport=false;exportScans=emptyList();exportingPdf=true
            scope.launch {
                runCatching { JournalPdfExports.create(context,chosen) }
                    .onSuccess { pdf -> activePdf=pdf.asLocalPdf();readerBackScreen=Screen.ExportedPdfs;screen=Screen.PdfReader;message("Đã tạo và lưu PDF trong ứng dụng") }
                    .onFailure { message(it.message?:"Không tạo được PDF. Hãy thử lại.") }
                exportingPdf=false
            }
        }) {Text(if(exportingPdf)"Đang tạo…" else "Tạo và mở PDF")}},
        dismissButton={TextButton(enabled=!exportingPdf,onClick={showExport=false;exportScans=emptyList()}) {Text("Hủy")}}
    )
    if(showSave && photo!=null) ObservationDialog(scans,selectedLesion,saving=saveBusy,onDismiss={showSave=false},onSave={name,site,note,lesion ->
        if(saveBusy)return@ObservationDialog
        saveBusy=true
        scope.launch {
            runCatching { repository.save(photo!!,name,site,note,lesion) }.onSuccess { selectedLesion=it;showSave=false;reload();screen=Screen.Detail;photo=null;message("Đã lưu vào nhật ký") }.onFailure { message("Không lưu được. Ảnh và ghi chú vẫn ở đây để bạn thử lại.") }
            saveBusy=false
        }
    })
    if(showStorageConsent) AlertDialog(onDismissRequest={showStorageConsent=false},title={Text("Lưu ảnh vào nhật ký?")},text={Text("Ảnh và ghi chú được mã hóa trên điện thoại trước khi gửi tới máy chủ. Khóa giải mã chỉ ở thiết bị này; mất khóa hoặc gỡ app sẽ không đọc được ảnh cũ. Lựa chọn này không cấp quyền gửi câu hỏi tới trợ lý.")},confirmButton={TextButton(onClick={setConsents(true,textConsent);showStorageConsent=false;if(journalError==null)showSave=true else message("Nhật ký đang có lỗi đọc; chưa thể lưu ảnh.")}) {Text("Đồng ý lưu")}},dismissButton={TextButton(onClick={showStorageConsent=false}) {Text("Chưa lưu")}})
    if(showClear) AlertDialog(onDismissRequest={showClear=false},title={Text("Xóa toàn bộ dữ liệu?")},text={Text("Mọi ảnh và ghi chú đã lưu sẽ bị xóa, không thể khôi phục.")},confirmButton={TextButton(onClick={scope.launch { runCatching {repository.clear()}.onSuccess {scans=emptyList();photo=null;result=null;scanCount=0;message("Đã xóa nhật ký")}.onFailure {message("Không xóa được dữ liệu. Hãy thử lại.")};showClear=false }}) {Text("Xóa")}},dismissButton={TextButton(onClick={showClear=false}) {Text("Hủy")}})
    if(showTextConsent)AlertDialog(onDismissRequest={showTextConsent=false},title={Text("Bật hỏi đáp có nguồn?")},text={Text("Chỉ câu hỏi bạn nhập được gửi tới máy chủ để truy xuất tài liệu và trả lời. Ảnh và nhật ký không được gửi tới trợ lý.")},confirmButton={TextButton(onClick={setConsents(storage,true);showTextConsent=false;screen=Screen.Chat}) {Text("Đồng ý và mở trợ lý")}},dismissButton={TextButton(onClick={showTextConsent=false}) {Text("Để sau")}})
    BackHandler(screen != Screen.Home && screen != Screen.Onboarding) {
        screen=when {
            screen==Screen.PdfReader -> readerBackScreen
            screen==Screen.ExportedPdfs -> exportedPdfsReturn
            screen==Screen.Screening && (result!=null || photo!=null) -> if(photo!=null) Screen.PhotoReview else Screen.Result
            else -> {photo=null;Screen.Home}
        }
    }
    Box(Modifier.fillMaxSize()) {
    if(screen==Screen.Home) HomeAtmosphereBackground(Modifier.fillMaxSize())
    Scaffold(
        modifier=Modifier.fillMaxSize(),
        containerColor = if(screen==Screen.Home)Color.Transparent else Warm,
        snackbarHost = { SnackbarHost(snack) },
        topBar = {
            if (screen !in listOf(Screen.Onboarding,Screen.Camera)) DiaryTopBar(
                screen=screen,
                onBack={when(screen){Screen.PdfReader->screen=readerBackScreen;Screen.ExportedPdfs->screen=exportedPdfsReturn;else->{photo=null;screen=Screen.Home}}},
                onSettings={screen=Screen.Settings},
            )
        },
        bottomBar = {
            if (!imeVisible && screen in listOf(Screen.Home,Screen.Detail,Screen.Chat,Screen.Library)) {
                Box(
                    Modifier.fillMaxWidth()
                        .background(if(screen==Screen.Home) Color.Transparent else Warm)
                        .navigationBarsPadding()
                        .padding(top=8.dp, bottom=8.dp),
                ) {
                    JournalNavigationBar(
                        selected=when(screen){Screen.Home->"home";Screen.Detail->"tracking";Screen.Chat->"chat";else->"library"},
                        modifier=Modifier.fillMaxWidth().padding(horizontal=16.dp),
                        onHome={screen=Screen.Home},
                        onTracking={screen=Screen.Detail},
                        onChat={openChat()},
                        onLibrary={screen=Screen.Library},
                    )
                }
            }
        }
    ) { insets ->
        val contentPadding=if(screen==Screen.Home) PaddingValues(top=0.dp,bottom=(insets.calculateBottomPadding()-80.dp).coerceAtLeast(0.dp)) else insets
        Column(Modifier.fillMaxSize().padding(contentPadding)) {
            if(demoMode && screen!=Screen.Home) Surface(color = Soft, modifier = Modifier.fillMaxWidth()) {
                Text("MÔ PHỎNG · KHÔNG PHÂN TÍCH ẢNH THẬT", style = MaterialTheme.typography.labelSmall, color = Pine, modifier = Modifier.padding(horizontal=20.dp, vertical=8.dp))
            }
            AnimatedContent(
                targetState = screen,
                modifier = Modifier.weight(1f),
                transitionSpec = {
                    val mainTabs=setOf(Screen.Home,Screen.Detail,Screen.Chat,Screen.Library)
                    if (reducedMotion || !android.animation.ValueAnimator.areAnimatorsEnabled()) (EnterTransition.None togetherWith ExitTransition.None)
                    else if(initialState in mainTabs && targetState in mainTabs) fadeIn(tween(120)) togetherWith fadeOut(tween(90))
                    else (fadeIn(tween(180)) + slideInHorizontally(tween(240)) { it / 12 }) togetherWith fadeOut(tween(100))
                }, label = "screen"
            ) { current ->
                when (current) {
                    Screen.Home -> HomeJournal(scans,storage,demoMode,journalError,onCapture={newCapture()},onPick={pickImage()},onJournal={selectedLesion=it;screen=Screen.Detail},onSettings={screen=Screen.Settings},onScreening={ruleStatus=null;screen=Screen.Screening},onPickFile={filePicker.launch(arrayOf("image/*"))},onTracking={screen=Screen.Detail})
                    Screen.Camera -> CameraScreen(onPhoto={photo=it;result=null;ruleStatus=null;screen=Screen.PhotoReview},onPick={pickImage()})
                    Screen.PdfReader -> activePdf?.let { PdfReaderScreen(it,Modifier.fillMaxSize()) }
                    Screen.ExportedPdfs -> JournalPdfExportsScreen(
                        onOpen={pdf->activePdf=pdf;readerBackScreen=Screen.ExportedPdfs;screen=Screen.PdfReader},
                        onSaveCopy={pdf->copyTarget=pdf;exportPicker.launch(pdf.file.name)},
                    )
                    Screen.Settings -> SettingsView(storage,textConsent,reducedMotion,demoMode,backendUrl,backendToken,
                        onBackendUrlChange={backendUrl=it},onBackendTokenChange={backendToken=it},onBackendUrlSave={value,token ->
                            runCatching { backendEndpoint.save(value,token) }
                                .onSuccess { backendUrl=it;backendToken=backendEndpoint.accessToken().orEmpty();message("Đã lưu địa chỉ máy chủ") }
                                .onFailure { message(it.message?:"Địa chỉ máy chủ không hợp lệ") }
                        },
                        onStorage={setConsents(it,textConsent)},onText={setConsents(storage,it)},
                        onMotion={reducedMotion=it;context.getSharedPreferences("appearance",0).edit().putBoolean("reduced_motion",it).apply()},
                        onDemo={demoMode=it;photo=null;result=null},onClear={showClear=true})
                    Screen.Chat -> AssistantView(assistant,textConsent,initialQuestion=chatPrefill)
                    Screen.Detail -> if(demoMode) DiaryPage { DetailScreen(scanCount,storage,reducedMotion,onCapture={newCapture()}) } else JournalView(scans,selectedLesion,journalError,reducedMotion=reducedMotion,onExport={exportScans=it.toList();showExport=true},onManagePdfs={exportedPdfsReturn=Screen.Detail;screen=Screen.ExportedPdfs},onSelect={selectedLesion=it},onCapture={newCapture(it)},onDelete={id -> scope.launch { runCatching { repository.deleteLesion(id) }.onSuccess {reload()}.onFailure {message("Không xóa được vùng theo dõi. Hãy thử lại.")} }})
                    else -> DiaryPage {
                    when (current) {
                        Screen.Onboarding -> {
                            SkinAtmosphereCover(Modifier.fillMaxWidth().height(300.dp)) {
                                GlassPanel(Modifier.align(Alignment.BottomStart).fillMaxWidth().padding(12.dp)) {
                                    SectionLabel("NHẬT KÝ DA")
                                    Text("Theo dõi qua thời gian.",style=MaterialTheme.typography.headlineMedium)
                                    Text("Ghi lại ảnh và những điều bạn nhận thấy.",style=MaterialTheme.typography.bodyMedium,color=MaterialTheme.colorScheme.onSurfaceVariant)
                                }
                            }
                            Disclaimer()
                            GlassPanel(Modifier.fillMaxWidth()) {
                                SectionLabel("QUYỀN RIÊNG TƯ")
                                ConsentRow("Lưu nhật ký lên máy chủ", "Ảnh và ghi chú được mã hóa trên điện thoại trước khi gửi tới máy chủ ứng dụng. Khóa giải mã chỉ ở thiết bị này.", storage) { setConsents(it,textConsent) }
                                HorizontalDivider()
                                ConsentRow("Gửi văn bản để dùng trợ lý", "Chỉ gửi câu hỏi bạn nhập; không gửi ảnh hay nhật ký vào cuộc trò chuyện.", textConsent) { setConsents(storage,it) }
                            }
                            Text("Bạn có thể tiếp tục khi không chọn các mục trên.", style = MaterialTheme.typography.bodySmall, color = Muted)
                            Primary("Bắt đầu", Icons.AutoMirrored.Outlined.ArrowForward) { repository.finishOnboarding();screen = Screen.Home }
                        }
                        Screen.Capture -> CaptureDemo(reducedMotion, onResult = { result = it; screen = Screen.Screening })
                        Screen.Screening -> {
                            Eyebrow("BẢNG SÀNG LỌC · MÔ PHỎNG")
                            Title("Một bước độc lập\nvới kết quả ảnh")
                            Text("Nội dung y khoa đang chờ kiểm duyệt. Các nút dưới đây chỉ giúp kiểm tra hai trạng thái giao diện.", color = Muted)
                            QuietCard { Icon(Icons.AutoMirrored.Outlined.FactCheck,null,tint=Pine); Text("Không đưa câu hỏi chưa kiểm duyệt vào sử dụng thực tế.") }
                            Primary("Thử trạng thái có cảnh báo", Icons.Outlined.WarningAmber) { ruleStatus=true; screen=if(photo!=null) Screen.PhotoReview else Screen.Result }
                            OutlinedButton(onClick = { ruleStatus=false; screen=if(photo!=null) Screen.PhotoReview else Screen.Result }, modifier=Modifier.fillMaxWidth()) { Text("Thử trạng thái không kích hoạt") }
                            TextButton(onClick = { ruleStatus=null; screen=if(photo!=null) Screen.PhotoReview else Screen.Result }, modifier=Modifier.fillMaxWidth()) { Text("Bỏ qua · chưa đánh giá") }
                        }
                        Screen.Result -> {
                            Eyebrow("KẾT QUẢ MẪU · KHÔNG CÓ ẢNH THẬT")
                            Title("Kết quả tham khảo")
                            // Immediate semantic branch: rejected results never render old predictions.
                            if(ruleStatus == true) WarningCard()
                            else Text(if(ruleStatus == null) "Chưa đánh giá dấu hiệu cảnh báo." else "Trạng thái mẫu: không kích hoạt quy tắc. Không có nghĩa đã xác nhận an toàn.",color=Muted)
                            when(val analysis = result) {
                                is AnalysisResult.Accepted -> {
                                    PhotoPlaceholder("Ảnh mẫu · ô giữ chỗ")
                                    SectionTitle("Các khả năng mô hình đề xuất")
                                    Text("Nhãn và điểm chỉ để thử bố cục, không phải kết quả sàng lọc.",color=Muted)
                                    analysis.predictions.forEach { prediction ->
                                        Row(Modifier.fillMaxWidth().padding(vertical=8.dp),verticalAlignment=Alignment.CenterVertically) {
                                            Text(prediction.label,Modifier.weight(1f))
                                            Surface(color=Soft,shape=RoundedCornerShape(10.dp)) { Text("${prediction.score}%",Modifier.padding(10.dp),color=Pine) }
                                        }
                                        HorizontalDivider()
                                    }
                                    Text("Điểm tin cậy không phải xác suất bạn mắc bệnh.",style=MaterialTheme.typography.bodySmall,color=Muted)
                                    val angle by animateFloatAsState(if(saved) 0f else -8f, animationSpec=tween(if(reducedMotion) 0 else 160),label="bookmark")
                                    Button(onClick = {
                                        if(Consent(storage,textConsent).canSave(result)) { if(!saved)scanCount++; saved=true; message("Đã thêm bản ghi mẫu trong phiên") }
                                        else message("Cần đồng ý lưu dữ liệu. Bạn có thể bật trong Cài đặt.")
                                    }, modifier=Modifier.fillMaxWidth()) {
                                        Icon(if(saved) Icons.Outlined.Check else Icons.Outlined.BookmarkAdd,null,Modifier.rotate(angle))
                                        Spacer(Modifier.width(8.dp)); Text(if(saved) "Đã lưu bản ghi mẫu" else "Lưu vào theo dõi")
                                    }
                                    if(textConsent) OutlinedButton(onClick={screen=Screen.Chat},modifier=Modifier.fillMaxWidth()) { Icon(Icons.AutoMirrored.Outlined.Chat,null); Spacer(Modifier.width(8.dp)); Text("Hỏi về kết quả") }
                                }
                                is AnalysisResult.Rejected -> {
                                    PhotoPlaceholder("Ảnh chưa được chấp nhận",Icons.Outlined.HideImage)
                                    SectionTitle(if(analysis.reason==GateResult.RejectedQuality) "Ảnh chưa đủ chất lượng" else "Ảnh ngoài phạm vi nhận biết")
                                    Text(if(analysis.reason==GateResult.RejectedQuality) "Ví dụ ảnh bị mờ: hãy giữ máy ổn định và chụp lại ở nơi đủ sáng." else "Hệ thống không đưa ra nhãn dự đoán cho ảnh này. Bạn có thể thử ảnh khác.",color=Muted)
                                    Primary("Thử ảnh khác",Icons.Outlined.CameraAlt) { newCapture() }
                                }
                                null -> Text("Bạn đã mở sàng lọc độc lập, không có kết quả ảnh.",color=Muted)
                            }
                            TextButton(onClick={screen=Screen.Screening},modifier=Modifier.fillMaxWidth()) { Text("Quay lại bảng sàng lọc mẫu") }
                            Disclaimer()
                        }
                        Screen.PhotoReview -> {
                            Title("Ảnh quan sát của bạn")
                            Text("CHƯA LƯU",style=MaterialTheme.typography.labelMedium,color=Pine,letterSpacing=1.sp)
                            photo?.let { LocalPhoto(it,"Ảnh chưa lưu",Modifier.heightIn(min=240.dp)) }
                            if(ruleStatus==true) WarningCard()
                            photo?.let {PhotoPredictionView(it,onAsk={question->openChat(question)})}
                            Primary("Lưu ảnh quan sát",Icons.Outlined.BookmarkAdd) { if(!storage)showStorageConsent=true else if(journalError==null)showSave=true else message("Nhật ký đang có lỗi đọc; không ghi đè dữ liệu.") }
                            OutlinedButton(onClick={screen=Screen.Screening},modifier=Modifier.fillMaxWidth()) {Text("Kiểm tra dấu hiệu cảnh báo")}
                            TextButton(onClick={newCapture(selectedLesion)}) {Text("Chụp lại")}
                            Disclaimer()
                        }
                        Screen.Library -> {
                            KnowledgeStatus(assistant,textConsent,onChat={openChat()},onOpenPdf={pdf->activePdf=pdf.asLocalPdf();readerBackScreen=Screen.Library;screen=Screen.PdfReader})
                        }
                        Screen.Home, Screen.Camera, Screen.Chat, Screen.Detail, Screen.Settings, Screen.PdfReader, Screen.ExportedPdfs -> Unit

                    }
                    Spacer(Modifier.height(12.dp))
                    }
                }
            }
        }
    }
    }
}

@Composable
private fun CaptureDemo(reducedMotion: Boolean, onResult: (AnalysisResult) -> Unit) {
    var gate by remember { mutableStateOf(GateResult.Passed) }
    var processing by remember { mutableStateOf(false) }
    LaunchedEffect(processing) {
        if(processing) { delay(650); onResult(DemoModelRunner.analyze(gate)); processing=false }
    }
    Eyebrow("THỬ LUỒNG · KHÔNG MỞ CAMERA")
    Title("Một vùng da.\nMột lần ghi nhận.")
    PhotoPlaceholder("Khung chụp minh họa",Icons.Outlined.CenterFocusStrong)
    Text("Giữ máy ổn định, đủ sáng và chỉ chụp một vùng. Chọn trạng thái giả lập để thử giao diện.",color=Muted)
    GateResult.entries.forEach { value ->
        FilterChip(selected=gate==value,onClick={if(!processing)gate=value},enabled=!processing,label={Text(when(value){GateResult.Passed->"Ảnh đạt";GateResult.RejectedQuality->"Bị từ chối: chất lượng";GateResult.RejectedEnergy->"Bị từ chối: ngoài phạm vi"})})
    }
    Button(onClick={processing=true},enabled=!processing,modifier=Modifier.fillMaxWidth()) {
        if(processing && !reducedMotion) { CircularProgressIndicator(Modifier.size(18.dp),strokeWidth=2.dp); Spacer(Modifier.width(10.dp)) }
        Text(if(processing) "Đang mô phỏng…" else "Chạy mô phỏng")
    }
    Text("Thời gian chờ chỉ mô phỏng UI, không phải độ trễ của mô hình.",style=MaterialTheme.typography.bodySmall,color=Muted)
}

@Composable
private fun DetailScreen(scanCount: Int, storage: Boolean, reducedMotion: Boolean, onCapture: () -> Unit) {
    var compare by remember { mutableStateOf(false) }
    Eyebrow("NHẬT KÝ · DỮ LIỆU TRONG PHIÊN")
    Title("Vùng da ở\ncẳng tay trái")
    if(!storage || scanCount==0) {
        Text(if(!storage) "Theo dõi cần có đồng ý lưu dữ liệu. Bạn hiện dùng chế độ tạm thời." else "Chưa có bản ghi mẫu. Thử luồng phân tích rồi lưu kết quả.",color=Muted)
        Primary("Thử lần ghi nhận",Icons.Outlined.CameraAlt,onCapture)
        return
    }
    Text("$scanCount lần ghi nhận mẫu · vị trí minh họa",color=Muted)
    Primary("Thêm lần chụp",Icons.Outlined.CameraAlt,onCapture)
    Row(Modifier.fillMaxWidth(),verticalAlignment=Alignment.CenterVertically) {
        Text("Lịch sử ghi nhận",Modifier.weight(1f),style=MaterialTheme.typography.titleMedium)
        if(scanCount>=2) TextButton(onClick={compare=!compare}) { Text(if(compare) "Timeline" else "So sánh") }
    }
    AnimatedVisibility(compare,enter=if(reducedMotion) EnterTransition.None else expandVertically()+fadeIn(),exit=if(reducedMotion) ExitTransition.None else shrinkVertically()+fadeOut()) {
        Column(verticalArrangement=Arrangement.spacedBy(12.dp)) {
            Row(horizontalArrangement=Arrangement.spacedBy(12.dp)) {
                Box(Modifier.weight(1f)) { PhotoPlaceholder("Lần trước") }
                Box(Modifier.weight(1f)) { PhotoPlaceholder("Lần mới") }
            }
            Text("Chỉ so sánh bằng mắt. Chưa có phép đo đủ căn cứ để kết luận mức thay đổi.",color=Muted)
        }
    }
    if(!compare) repeat(scanCount) { index ->
        QuietCard {
            Row(verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(10.dp)) { Icon(Icons.Outlined.History,null,tint=Pine); Text("Lần ghi nhận ${scanCount-index}",style=MaterialTheme.typography.titleMedium) }
            PhotoPlaceholder("Ô ảnh · bản ghi mẫu")
        }
    }
}

@Composable private fun Title(value: String) { Text(value,style=MaterialTheme.typography.headlineLarge,modifier=Modifier.semantics { heading() }) }
@Composable private fun SectionTitle(value: String) { Text(value,style=MaterialTheme.typography.titleMedium,modifier=Modifier.semantics { heading() }) }
@Composable private fun Eyebrow(value: String) { Text(value,style=MaterialTheme.typography.labelMedium,color=Muted) }
@Composable private fun Primary(label: String, icon: ImageVector, onClick: () -> Unit) { Button(onClick=onClick,modifier=Modifier.fillMaxWidth().heightIn(min=52.dp),shape=RoundedCornerShape(16.dp)) { Icon(icon,null); Spacer(Modifier.width(10.dp)); Text(label) } }
@Composable private fun QuietCard(content: @Composable ColumnScope.() -> Unit) { Surface(color=Color.White,shape=RoundedCornerShape(18.dp),modifier=Modifier.fillMaxWidth()) { Column(Modifier.padding(18.dp),verticalArrangement=Arrangement.spacedBy(12.dp),content=content) } }
@Composable private fun PhotoPlaceholder(label: String, icon: ImageVector = Icons.Outlined.Image) { Surface(color=Soft,shape=RoundedCornerShape(18.dp),modifier=Modifier.fillMaxWidth()) { Column(Modifier.padding(20.dp).heightIn(min=88.dp),horizontalAlignment=Alignment.CenterHorizontally,verticalArrangement=Arrangement.Center) { Icon(icon,null,tint=Pine,modifier=Modifier.size(32.dp)); Spacer(Modifier.height(10.dp)); Text(label,style=MaterialTheme.typography.bodySmall,color=Pine) } } }
@Composable private fun ConsentRow(title: String, description: String, checked: Boolean, onChange: (Boolean) -> Unit) { Row(Modifier.fillMaxWidth(),verticalAlignment=Alignment.CenterVertically) { Column(Modifier.weight(1f).padding(end=12.dp)) { Text(title,style=MaterialTheme.typography.titleSmall); Text(description,style=MaterialTheme.typography.bodySmall,color=Muted) }; Switch(checked=checked,onCheckedChange=onChange,modifier=Modifier.semantics {contentDescription=title}) } }
@Composable private fun Disclaimer() { Text("Công cụ sàng lọc và giáo dục sức khỏe, không thay thế chẩn đoán. Hãy trao đổi với bác sĩ để được đánh giá và hướng dẫn phù hợp.",style=MaterialTheme.typography.bodySmall,color=Muted) }
@Composable private fun WarningCard() { Surface(color=Color(0xFFFFF0DC),shape=RoundedCornerShape(16.dp)) { Row(Modifier.padding(18.dp),horizontalArrangement=Arrangement.spacedBy(12.dp)) { Icon(Icons.Outlined.WarningAmber,null,tint=Color(0xFF744611)); Column { Text("Có dấu hiệu cần khám sớm",style=MaterialTheme.typography.titleSmall,color=Color(0xFF744611)); Text("Trạng thái minh họa của bộ quy tắc. Cần bác sĩ đánh giá trực tiếp.",color=Color(0xFF744611)) } } } }
@Composable private fun LesionCard(count: Int, onClick: () -> Unit) { Surface(onClick=onClick,color=Color.White,shape=RoundedCornerShape(18.dp)) { Row(Modifier.fillMaxWidth().padding(18.dp),verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(12.dp)) { Icon(Icons.Outlined.Layers,null,tint=Pine); Column(Modifier.weight(1f)) { Text("Cẳng tay trái",style=MaterialTheme.typography.titleMedium); Text("$count bản ghi mẫu trong phiên",color=Muted,style=MaterialTheme.typography.bodySmall) }; Icon(Icons.Outlined.ChevronRight,null) } } }
@Preview(showBackground=true) @Composable private fun DiaryPreview() { DiaryTheme { DiaryApp() } }
