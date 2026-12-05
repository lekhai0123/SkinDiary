package vn.datn.skindiary

import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import org.junit.Rule
import org.junit.Test
import org.junit.Before

class DiaryFlowTest {
    @get:Rule val ui = createAndroidComposeRule<MainActivity>()

    @Before fun waitForInitialScreen() {
        ui.activity.getSharedPreferences("consent",0).edit().putBoolean("onboarded_server_v1",false).apply()
        ui.activityRule.scenario.recreate()
        ui.waitUntil(10_000) {
            runCatching {
                ui.onAllNodesWithText("Bắt đầu").fetchSemanticsNodes().isNotEmpty()
            }.getOrDefault(false)
        }
        ui.onNodeWithText("Bắt đầu").performScrollTo().performClick()
        ui.onNodeWithContentDescription("Cài đặt").performClick()
        ui.onNodeWithText("Giới thiệu & thử nghiệm").performScrollTo().performClick()
        ui.onNodeWithContentDescription("Chế độ mô phỏng").performScrollTo().performClick()
        ui.onNodeWithContentDescription("Về trang chủ").performClick()
    }

    @Test fun rejectedImageStillAllowsScreeningWithoutPredictionLabels() {
        ui.onNodeWithText("Thử luồng chụp ảnh").performClick()
        ui.onNodeWithText("Bị từ chối: ngoài phạm vi").performScrollTo().performClick()
        ui.onNodeWithText("Chạy mô phỏng").performScrollTo().performClick()
        ui.waitUntil(5_000) {
            ui.onAllNodesWithText("Thử trạng thái có cảnh báo").fetchSemanticsNodes().isNotEmpty()
        }
        ui.onNodeWithText("Thử trạng thái có cảnh báo").performScrollTo().performClick()
        ui.onNodeWithText("Có dấu hiệu cần khám sớm").assertExists()
        ui.onNodeWithText("Ảnh ngoài phạm vi nhận biết").assertExists()
        ui.onAllNodesWithText("Khả năng", substring=true).assertCountEquals(0)
    }

    @Test fun skippedStandaloneScreeningIsNotReportedAsNegative() {
        ui.onNodeWithTag("home-list").performScrollToNode(hasText("Kiểm tra dấu hiệu cảnh báo"))
        ui.onNodeWithText("Kiểm tra dấu hiệu cảnh báo").performScrollTo().performClick()
        ui.onNodeWithText("Bỏ qua · chưa đánh giá").performScrollTo().performClick()
        ui.onNodeWithText("Chưa đánh giá dấu hiệu cảnh báo.").assertExists()
        ui.onNodeWithText("Bạn đã mở sàng lọc độc lập, không có kết quả ảnh.").assertExists()
        ui.onAllNodesWithText("Khả năng", substring=true).assertCountEquals(0)
    }
}
