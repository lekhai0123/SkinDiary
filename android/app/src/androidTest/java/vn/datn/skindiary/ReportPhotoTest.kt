package vn.datn.skindiary

import android.net.Uri
import androidx.activity.compose.setContent
import androidx.compose.foundation.layout.*
import androidx.compose.material3.Text
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.asAndroidBitmap
import androidx.compose.ui.test.*
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.test.platform.app.InstrumentationRegistry
import kotlinx.coroutines.runBlocking
import org.junit.Rule
import org.junit.Test
import org.junit.Assert.*
import vn.datn.skindiary.media.Images
import vn.datn.skindiary.ui.*
import vn.datn.skindiary.model.LocalModel
import java.io.File

class ReportPhotoTest {
    @get:Rule val ui=createAndroidComposeRule<MainActivity>()
    @Test fun realDatasetImageDecodesAndClassifiesOnPhone():Unit=runBlocking {
        val context=ui.activity
        val file=File(context.cacheDir,"report-photo-fixture.jpg")
        InstrumentationRegistry.getInstrumentation().context.assets.open("report-photo-fixture.jpg").use {input->file.outputStream().use {input.copyTo(it)}}
        val bitmap=Images.read(context,Uri.fromFile(file))
        try {
            LocalModel(context).use {model ->
                val result=model.classify(bitmap)
                assertFalse(result.outsideScope)
                assertEquals("Actinic keratosis",result.top.first().label)
                android.util.Log.i("ReportPhotoTest","Top=${result.top.first().label}; score=${result.top.first().score}; energy=${result.energy}; inference=${result.elapsedMs}ms")
            }
            ui.runOnUiThread {ui.activity.setContent {DiaryTheme {DiaryPage {
                Text("QA · ẢNH TỪ TEST_CLEAN, KHÔNG PHẢI HỒ SƠ NGƯỜI DÙNG")
                LocalPhoto(bitmap,"Ảnh kiểm thử từ dataset",Modifier.fillMaxWidth())
                PhotoPredictionView(bitmap,{})
            }}}}
            ui.onNodeWithText("Dự đoán lớp từ ảnh").performScrollTo().performSemanticsAction(SemanticsActions.OnClick) {it()}
            ui.waitUntil(30000) {ui.onAllNodesWithText("Actinic keratosis").fetchSemanticsNodes().isNotEmpty()}
            ui.onNodeWithText("Actinic keratosis").performScrollTo().assertIsDisplayed()
            val folder=File(context.getExternalFilesDir(null),"ui-qa").apply {mkdirs()}
            ui.onRoot().captureToImage().asAndroidBitmap().let {shot->File(folder,"report-photo.png").outputStream().use {shot.compress(android.graphics.Bitmap.CompressFormat.PNG,100,it)}}
        } finally {file.delete()}
    }
}
