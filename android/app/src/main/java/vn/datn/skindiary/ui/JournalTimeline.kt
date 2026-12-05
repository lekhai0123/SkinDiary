package vn.datn.skindiary.ui

import androidx.compose.foundation.clickable
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.ArrowForward
import androidx.compose.material.icons.automirrored.outlined.CompareArrows
import androidx.compose.material.icons.outlined.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.draw.clip
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import vn.datn.skindiary.data.JournalScan

@Composable
fun JournalView(scans:List<JournalScan>,selectedLesion:String?,error:String?,onSelect:(String)->Unit,onCapture:(String?)->Unit,onDelete:(String)->Unit,reducedMotion:Boolean=false,onExport:((List<JournalScan>)->Unit)?=null,onManagePdfs:(()->Unit)?=null) {
    val lesions=scans.sortedByDescending {it.capturedAt}.distinctBy {it.lesionId}
    val chosen=selectedLesion?.takeIf {id->lesions.any {it.lesionId==id}}?:lesions.firstOrNull()?.lesionId
    val timeline=scans.filter {it.lesionId==chosen}.sortedByDescending {it.capturedAt}
    var picks by remember(chosen) {mutableStateOf<List<String>>(emptyList())}
    var date by remember(chosen) {mutableStateOf<String?>(null)}
    var comparing by remember(chosen) {mutableStateOf(false)}
    var viewing by remember {mutableStateOf<JournalScan?>(null)}
    var regionMenu by remember {mutableStateOf(false)}
    var dateMenu by remember {mutableStateOf(false)}
    var deleting by remember {mutableStateOf<String?>(null)}
    LaunchedEffect(scans) {picks=picks.filter {id->timeline.any {it.id==id}}}
    BoxWithConstraints(Modifier.fillMaxSize()) {
      val gutter=if(maxWidth>=600.dp)32.dp else 20.dp
      val contentWidth=if(maxWidth>900.dp)900.dp else maxWidth
      Column(Modifier.fillMaxSize(),horizontalAlignment=Alignment.CenterHorizontally) {
        LazyColumn(Modifier.width(contentWidth).fillMaxWidth().weight(1f).testTag("journal-list"),contentPadding=PaddingValues(horizontal=gutter,vertical=20.dp),verticalArrangement=Arrangement.spacedBy(18.dp)) {
            item {Row(verticalAlignment=Alignment.CenterVertically) {
                Column(Modifier.weight(1f),verticalArrangement=Arrangement.spacedBy(4.dp)) {
                    Text("DẤU MỐC THEO THỜI GIAN",style=MaterialTheme.typography.labelSmall.copy(letterSpacing=1.35.sp),color=MaterialTheme.colorScheme.primary)
                    Text("Hành trình của bạn",style=MaterialTheme.typography.headlineMedium)
                }
                if(lesions.isNotEmpty()) FilledTonalButton(onClick={onCapture(chosen)},shape=RoundedCornerShape(14.dp)) {Icon(Icons.Outlined.Add,null);Spacer(Modifier.width(5.dp));Text("Thêm ảnh")}
            }}
            error?.let {item {
                Surface(color=Color(0xFFFFEEE8),contentColor=Color(0xFF8E372B),shape=RoundedCornerShape(15.dp),border=androidx.compose.foundation.BorderStroke(1.dp,Color(0xFFEBD5CD))) {
                    Row(Modifier.fillMaxWidth().padding(13.dp),horizontalArrangement=Arrangement.spacedBy(9.dp),verticalAlignment=Alignment.CenterVertically) {
                        Icon(Icons.Outlined.CloudOff,null)
                        Text(it,Modifier.weight(1f),style=MaterialTheme.typography.bodySmall,maxLines=3)
                    }
                }
            }}
            if(lesions.isEmpty()) {
                item {
                    Surface(color=Color(0xFFE8EDE3),contentColor=Color(0xFF263B35),shape=RoundedCornerShape(26.dp),border=androidx.compose.foundation.BorderStroke(1.dp,Color.White.copy(alpha=.92f))) {
                        Column(Modifier.fillMaxWidth().padding(horizontal=20.dp,vertical=20.dp),verticalArrangement=Arrangement.spacedBy(12.dp)) {
                            Row(verticalAlignment=Alignment.CenterVertically) {
                                Text("BẮT ĐẦU NHẬT KÝ",Modifier.weight(1f),style=MaterialTheme.typography.labelSmall.copy(letterSpacing=1.35.sp,fontWeight=androidx.compose.ui.text.font.FontWeight.SemiBold),color=MaterialTheme.colorScheme.primary)
                                Icon(Icons.Outlined.AutoStories,null,tint=MaterialTheme.colorScheme.primary)
                            }
                            Text("Mỗi lần ghi nhận\nlà một dấu mốc.",style=MaterialTheme.typography.headlineMedium)
                            Text("Chọn một vùng da, đặt tên dễ nhớ rồi lưu ảnh theo thời gian.",style=MaterialTheme.typography.bodyMedium,color=MaterialTheme.colorScheme.onSurfaceVariant)
                            Surface(color=Color.White.copy(alpha=.72f),shape=RoundedCornerShape(19.dp),modifier=Modifier.fillMaxWidth()) {JournalMotif(Modifier.height(158.dp))}
                            Button(onClick={onCapture(null)},modifier=Modifier.fillMaxWidth().heightIn(min=54.dp),shape=RoundedCornerShape(16.dp),colors=ButtonDefaults.buttonColors(containerColor=Color(0xFF25483D),contentColor=Color.White)) {
                                Icon(Icons.Outlined.CameraAlt,null);Spacer(Modifier.width(8.dp));Text("Tạo mốc đầu tiên")
                                Spacer(Modifier.weight(1f));Icon(Icons.AutoMirrored.Outlined.ArrowForward,null)
                            }
                            if(onManagePdfs!=null) TextButton(onClick=onManagePdfs,modifier=Modifier.fillMaxWidth()) {Icon(Icons.Outlined.FolderOpen,null);Spacer(Modifier.width(7.dp));Text("Mở kệ PDF đã xuất")}
                        }
                    }
                }
            } else {
                item {Box {
                    Surface(onClick={regionMenu=true},modifier=Modifier.fillMaxWidth(),color=Color(0xFFF2F0E8),contentColor=Color(0xFF263B35),shape=RoundedCornerShape(18.dp),border=androidx.compose.foundation.BorderStroke(1.dp,Color(0xFFDDE3D9))) {
                        Row(Modifier.padding(13.dp),verticalAlignment=Alignment.CenterVertically) {
                            ScanImage(timeline.first(),"Ảnh đại diện vùng",Modifier.size(52.dp),scale=ContentScale.Crop)
                            Spacer(Modifier.width(12.dp))
                            Column(Modifier.weight(1f),verticalArrangement=Arrangement.spacedBy(3.dp)) {
                                Text("VÙNG ĐANG XEM",style=MaterialTheme.typography.labelSmall.copy(letterSpacing=1.sp),color=MaterialTheme.colorScheme.primary)
                                Text(timeline.first().name,style=MaterialTheme.typography.titleMedium)
                                Text("${timeline.first().site} · ${timeline.size} ảnh",style=MaterialTheme.typography.bodySmall,color=MaterialTheme.colorScheme.onSurfaceVariant)
                            }
                            Icon(Icons.Outlined.ExpandMore,"Chọn vùng theo dõi",tint=MaterialTheme.colorScheme.primary)
                        }
                    }
                    DropdownMenu(expanded=regionMenu,onDismissRequest={regionMenu=false}) {lesions.forEach {lesion->DropdownMenuItem(text={Column {Text(lesion.name);Text(lesion.site,style=MaterialTheme.typography.bodySmall)}},onClick={onSelect(lesion.lesionId);regionMenu=false})}}
                }}
                item {Box {
                    Surface(onClick={dateMenu=true},modifier=Modifier.fillMaxWidth(),color=Color.Transparent,contentColor=MaterialTheme.colorScheme.onSurface,shape=RoundedCornerShape(15.dp),border=androidx.compose.foundation.BorderStroke(1.dp,MaterialTheme.colorScheme.outlineVariant)) {
                        Row(Modifier.padding(horizontal=14.dp,vertical=10.dp),verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(10.dp)) {
                            Icon(Icons.Outlined.CalendarMonth,null,tint=MaterialTheme.colorScheme.primary)
                            Column(Modifier.weight(1f),verticalArrangement=Arrangement.spacedBy(2.dp)) {
                                Text("MỐC THỜI GIAN",style=MaterialTheme.typography.labelSmall.copy(letterSpacing=.8.sp),color=MaterialTheme.colorScheme.onSurfaceVariant)
                                Text(date?:"Tất cả ngày ghi nhận",style=MaterialTheme.typography.bodyMedium)
                            }
                            Icon(Icons.Outlined.ExpandMore,null)
                        }
                    }
                    DropdownMenu(expanded=dateMenu,onDismissRequest={dateMenu=false}) {
                        DropdownMenuItem(text={Text("Tất cả ngày ghi nhận")},onClick={date=null;dateMenu=false})
                        timeline.map {diaryDate(it.capturedAt,"dd/MM/yyyy")}.distinct().forEach {day->DropdownMenuItem(text={Text(day)},onClick={date=day;dateMenu=false})}
                    }
                }}
                item {Row(verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(9.dp)) {
                    Icon(Icons.AutoMirrored.Outlined.CompareArrows,null,tint=MaterialTheme.colorScheme.primary,modifier=Modifier.size(19.dp))
                    Text("Chọn hai ảnh cùng vùng để đối chiếu",style=MaterialTheme.typography.bodySmall,color=MaterialTheme.colorScheme.onSurfaceVariant)
                }}
                items(timeline.filter {date==null||diaryDate(it.capturedAt,"dd/MM/yyyy")==date},key={it.id}) {scan ->
                    Column(verticalArrangement=Arrangement.spacedBy(8.dp)) {
                        Surface(color=Color.White,shape=RoundedCornerShape(16.dp),border=androidx.compose.foundation.BorderStroke(1.dp,Color(0xFFE5E4DC)),shadowElevation=2.dp) {
                            Column(Modifier.padding(8.dp),verticalArrangement=Arrangement.spacedBy(8.dp)) {
                                Box(Modifier.fillMaxWidth().height(260.dp).clip(RoundedCornerShape(11.dp)).clickable(onClickLabel="Mở ảnh và ghi chú") {viewing=scan}) {
                                    ScanImage(scan,"Ảnh ${scan.name}",Modifier.fillMaxSize(),scale=ContentScale.Crop)
                                    Box(Modifier.fillMaxSize().background(Brush.verticalGradient(listOf(Color(0x18101815),Color.Transparent,Color(0x99101815)))))
                                    Surface(color=Color(0xEEF8F6F0),contentColor=Color(0xFF263B35),shape=RoundedCornerShape(8.dp),modifier=Modifier.align(Alignment.TopStart).padding(10.dp)) {
                                        Text(diaryDate(scan.capturedAt,"dd MMMM, yyyy"),Modifier.padding(horizontal=10.dp,vertical=7.dp),style=MaterialTheme.typography.labelMedium)
                                    }
                                    val enabled=picks.size<2||scan.id in picks
                                    Row(Modifier.align(Alignment.BottomEnd).padding(7.dp).heightIn(min=48.dp).clip(RoundedCornerShape(99.dp)).background(Color(0xB817211D)).testTag("pick-${scan.id}").toggleable(value=scan.id in picks,enabled=enabled,role=Role.Checkbox,onValueChange={picks=if(scan.id in picks)picks-scan.id else picks+scan.id}),verticalAlignment=Alignment.CenterVertically) {
                                        Checkbox(checked=scan.id in picks,onCheckedChange=null,enabled=enabled)
                                        Text("Đối chiếu",Modifier.padding(end=11.dp),style=MaterialTheme.typography.labelMedium,color=Color.White)
                                    }
                                }
                                Row(Modifier.fillMaxWidth(),verticalAlignment=Alignment.CenterVertically) {
                                    Text("MỐC ${diaryDate(scan.capturedAt,"HH:mm")}",Modifier.weight(1f),style=MaterialTheme.typography.labelSmall.copy(letterSpacing=.8.sp),color=MaterialTheme.colorScheme.onSurfaceVariant)
                                    TextButton(onClick={viewing=scan},contentPadding=PaddingValues(horizontal=4.dp,vertical=0.dp)) {Text("Mở ghi chú");Icon(Icons.Outlined.ChevronRight,null)}
                                }
                            }
                        }
                        if(scan.note.isNotBlank())Text(scan.note,style=MaterialTheme.typography.bodyMedium)
                        HorizontalDivider(color=MaterialTheme.colorScheme.outlineVariant.copy(alpha=.65f))
                    }
                }
                if(onExport!=null)item {
                    Column(verticalArrangement=Arrangement.spacedBy(5.dp)) {
                        OutlinedButton(onClick={onExport(timeline)},modifier=Modifier.fillMaxWidth()) {Icon(Icons.Outlined.PictureAsPdf,null);Spacer(Modifier.width(8.dp));Text("Xuất nhật ký vùng này · PDF")}
                        if(onManagePdfs!=null) TextButton(onClick=onManagePdfs,modifier=Modifier.fillMaxWidth()) {Icon(Icons.Outlined.FolderOpen,null);Spacer(Modifier.width(7.dp));Text("Mở kệ PDF đã xuất")}
                    }
                }
                item {TextButton(onClick={deleting=chosen}) {Icon(Icons.Outlined.DeleteOutline,null);Spacer(Modifier.width(8.dp));Text("Xóa vùng theo dõi này",color=MaterialTheme.colorScheme.error)}}
            }
        }
        if(picks.isNotEmpty()) Surface(
            modifier=Modifier.width(contentWidth).padding(horizontal=gutter,vertical=8.dp).align(Alignment.CenterHorizontally),
            tonalElevation=8.dp,color=Color(0xE61B332B),contentColor=Color.White,
            shape=RoundedCornerShape(19.dp),border=androidx.compose.foundation.BorderStroke(1.dp,Color.White.copy(alpha=.30f)),
        ) {
            Row(Modifier.fillMaxWidth().padding(horizontal=9.dp,vertical=5.dp),verticalAlignment=Alignment.CenterVertically) {
                Text("${picks.size} / 2 ảnh",Modifier.weight(1f),style=MaterialTheme.typography.labelLarge)
                TextButton(onClick={picks=emptyList()},colors=ButtonDefaults.textButtonColors(contentColor=Color.White)) {Text("Bỏ chọn")}
                Button(onClick={comparing=true},enabled=picks.size==2,colors=ButtonDefaults.buttonColors(containerColor=Color(0xFFF0F3E9),contentColor=Color(0xFF214B3E))) {Text("So sánh")}
            }
        }
      }
    }
    if(comparing&&picks.size==2)PhotoComparison(timeline,picks.sortedBy {id->timeline.first {it.id==id}.capturedAt},onDismiss={comparing=false})
    viewing?.let {PhotoViewer(it,onDismiss={viewing=null})}
    deleting?.let {id->AlertDialog(onDismissRequest={deleting=null},title={Text("Xóa vùng theo dõi?")},text={Text("Mọi ảnh và ghi chú của vùng này sẽ bị xóa, không thể khôi phục.")},confirmButton={TextButton(onClick={onDelete(id);deleting=null}) {Text("Xóa")}},dismissButton={TextButton(onClick={deleting=null}) {Text("Hủy")}})}
}
