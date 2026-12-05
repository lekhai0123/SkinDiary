package vn.datn.skindiary

import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Paint
import androidx.core.content.res.ResourcesCompat
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import androidx.activity.compose.setContent
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.background
import androidx.compose.material3.*
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.asAndroidBitmap
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.unit.Density
import androidx.compose.ui.unit.dp
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Rule
import org.junit.Test
import vn.datn.skindiary.data.JournalScan
import vn.datn.skindiary.ui.*
import java.io.ByteArrayOutputStream
import java.io.File

/** Isolated graphics and records: no journal repository calls, no health images. */
class VisualDesignTest {
    @get:Rule val ui=createAndroidComposeRule<MainActivity>()
    private fun fixtures():List<JournalScan> {
        val bitmap=Bitmap.createBitmap(480,360,Bitmap.Config.ARGB_8888)
        Canvas(bitmap).apply {drawColor(android.graphics.Color.rgb(225,230,213));drawCircle(240f,180f,92f,Paint().apply {color=android.graphics.Color.rgb(108,141,121)})}
        val jpeg=ByteArrayOutputStream().apply {bitmap.compress(Bitmap.CompressFormat.JPEG,85,this)}.toByteArray()
        val portrait=Bitmap.createBitmap(160,640,Bitmap.Config.ARGB_8888)
        Canvas(portrait).apply {drawColor(android.graphics.Color.rgb(226,206,183));drawCircle(80f,32f,20f,Paint().apply {color=android.graphics.Color.rgb(108,141,121)});drawCircle(80f,608f,20f,Paint().apply {color=android.graphics.Color.rgb(108,141,121)})}
        val tall=ByteArrayOutputStream().apply {portrait.compress(Bitmap.CompressFormat.JPEG,85,this)}.toByteArray()
        return (0..6).map {i -> JournalScan("qa-$i","region-${if(i<3) 0 else i-2}",if(i<3) "Vùng thử có tên dài để kiểm tra xuống dòng" else "Vùng thử ${i-1}","Tay trái","Đồ họa thử bố cục, không phải ảnh da hay kết quả phân tích.",1791250000000L-i*86400000L,if(i==2)tall else jpeg)}
    }
    private fun render(font:Float=1f,width:Float=360f,content:@androidx.compose.runtime.Composable ()->Unit) {
        ui.runOnUiThread {ui.activity.setContent {DiaryTheme {
            // Simulates logical widths on one phone; not a second physical device.
            CompositionLocalProvider(LocalDensity provides Density(ui.activity.resources.displayMetrics.widthPixels/width,font)) {
                Column(Modifier.fillMaxSize().widthIn(max=width.dp).background(MaterialTheme.colorScheme.background).statusBarsPadding().navigationBarsPadding()) {
                    Text("QA · DỮ LIỆU ĐỒ HỌA THỬ",style=MaterialTheme.typography.labelSmall)
                    Box(Modifier.weight(1f)) {content()}
                }
            }
        }}}
        ui.waitForIdle()
    }
    private fun shot(name:String) {
        ui.waitForIdle()
        val directory=File(ui.activity.getExternalFilesDir(null),"ui-qa").apply {mkdirs()}
        // Capture this Compose window, excluding other apps' notifications/chat overlays.
        val dialogs=ui.onAllNodes(isDialog())
        val target=if(dialogs.fetchSemanticsNodes().isNotEmpty())dialogs.onFirst() else ui.onRoot()
        val bitmap=target.captureToImage().asAndroidBitmap()
        File(directory,"$name.png").outputStream().use {bitmap.compress(Bitmap.CompressFormat.PNG,100,it)}
    }
    @Test fun representativeScreensAndRegionPicker() {
        val paint=Paint().apply {typeface=ResourcesCompat.getFont(ui.activity,R.font.lora)}
        "Nhật ký ấm áp. Một chút quan tâm, mỗi ngày. Những lần ghi nhận.".filterNot {it.isWhitespace()}.forEach {assertTrue("Missing title glyph: $it",paint.hasGlyph(it.toString()))}
        val scans=fixtures()
        render {HomeJournal(emptyList(),false,false,null,{},{},{},{},{},onTracking={})}
        ui.onNodeWithText("Chụp ảnh mới").assertIsDisplayed();shot("home-empty-360")
        render {HomeJournal(scans,true,false,null,{},{},{},{},{},onTracking={})}
        shot("home-populated-360")
        render(width=412f) {HomeJournal(scans,true,false,null,{},{},{},{},{},onTracking={})}
        shot("home-populated-width-412-simulated")
        var exported:List<JournalScan> = emptyList()
        render {JournalView(scans,null,null,{},{},{},onExport={exported=it})}
        ui.onNodeWithText("Thêm ảnh").assertIsDisplayed();shot("timeline-360")
        ui.onNodeWithTag("journal-list").performScrollToNode(hasTestTag("pick-qa-0"))
        ui.onNodeWithTag("pick-qa-0").performClick()
        ui.onNodeWithTag("journal-list").performScrollToNode(hasTestTag("pick-qa-1"))
        ui.onNodeWithTag("pick-qa-1").performClick()
        ui.onNodeWithText("So sánh 2/2").performClick();shot("compare-360")
        ui.onNodeWithTag("photo-zoom").performSemanticsAction(SemanticsActions.SetProgress) {it(2f)}
        ui.onNodeWithTag("compare-image-0").performTouchInput {swipe(center,center+androidx.compose.ui.geometry.Offset(70f,30f),500)}
        val first=ui.onNodeWithTag("compare-image-0").fetchSemanticsNode().config[SemanticsProperties.StateDescription]
        val second=ui.onNodeWithTag("compare-image-1").fetchSemanticsNode().config[SemanticsProperties.StateDescription]
        org.junit.Assert.assertEquals(first,second)
        org.junit.Assert.assertTrue("Pan should move the images",first!="2.0;0.0;0.0")
        shot("compare-zoom-pan")
        ui.onNodeWithText("Toàn ảnh").performClick()
        org.junit.Assert.assertEquals("1.0;0.0;0.0",ui.onNodeWithTag("compare-image-0").fetchSemanticsNode().config[SemanticsProperties.StateDescription])
        ui.onNodeWithContentDescription("Đóng xem ảnh").performClick()
        ui.onNodeWithTag("journal-list").performScrollToNode(hasText("Xuất nhật ký vùng này · PDF"))
        ui.onNodeWithText("Xuất nhật ký vùng này · PDF").performClick()
        org.junit.Assert.assertEquals(setOf("qa-0","qa-1","qa-2"),exported.map {it.id}.toSet())
        ui.onNodeWithTag("journal-list").performScrollToNode(hasText("Tất cả ngày ghi nhận"))
        ui.onNodeWithText("Tất cả ngày ghi nhận").performScrollTo().performClick()
        ui.onNodeWithText(diaryDate(scans[0].capturedAt,"dd/MM/yyyy")).performClick()
        ui.onAllNodesWithTag("pick-qa-1").assertCountEquals(0)
        ui.onNodeWithText("Mở ảnh").performScrollTo().performClick();shot("single-image")
        ui.onNodeWithContentDescription("Đóng xem ảnh").performClick()
        render(1.5f) {PhotoComparison(scans.take(3),listOf("qa-1","qa-0"),{})}
        shot("compare-large-font-360")
        render(width=412f) {PhotoComparison(scans.take(3),listOf("qa-2","qa-0"),{})}
        shot("compare-width-412-simulated")
        render(1.5f) {HomeJournal(emptyList(),false,false,null,{},{},{},{},{},onTracking={})}
        ui.onNodeWithText("Chụp ảnh mới").assertIsDisplayed();shot("home-large-font-360")
        render {ObservationDialog(scans,null,{}, {_,_,_,_->})}
        ui.onNodeWithText("Tạo vùng theo dõi mới").performClick()
        ui.onNodeWithText("Vùng thử 5").performScrollTo().performClick()
        ui.onNodeWithText("Tên vùng theo dõi").assertExists();shot("save-fifth-region")
        ui.onNodeWithText("Ghi chú (không bắt buộc)").performClick().performTextInput("Ghi chú thử với bàn phím đang mở")
        shot("save-keyboard")
    }
    @Test fun actualShellScreens() {
        val prefs=ui.activity.getSharedPreferences("consent",0)
        val previousText=prefs.getBoolean("text",false)
        prefs.edit().putBoolean("text",true).commit()
        ui.activityRule.scenario.recreate()
        try {
        ui.waitUntil(10000) {runCatching {ui.onAllNodesWithText("Bắt đầu").fetchSemanticsNodes().isNotEmpty() || ui.onAllNodesWithText("Chụp ảnh mới").fetchSemanticsNodes().isNotEmpty()}.getOrDefault(false)}
        if(ui.onAllNodesWithText("Bắt đầu").fetchSemanticsNodes().isNotEmpty()) ui.onNodeWithText("Bắt đầu").performScrollTo().performClick()
        ui.onNodeWithText("Chụp ảnh mới").assertIsDisplayed();shot("app-home")
        ui.onNodeWithText("Theo dõi").performClick();shot("app-tracking")
        ui.onNodeWithText("Thư viện").performClick();shot("app-library")
        ui.onNodeWithText("Mở trợ lý").performScrollTo().performClick();shot("app-assistant")
        ui.onNodeWithContentDescription("Cài đặt").performClick();shot("app-settings")
        ui.onNodeWithText("Giới thiệu & thử nghiệm").performScrollTo().performClick()
        ui.onNodeWithText("Phiên bản ${BuildConfig.VERSION_NAME} · Phân tích bệnh chưa khả dụng").performScrollTo().assertIsDisplayed()
        shot("app-about-version")
        } finally {prefs.edit().putBoolean("text",previousText).commit()}
    }

