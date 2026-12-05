package vn.datn.skindiary.ui

import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.animateContentSize
import androidx.compose.animation.expandVertically
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.shrinkVertically
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.ArrowForward
import androidx.compose.material.icons.automirrored.outlined.FactCheck
import androidx.compose.material.icons.outlined.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.rotate
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import vn.datn.skindiary.data.JournalScan

/** Paint the fixed, non-clinical illustration behind Home; user photos stay in their journal views. */
@Composable
fun HomeAtmosphereBackground(modifier:Modifier=Modifier) {
    Box(modifier.background(Color(0xFF17251F))) {
        Image(
            painterResource(vn.datn.skindiary.R.drawable.skin_journal_atmosphere),
            "Ảnh minh họa cẳng tay khỏe mạnh trên nền vải xanh, không phải hồ sơ da",
            Modifier.fillMaxSize(),contentScale=ContentScale.Crop,
        )
        Box(Modifier.fillMaxSize().background(Brush.verticalGradient(listOf(Color(0x99101815),Color(0x12101815),Color(0x33101815),Color(0xE6101815)))))
    }
}

/** Empty album illustration; contains no simulated skin or predictions. */
@Composable
fun FirstPageArtwork() {
    val pine=MaterialTheme.colorScheme.primary
    Canvas(Modifier.fillMaxWidth().height(180.dp)) {
        val w=size.width;val h=size.height
        drawOval(Color(0xFFE6EBDD),Offset(w*.14f,h*.12f),Size(w*.72f,h*.8f))
        rotate(-12f,Offset(w*.42f,h*.5f)) {
            drawRect(Color(0xFFCCD8C6),Offset(w*.18f,h*.12f),Size(w*.44f,h*.7f))
            drawRect(Color(0xFFFDFBF5),Offset(w*.2f,h*.14f),Size(w*.4f,h*.63f))
        }
        rotate(7f,Offset(w*.58f,h*.5f)) {
            drawRect(Color(0xFFFFFDF8),Offset(w*.38f,h*.08f),Size(w*.4f,h*.77f))
            drawRect(pine.copy(alpha=.13f),Offset(w*.405f,h*.13f),Size(w*.35f,h*.52f))
            val c=Offset(w*.58f,h*.37f)
            drawRoundRect(pine.copy(alpha=.65f),Offset(c.x-w*.06f,c.y-h*.05f),Size(w*.12f,h*.12f),style=Stroke(3f))
            drawCircle(pine.copy(alpha=.65f),h*.026f,c+Offset(0f,h*.01f),style=Stroke(3f))
            drawLine(pine.copy(alpha=.28f),Offset(w*.43f,h*.73f),Offset(w*.67f,h*.73f),3f)
        }
    }
}

