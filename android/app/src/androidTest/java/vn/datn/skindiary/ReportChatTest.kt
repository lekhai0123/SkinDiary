package vn.datn.skindiary

import androidx.activity.compose.setContent
import androidx.compose.ui.test.*
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.graphics.asAndroidBitmap
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Rule
import org.junit.Test
import vn.datn.skindiary.data.AssistantClient
import vn.datn.skindiary.ui.AssistantView
import java.io.File

class ReportChatTest {
    @get:Rule val ui=createAndroidComposeRule<MainActivity>()
    @Test fun publishedAnswerAndCitationsRenderOnPhone() {
        org.junit.Assume.assumeTrue(InstrumentationRegistry.getArguments().getString("localBackend")=="true")
        val prefs=ui.activity.getSharedPreferences("assistant",0)
        val previous=prefs.getBoolean("report_preview",false)
        prefs.edit().putBoolean("report_preview",false).commit()
        try {
            ui.runOnUiThread {ui.activity.setContent {DiaryTheme {AssistantView(AssistantClient({true}),true,"Bệnh vảy nến có những biểu hiện nào?")}}}
            ui.onNodeWithContentDescription("Gửi câu hỏi").performSemanticsAction(SemanticsActions.OnClick) {it()}
            ui.waitUntil(120000) {ui.onAllNodesWithText("Trả lời có nguồn").fetchSemanticsNodes().isNotEmpty()}
            ui.onNodeWithText("Trả lời có nguồn").assertExists()
            ui.onAllNodesWithText("Bộ Y tế",substring=true).onFirst().assertExists()
            ui.onAllNodesWithContentDescription("Xem chi tiết nguồn").onFirst().performSemanticsAction(SemanticsActions.OnClick) {it()}
            ui.onNodeWithText("Mở tài liệu gốc").assertExists()
            ui.onAllNodesWithText("Đoạn bằng chứng:",substring=true).onFirst().assertExists()
            ui.onAllNodesWithContentDescription("Ẩn chi tiết nguồn").onFirst().performSemanticsAction(SemanticsActions.OnClick) {it()}
            val folder=File(ui.activity.getExternalFilesDir(null),"ui-qa").apply {mkdirs()}
            ui.onRoot().captureToImage().asAndroidBitmap().let {shot->File(folder,"report-chat.png").outputStream().use {shot.compress(android.graphics.Bitmap.CompressFormat.PNG,100,it)}}
        } finally {prefs.edit().putBoolean("report_preview",previous).commit()}
    }
}
