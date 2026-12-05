package vn.datn.skindiary.ui

import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.gestures.detectTransformGestures
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.Close
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.unit.IntSize
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import vn.datn.skindiary.data.JournalScan
import java.util.Locale

@Stable
class PhotoTransform {
    var zoom by mutableFloatStateOf(1f)
        private set
    var position by mutableStateOf(Offset.Zero)
        private set
    fun update(next:Float,pan:Offset=Offset.Zero) {
        zoom=next.coerceIn(1f,4f)
        val limit=(zoom-1f)/2f
        position=Offset((position.x+pan.x).coerceIn(-limit,limit),(position.y+pan.y).coerceIn(-limit,limit))
    }
    fun reset() {zoom=1f;position=Offset.Zero}
}

@Composable
private fun PhotoFrame(scan:JournalScan,transform:PhotoTransform,tag:String,modifier:Modifier) {
    val bitmap=remember(scan.id,scan.jpeg) {scan.bitmap()}
    var size by remember {mutableStateOf(IntSize.Zero)}
    Box(modifier.clipToBounds().background(Color(0xFF253831)).onSizeChanged {size=it}
        .testTag(tag).semantics {stateDescription="${transform.zoom};${transform.position.x};${transform.position.y}"}
        .pointerInput(transform,scan.id) {
            detectTransformGestures {_,pan,zoom,_ ->
                transform.update(transform.zoom*zoom,if(size.width>0&&size.height>0) Offset(pan.x/size.width,pan.y/size.height) else Offset.Zero)
            }
        },contentAlignment=Alignment.Center) {
        if(bitmap!=null) Image(bitmap.asImageBitmap(),"Ảnh ${scan.name}, ${diaryDate(scan.capturedAt)}",Modifier.fillMaxSize().graphicsLayer {
            scaleX=transform.zoom;scaleY=transform.zoom
            translationX=transform.position.x*size.width;translationY=transform.position.y*size.height
        },contentScale=ContentScale.Fit)
        else Text("Không đọc được ảnh",color=Color.White)
    }
}

@Composable
private fun PhotoShell(title:String,onDismiss:()->Unit,content:@Composable ColumnScope.()->Unit) {
    val density=LocalDensity.current
    Dialog(onDismissRequest=onDismiss,properties=DialogProperties(usePlatformDefaultWidth=false,decorFitsSystemWindows=false)) {
        CompositionLocalProvider(LocalDensity provides density) {
        Surface(Modifier.fillMaxSize(),color=MaterialTheme.colorScheme.background) {
            Column(Modifier.fillMaxSize().statusBarsPadding().navigationBarsPadding().padding(horizontal=20.dp)) {
                Row(Modifier.fillMaxWidth().padding(vertical=8.dp),verticalAlignment=Alignment.CenterVertically) {
                    Text(title,Modifier.weight(1f),style=MaterialTheme.typography.titleLarge)
                    IconButton(onClick=onDismiss) {Icon(Icons.Outlined.Close,"Đóng xem ảnh")}
                }
                content()
            }
        }
        }
    }
}

@Composable
private fun ZoomControls(transform:PhotoTransform,label:String) {
    Row(verticalAlignment=Alignment.CenterVertically) {
        Text(label,Modifier.weight(1f),style=MaterialTheme.typography.bodyMedium)
        Text(String.format(Locale.US,"%.1f×",transform.zoom),style=MaterialTheme.typography.titleSmall)
        TextButton(onClick={transform.reset()}) {Text("Toàn ảnh")}
    }
    Slider(value=transform.zoom,onValueChange={transform.update(it)},valueRange=1f..4f,modifier=Modifier.fillMaxWidth().testTag("photo-zoom"))
}

@Composable
fun PhotoViewer(scan:JournalScan,onDismiss:()->Unit) {
    val transform=remember(scan.id) {PhotoTransform()}
    PhotoShell(scan.name,onDismiss) {
        Text("${scan.site} · ${diaryDate(scan.capturedAt)}",style=MaterialTheme.typography.bodyMedium)
        Spacer(Modifier.height(12.dp))
        PhotoFrame(scan,transform,"single-image",Modifier.fillMaxWidth().weight(1f))
        ZoomControls(transform,"Phóng to ảnh")
        Text("Chụm hai ngón để zoom, kéo ảnh để xem vị trí khác.",style=MaterialTheme.typography.bodySmall,color=MaterialTheme.colorScheme.onSurfaceVariant)
        if(scan.note.isNotBlank()) Box(Modifier.heightIn(max=120.dp).verticalScroll(rememberScrollState()).padding(vertical=12.dp)) {Text(scan.note,style=MaterialTheme.typography.bodyMedium)}
        Spacer(Modifier.height(12.dp))
    }
}

@Composable
fun PhotoComparison(scans:List<JournalScan>,initialIds:List<String>,onDismiss:()->Unit) {
    val timeline=scans.sortedBy {it.capturedAt}
    if(timeline.size<2)return
    var left by remember(initialIds) {mutableStateOf(initialIds.firstOrNull {id->timeline.any {it.id==id}}?:timeline.first().id)}
    var right by remember(initialIds) {mutableStateOf(initialIds.lastOrNull {id->timeline.any {it.id==id}}?:timeline.last().id)}
    if(left==right) right=timeline.first {it.id!=left}.id
    val a=timeline.firstOrNull {it.id==left}?:timeline.first()
    val b=timeline.firstOrNull {it.id==right}?:timeline.last()
    val transform=remember(left,right) {PhotoTransform()}
    var notes by remember {mutableStateOf(false)}
    PhotoShell("Đối chiếu ảnh",onDismiss) {
        Text(a.name,style=MaterialTheme.typography.titleMedium)
        Text(a.site,style=MaterialTheme.typography.bodySmall,color=MaterialTheme.colorScheme.onSurfaceVariant)
        listOf(a,b).forEachIndexed {index,scan ->
            var menu by remember {mutableStateOf(false)}
            Box {
                TextButton(onClick={menu=true},modifier=Modifier.testTag("compare-date-$index")) {Text("${diaryDate(scan.capturedAt)} ▾")}
                DropdownMenu(expanded=menu,onDismissRequest={menu=false}) {
                    timeline.filter {it.id!=if(index==0)right else left}.forEach {option->DropdownMenuItem(text={Text(diaryDate(option.capturedAt))},onClick={if(index==0)left=option.id else right=option.id;menu=false})}
                }
            }
            PhotoFrame(scan,transform,"compare-image-$index",Modifier.fillMaxWidth().weight(1f))
        }
        ZoomControls(transform,"Phóng to đồng thời")
        Text("Kéo một ảnh để di chuyển cả hai. Ảnh chưa được tự căn chỉnh; khác góc hoặc ánh sáng không chứng minh thay đổi bệnh.",style=MaterialTheme.typography.bodySmall,color=MaterialTheme.colorScheme.onSurfaceVariant)
        TextButton(onClick={notes=!notes}) {Text(if(notes)"Ẩn ghi chú" else "Ghi chú hai thời điểm")}
        if(notes) Column(Modifier.heightIn(max=140.dp).verticalScroll(rememberScrollState()),verticalArrangement=Arrangement.spacedBy(8.dp)) {
            listOf(a,b).forEach {Text("${diaryDate(it.capturedAt)}: ${it.note.ifBlank {"Không có ghi chú."}}",style=MaterialTheme.typography.bodyMedium)}
        }
        Spacer(Modifier.height(8.dp))
    }
}
