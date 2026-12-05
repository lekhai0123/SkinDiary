package vn.datn.skindiary.ui

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.Chat
import androidx.compose.material.icons.automirrored.outlined.ArrowForward
import androidx.compose.material.icons.automirrored.outlined.FactCheck
import androidx.compose.material.icons.automirrored.outlined.MenuBook
import androidx.compose.material.icons.outlined.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import vn.datn.skindiary.data.JournalScan
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

@Composable
fun DiaryPage(content: @Composable ColumnScope.() -> Unit) {
    BoxWithConstraints(Modifier.fillMaxSize()) {
        val gutter = if (maxWidth >= 600.dp) 32.dp else 20.dp
        val contentWidth = if (maxWidth > 900.dp) 900.dp else maxWidth
        Column(
            Modifier.width(contentWidth).align(Alignment.TopCenter).fillMaxHeight()
                .verticalScroll(rememberScrollState())
                .padding(horizontal=gutter).padding(top=18.dp,bottom=32.dp),
            verticalArrangement=Arrangement.spacedBy(20.dp),
            content=content,
        )
    }
}

/** Atmospheric illustration used behind glass controls; never represents a saved observation. */
@Composable
fun SkinAtmosphereCover(
    modifier: Modifier = Modifier,
    content: @Composable BoxScope.() -> Unit,
) {
    Box(modifier.clip(RoundedCornerShape(28.dp)).background(Color(0xFF26372F))) {
        Image(
            painter=painterResource(vn.datn.skindiary.R.drawable.skin_journal_atmosphere),
            contentDescription="Ảnh minh họa cẳng tay khỏe mạnh, không phải ảnh hồ sơ da",
            modifier=Modifier.fillMaxSize(),
            contentScale=ContentScale.Crop,
        )
        Box(
            Modifier.fillMaxSize().background(
                Brush.verticalGradient(
                    listOf(Color(0x120E1915), Color(0x00101815), Color(0x5E101815)),
                ),
            ),
        )
        content()
    }
}

/** Translucent reading surface for image overlays. Keep text dark and the fill mostly opaque. */
@Composable
fun GlassPanel(
    modifier: Modifier = Modifier,
    content: @Composable ColumnScope.() -> Unit,
) {
    Surface(
        modifier=modifier,
        shape=RoundedCornerShape(22.dp),
        color=Color(0xFFF8F8F2).copy(alpha=.90f),
        contentColor=MaterialTheme.colorScheme.onSurface,
        border=BorderStroke(1.dp,Color.White.copy(alpha=.88f)),
        shadowElevation=8.dp,
    ) {
        Column(Modifier.padding(horizontal=18.dp,vertical=16.dp),verticalArrangement=Arrangement.spacedBy(8.dp),content=content)
    }
}

/** Shared floating navigation rail. On the home canvas it sits directly over the photograph. */
@Composable
fun JournalNavigationBar(
    selected:String,
    modifier:Modifier=Modifier,
    onHome:()->Unit,
    onTracking:()->Unit,
    onChat:()->Unit,
    onLibrary:()->Unit,
) {
    Surface(
        modifier=modifier.fillMaxWidth().height(72.dp),
        shape=RoundedCornerShape(22.dp),
        color=Color(0xD91B332B),
        contentColor=Color.White,
        border=BorderStroke(0.dp,Color.Transparent),
        shadowElevation=12.dp,
    ) {
        Row(Modifier.fillMaxSize().padding(5.dp),verticalAlignment=Alignment.CenterVertically) {
            JournalTab("Trang chủ",Icons.Outlined.Home,selected=="home",onHome)
            JournalTab("Theo dõi",Icons.Outlined.Layers,selected=="tracking",onTracking)
            JournalTab("Hỏi đáp",Icons.AutoMirrored.Outlined.Chat,selected=="chat",onChat)
            JournalTab("Thư viện",Icons.AutoMirrored.Outlined.MenuBook,selected=="library",onLibrary)
        }
    }
}

@Composable
private fun RowScope.JournalTab(
    label:String,icon:ImageVector,selected:Boolean,onClick:()->Unit,
) {
    val ink=if(selected)Color(0xFF214B3E) else Color.White.copy(alpha=.88f)
    Surface(
        onClick=onClick,
        modifier=Modifier.weight(1f).fillMaxHeight(),
        shape=RoundedCornerShape(17.dp),
        color=if(selected)Color(0xFFF0F3E9) else Color.Transparent,
        contentColor=ink,
    ) {
        Column(Modifier.fillMaxSize().padding(vertical=5.dp),horizontalAlignment=Alignment.CenterHorizontally,verticalArrangement=Arrangement.Center) {
            Icon(icon,contentDescription=null,modifier=Modifier.size(19.dp))
            Text(label,style=MaterialTheme.typography.labelSmall.copy(fontSize=10.sp),maxLines=1)
        }
    }
}

