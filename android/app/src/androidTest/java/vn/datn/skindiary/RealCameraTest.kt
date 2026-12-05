package vn.datn.skindiary

import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Rule
import org.junit.Test

class RealCameraTest {
    @get:Rule val ui=createAndroidComposeRule<MainActivity>()
    @Test fun cameraCapturesEmulatedImageWithoutPredictionsAndRebindsAfterBack() {
        val automation=InstrumentationRegistry.getInstrumentation().uiAutomation
        // The AVD uses its built-in emulated camera; avoid a brittle Android 16
        // permission-controller dialog, which is outside this camera-preview test.
        automation.grantRuntimePermission(ui.activity.packageName,android.Manifest.permission.CAMERA)
        val prefs=ui.activity.getSharedPreferences("consent",0)
        val previousStorage=prefs.getBoolean("storage_server_v1",false)
        prefs.edit().putBoolean("onboarded_server_v1",true).putBoolean("storage_server_v1",false).commit()
        ui.activityRule.scenario.recreate()
        ui.waitUntil(10000) {runCatching {ui.onAllNodesWithText("Chụp ảnh mới").fetchSemanticsNodes().isNotEmpty()}.getOrDefault(false)}
        try {repeat(2) {attempt ->
            ui.waitUntil(10000) {runCatching {ui.onAllNodesWithText("Chụp ảnh mới").fetchSemanticsNodes().isNotEmpty()}.getOrDefault(false)}
            ui.onNodeWithText("Chụp ảnh mới").performClick()
            assert(ui.activity.checkSelfPermission(android.Manifest.permission.CAMERA)==android.content.pm.PackageManager.PERMISSION_GRANTED)
            ui.waitUntil(15000) { runCatching {ui.onNodeWithText("Chụp ảnh").assertIsEnabled();true}.getOrDefault(false) }
            ui.onNodeWithText("Chụp ảnh").performClick()
            ui.waitUntil(15000) {ui.onAllNodesWithText("Ảnh quan sát của bạn").fetchSemanticsNodes().isNotEmpty()}
            ui.onAllNodesWithText("Các khả năng mô hình đề xuất").assertCountEquals(0)
            ui.onNodeWithText("Dự đoán lớp từ ảnh").assertExists()
            if(attempt==0) {
                ui.onNodeWithText("Lưu ảnh quan sát").performScrollTo().performClick()
                ui.onNodeWithText("Lưu ảnh vào nhật ký?").assertIsDisplayed()
                ui.onNodeWithText("Chưa lưu").performClick()
                org.junit.Assert.assertFalse(prefs.getBoolean("storage_server_v1",false))
                ui.onNodeWithText("Ảnh quan sát của bạn").assertExists()
                ui.onNodeWithText("Lưu ảnh quan sát").performScrollTo().performClick()
                ui.onNodeWithText("Đồng ý lưu").performClick()
                ui.waitUntil(10000) {ui.onAllNodesWithText("Lưu vào nhật ký").fetchSemanticsNodes().isNotEmpty()}
                org.junit.Assert.assertTrue(prefs.getBoolean("storage_server_v1",false))
                ui.onNodeWithText("Lưu").assertIsNotEnabled()
                ui.onNodeWithText("Hủy").performClick()
                // No submit: the real photo stays in RAM and no observation is created.
            }
            ui.onNodeWithContentDescription("Về trang chủ").performClick()
        }} finally {prefs.edit().putBoolean("storage_server_v1",previousStorage).commit()}
    }
}