    @Test fun homeActionsAndNavigationExposeLabeledClickSemantics() {
        ui.waitUntil(10000) {runCatching {ui.onAllNodesWithText("Bắt đầu").fetchSemanticsNodes().isNotEmpty() || ui.onAllNodesWithText("Chụp ảnh mới").fetchSemanticsNodes().isNotEmpty()}.getOrDefault(false)}
        if(ui.onAllNodesWithText("Bắt đầu").fetchSemanticsNodes().isNotEmpty()) ui.onNodeWithText("Bắt đầu").performScrollTo().performClick()
        listOf("Chụp ảnh mới","Chọn ảnh có sẵn","Chọn tệp ảnh","Kiểm tra dấu hiệu cảnh báo").forEach {label->
            ui.onNodeWithText(label).assertExists().assertHasClickAction()
        }
        ui.onNodeWithContentDescription("Cài đặt").assertExists().assertHasClickAction()
        listOf("Trang chủ","Theo dõi","Hỏi đáp","Thư viện").forEach {label->
            ui.onNodeWithText(label).assertExists().assertHasClickAction()
        }
    }

    @Test fun reducedMotionSwitchPersistsItsSetting() {
        val appearance=ui.activity.getSharedPreferences("appearance",0)
        val previous=appearance.getBoolean("reduced_motion",false)
        try {
            ui.waitUntil(10000) {runCatching {ui.onAllNodesWithText("Bắt đầu").fetchSemanticsNodes().isNotEmpty() || ui.onAllNodesWithText("Chụp ảnh mới").fetchSemanticsNodes().isNotEmpty()}.getOrDefault(false)}
            if(ui.onAllNodesWithText("Bắt đầu").fetchSemanticsNodes().isNotEmpty()) ui.onNodeWithText("Bắt đầu").performScrollTo().performClick()
            ui.onNodeWithContentDescription("Cài đặt").performClick()
            val motionSwitch=ui.onNodeWithContentDescription("Giảm chuyển động")
            if(previous) motionSwitch.assertIsOn() else motionSwitch.assertIsOff()
            motionSwitch.performClick()
            assertEquals(!previous,appearance.getBoolean("reduced_motion",false))
            if(previous) motionSwitch.assertIsOff() else motionSwitch.assertIsOn()
            motionSwitch.performClick()
            assertEquals(previous,appearance.getBoolean("reduced_motion",false))
            if(previous) motionSwitch.assertIsOn() else motionSwitch.assertIsOff()
        } finally {
            appearance.edit().putBoolean("reduced_motion",previous).commit()
        }
    }
}
