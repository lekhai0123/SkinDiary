package vn.datn.skindiary

import androidx.test.platform.app.InstrumentationRegistry
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import vn.datn.skindiary.model.LocalModel
import kotlin.math.abs

class ModelContractTest {
    @Test fun artifactMatchesCheckpointFixtureButDoesNotEnableUserPredictions() {
        val context=InstrumentationRegistry.getInstrumentation().targetContext
        val audit=JSONObject(context.assets.open("model_audit.json").bufferedReader().use {it.readText()})
        LocalModel(context).use { model ->
            assertFalse(model.userPredictionsAvailable())
            val output=model.diagnosticZeroInput()
            val reference=audit.getJSONArray("reference_logits")
            val maxError=output.indices.maxOf { abs(output[it]-reference.getDouble(it).toFloat()) }
            assertTrue("Checkpoint/TFLite fixture mismatch: $maxError",maxError<0.01f)
            val rgbOutput=model.diagnosticRgbPattern()
            val rgbReference=audit.getJSONArray("reference_rgb_logits")
            val rgbError=rgbOutput.indices.maxOf {abs(rgbOutput[it]-rgbReference.getDouble(it).toFloat())}
            assertTrue("RGB normalization fixture mismatch: $rgbError",rgbError<0.01f)
            val bitmap=android.graphics.Bitmap.createBitmap(224,224,android.graphics.Bitmap.Config.ARGB_8888)
            for(y in 0 until 224)for(x in 0 until 224)bitmap.setPixel(x,y,android.graphics.Color.rgb(x,y,(x+y)%256))
            val prediction=model.classify(bitmap)
            val expected=rgbOutput.indices.sortedByDescending {rgbOutput[it]}.take(3)
            assertEquals(expected,prediction.top.map {it.index})
            assertTrue(prediction.top.all {it.label.isNotBlank()&&it.score.isFinite()})
            bitmap.recycle()
            android.util.Log.i("ModelContractTest","Fixture errors: zero=$maxError rgb=$rgbError")
        }
    }
}