/** Full-canvas home screen following mockup 02: photo atmosphere, floating profile and glass controls. */
@Composable
fun HomeJournal(
    scans:List<JournalScan>,storage:Boolean,demo:Boolean,error:String?,
    onCapture:()->Unit,onPick:()->Unit,onJournal:(String?)->Unit,
    onSettings:()->Unit,onScreening:()->Unit,onPickFile:(()->Unit)?=null,
    onTracking:()->Unit,
) {
    val ordered=scans.sortedByDescending {it.capturedAt}
    val recent=if(demo)null else ordered.firstOrNull()
    val regions=if(demo)emptyList() else ordered.distinctBy {it.lesionId}
    val recentCount=recent?.let {r->ordered.count {it.lesionId==r.lesionId}}?:0
    var viewing by remember {mutableStateOf<JournalScan?>(null)}
    var controlsVisible by rememberSaveable {mutableStateOf(true)}

    LazyColumn(Modifier.fillMaxSize().testTag("home-list"),contentPadding=PaddingValues(0.dp)) {
        item {
            BoxWithConstraints(Modifier.fillParentMaxSize()) {
                val contentWidth=if(maxWidth>760.dp)760.dp else maxWidth
                val gutter=if(maxWidth>=600.dp)28.dp else 16.dp

                Column(
                    Modifier.width(contentWidth).fillMaxHeight().align(Alignment.TopCenter)
                        // The photo stays full bleed behind the shared translucent app bar,
                        // while controls begin below the status bar and toolbar.
                        .padding(horizontal=gutter).padding(
                            top=WindowInsets.statusBars.asPaddingValues().calculateTopPadding()+74.dp,
                            bottom=88.dp,
                        ),
                    verticalArrangement=Arrangement.spacedBy(10.dp),
                ) {
                    error?.let {
                        Surface(color=Color(0xC92A211E),contentColor=Color.White,shape=RoundedCornerShape(15.dp),border=BorderStroke(1.dp,Color.White.copy(alpha=.24f))) {
                            Row(Modifier.fillMaxWidth().padding(horizontal=12.dp,vertical=9.dp),horizontalArrangement=Arrangement.spacedBy(9.dp),verticalAlignment=Alignment.CenterVertically) {
                                Icon(Icons.Outlined.CloudOff,null,tint=Color(0xFFFFC7AE),modifier=Modifier.size(19.dp))
                                Text(it,Modifier.weight(1f),style=MaterialTheme.typography.bodySmall,maxLines=3,overflow=TextOverflow.Ellipsis)
                            }
                        }
                    }

                    Spacer(Modifier.weight(1f))

                    Surface(
                        onClick=onScreening,
                        color=Color(0x72101815),contentColor=Color.White,
                        shape=RoundedCornerShape(99.dp),border=BorderStroke(1.dp,Color.White.copy(alpha=.47f)),
                    ) {
                        Row(Modifier.padding(horizontal=13.dp,vertical=9.dp),verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(8.dp)) {
                            Icon(Icons.AutoMirrored.Outlined.FactCheck,null,Modifier.size(18.dp))
                            Text("Kiểm tra dấu hiệu cảnh báo",style=MaterialTheme.typography.labelMedium)
                            Icon(Icons.Outlined.ArrowOutward,null,Modifier.size(15.dp))
                        }
                    }

                    AnimatedVisibility(controlsVisible,enter=expandVertically()+fadeIn(),exit=shrinkVertically()+fadeOut()) {
                        Column(
                            Modifier.fillMaxWidth().animateContentSize().clip(RoundedCornerShape(25.dp))
                                .background(Color(0xC91A2822)).border(1.dp,Color.White.copy(alpha=.38f),RoundedCornerShape(25.dp))
                                .padding(horizontal=17.dp,vertical=15.dp),
                            verticalArrangement=Arrangement.spacedBy(9.dp),
                        ) {
                            Row(verticalAlignment=Alignment.Top,horizontalArrangement=Arrangement.spacedBy(8.dp)) {
                                Column(Modifier.weight(1f),verticalArrangement=Arrangement.spacedBy(4.dp)) {
                                    Text(
                                        if(recent==null)if(demo)"BẢN DÙNG THỬ" else "ẢNH MINH HỌA · KHÔNG PHẢI HỒ SƠ DA" else "VÙNG ĐANG THEO DÕI",
                                        style=MaterialTheme.typography.labelSmall.copy(letterSpacing=1.25.sp,fontWeight=FontWeight.SemiBold),
                                        color=Color(0xFFE0E9DD),
                                    )
                                    Text(
                                        recent?.name ?: if(demo)"Thử hành trình nhật ký." else "Bắt đầu từ một lần ghi nhận.",
                                        style=MaterialTheme.typography.titleLarge.copy(fontWeight=FontWeight.Medium),color=Color.White,
                                    )
                                    Text(
                                        recent?.let {"${it.site} · ${diaryDate(it.capturedAt)} · $recentCount ảnh"}
                                            ?: if(demo)"Luồng mô phỏng tách biệt với ảnh thật." else "Lưu ảnh và ghi chú theo thời gian.",
                                        style=MaterialTheme.typography.bodySmall,color=Color.White.copy(alpha=.82f),maxLines=2,overflow=TextOverflow.Ellipsis,
                                    )
                                }
                                IconButton(onClick={controlsVisible=false},modifier=Modifier.size(36.dp).clip(RoundedCornerShape(99.dp)).background(Color.White.copy(alpha=.12f))) {
                                    Icon(Icons.Outlined.ExpandMore,"Ẩn bảng thông tin",tint=Color.White)
                                }
                            }

                            if(recent!=null) {
                                Row(Modifier.fillMaxWidth(),verticalAlignment=Alignment.CenterVertically) {
                                    TextButton(onClick={viewing=recent},contentPadding=PaddingValues(horizontal=0.dp,vertical=2.dp)) {
                                        Icon(Icons.Outlined.OpenInFull,null,Modifier.size(16.dp),tint=Color(0xFFDDE9DE))
                                        Spacer(Modifier.width(7.dp))
                                        Text("Mở ảnh và ghi chú",color=Color.White,style=MaterialTheme.typography.labelMedium)
                                    }
                                    Spacer(Modifier.weight(1f))
                                    TextButton(onClick=onTracking,contentPadding=PaddingValues(horizontal=0.dp,vertical=2.dp)) {Text("Tất cả vùng",color=Color.White,style=MaterialTheme.typography.labelMedium)}
                                }
                                if(regions.size>1) LazyRow(horizontalArrangement=Arrangement.spacedBy(7.dp),contentPadding=PaddingValues(end=3.dp)) {
                                    items(regions,key={it.lesionId}) {region->
                                        Surface(onClick={onJournal(region.lesionId)},color=Color.White.copy(alpha=.11f),contentColor=Color.White,shape=RoundedCornerShape(99.dp),border=BorderStroke(1.dp,Color.White.copy(alpha=.25f))) {
                                            Text("${region.name} · ${ordered.count {it.lesionId==region.lesionId}}",Modifier.padding(horizontal=11.dp,vertical=7.dp),style=MaterialTheme.typography.labelSmall,maxLines=1)
                                        }
                                    }
                                }
                                if(recent.note.isNotBlank()) Text(recent.note,style=MaterialTheme.typography.bodySmall,color=Color.White.copy(alpha=.82f),maxLines=2,overflow=TextOverflow.Ellipsis)
                            }

                            Button(
                                onClick=onCapture,
                                modifier=Modifier.fillMaxWidth().heightIn(min=54.dp),
                                shape=RoundedCornerShape(16.dp),
                                colors=ButtonDefaults.buttonColors(containerColor=Color(0xFFF0F3E9),contentColor=Color(0xFF214B3E)),
                            ) {
                                Icon(Icons.Outlined.CameraAlt,null,Modifier.size(21.dp));Spacer(Modifier.width(9.dp))
                                Text("Chụp ảnh mới",style=MaterialTheme.typography.titleSmall)
                                Spacer(Modifier.weight(1f));Icon(Icons.AutoMirrored.Outlined.ArrowForward,null,Modifier.size(18.dp))
                            }

                            Row(horizontalArrangement=Arrangement.spacedBy(8.dp)) {
                                HomeSecondaryAction("Chọn ảnh có sẵn",Icons.Outlined.PhotoLibrary,onPick)
                                if(!demo&&onPickFile!=null) HomeSecondaryAction("Chọn tệp ảnh",Icons.Outlined.FolderOpen,onPickFile)
                            }
                            if(!storage) {
                                TextButton(onClick=onSettings,contentPadding=PaddingValues(0.dp)) {
                                    Icon(Icons.Outlined.Lock,null,Modifier.size(15.dp),tint=Color(0xFFE0E9DD));Spacer(Modifier.width(6.dp))
                                    Text("Chưa bật lưu nhật ký · Thiết lập",style=MaterialTheme.typography.bodySmall,color=Color.White.copy(alpha=.9f))
                                }
                            }
                        }
                    }

                    if(!controlsVisible) {
                        Surface(onClick={controlsVisible=true},color=Color(0xC91A2822),contentColor=Color.White,shape=RoundedCornerShape(99.dp),border=BorderStroke(1.dp,Color.White.copy(alpha=.4f)),modifier=Modifier.align(Alignment.End)) {
                            Row(Modifier.padding(horizontal=15.dp,vertical=10.dp),verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(7.dp)) {
                                Icon(Icons.Outlined.ExpandLess,null,Modifier.size(18.dp));Text("Hiện thông tin",style=MaterialTheme.typography.labelMedium)
                            }
                        }
                    }

                }
            }
        }
    }
    viewing?.let {PhotoViewer(it,onDismiss={viewing=null})}
}

@Composable
private fun RowScope.HomeSecondaryAction(label:String,icon:androidx.compose.ui.graphics.vector.ImageVector,onClick:()->Unit) {
    Surface(onClick=onClick,modifier=Modifier.weight(1f).heightIn(min=52.dp),color=Color.White.copy(alpha=.10f),contentColor=Color.White,shape=RoundedCornerShape(14.dp),border=BorderStroke(1.dp,Color.White.copy(alpha=.23f))) {
        Row(Modifier.fillMaxWidth().padding(horizontal=8.dp,vertical=8.dp),horizontalArrangement=Arrangement.Center,verticalAlignment=Alignment.CenterVertically) {
            Icon(icon,null,Modifier.size(18.dp));Spacer(Modifier.width(6.dp))
            Text(label,style=MaterialTheme.typography.labelSmall,maxLines=2,overflow=TextOverflow.Ellipsis)
        }
    }
}