@Composable
fun PageHeading(title:String, subtitle:String?=null) {
    Column(verticalArrangement=Arrangement.spacedBy(8.dp)) {
        Text(title,style=MaterialTheme.typography.headlineLarge,modifier=Modifier.semantics {heading()})
        subtitle?.let {Text(it,color=MaterialTheme.colorScheme.onSurfaceVariant,style=MaterialTheme.typography.bodyMedium)}
    }
}

@Composable
fun SectionLabel(value:String) {
    Text(value,style=MaterialTheme.typography.labelMedium,color=MaterialTheme.colorScheme.onSurfaceVariant,letterSpacing=1.5.sp,modifier=Modifier.semantics {heading()})
}

@Composable
fun ActionButton(label:String,icon:ImageVector=Icons.Outlined.CameraAlt,onClick:()->Unit) {
    Button(onClick=onClick,shape=RoundedCornerShape(18.dp),modifier=Modifier.fillMaxWidth().heightIn(min=56.dp),contentPadding=PaddingValues(18.dp)) {
        Icon(icon,null,Modifier.size(22.dp));Spacer(Modifier.width(12.dp));Text(label,style=MaterialTheme.typography.titleSmall)
        Spacer(Modifier.weight(1f));Icon(Icons.AutoMirrored.Outlined.ArrowForward,null,Modifier.size(18.dp))
    }
}

// Original vector motif: a blank journal, not a simulated patient photo or result.
@Composable
fun JournalMotif(modifier:Modifier=Modifier) {
    val pine=MaterialTheme.colorScheme.primary
    Canvas(modifier.height(154.dp).fillMaxWidth()) {
        val w=size.width;val h=size.height
        drawCircle(Color(0xFFE8EDE3),h*.47f,Offset(w*.52f,h*.5f))
        drawRoundRect(Color(0xFFDAE5D9),Offset(w*.30f,h*.15f),Size(w*.35f,h*.72f),cornerRadius=androidx.compose.ui.geometry.CornerRadius(12f,12f))
        drawRoundRect(Color(0xFFFFFDF8),Offset(w*.35f,h*.10f),Size(w*.35f,h*.72f),cornerRadius=androidx.compose.ui.geometry.CornerRadius(12f,12f))
        drawLine(pine.copy(alpha=.3f),Offset(w*.39f,h*.16f),Offset(w*.39f,h*.75f),2f)
        drawRoundRect(pine.copy(alpha=.13f),Offset(w*.43f,h*.20f),Size(w*.22f,h*.30f),cornerRadius=androidx.compose.ui.geometry.CornerRadius(6f,6f))
        drawCircle(pine.copy(alpha=.6f),h*.04f,Offset(w*.59f,h*.29f))
        drawLine(pine.copy(alpha=.3f),Offset(w*.44f,h*.59f),Offset(w*.62f,h*.59f),3f)
        drawLine(pine.copy(alpha=.18f),Offset(w*.44f,h*.67f),Offset(w*.57f,h*.67f),3f)
        drawCircle(pine.copy(alpha=.24f),h*.07f,Offset(w*.74f,h*.7f),style=Stroke(2f))
    }
}

@Composable
fun ScanImage(scan:JournalScan,label:String,modifier:Modifier=Modifier,scale:ContentScale=ContentScale.Fit) {
    // Decode once per payload, rather than on every animation/recomposition.
    val bitmap=remember(scan.id,scan.jpeg) {scan.bitmap()}
    Box(modifier.clip(RoundedCornerShape(18.dp)).background(MaterialTheme.colorScheme.surfaceVariant),contentAlignment=Alignment.Center) {
        if(bitmap!=null) Image(bitmap.asImageBitmap(),label,Modifier.fillMaxSize(),contentScale=scale)
        else Icon(Icons.Outlined.HideImage,"Image unavailable",tint=MaterialTheme.colorScheme.onSurfaceVariant)
    }
}

fun diaryDate(time:Long,pattern:String="dd MMM · HH:mm"):String = SimpleDateFormat(pattern,Locale.forLanguageTag("vi-VN")).format(Date(time))

