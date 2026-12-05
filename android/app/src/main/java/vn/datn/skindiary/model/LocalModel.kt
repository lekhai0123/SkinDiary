package vn.datn.skindiary.model

import android.content.Context
import android.graphics.Bitmap
import android.graphics.Color
import org.json.JSONObject
import org.tensorflow.lite.DataType
import org.tensorflow.lite.Interpreter
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.security.MessageDigest

/** Checkpoint inference; research results remain separate from validated screening. */
class LocalModel(context:Context):AutoCloseable {
    private val audit=JSONObject(context.assets.open("model_audit.json").bufferedReader().use {it.readText()})
    private val bytes=context.assets.open("student_fp32.tflite").use {it.readBytes()}
    private val interpreter:Interpreter
    init {
        val hash=MessageDigest.getInstance("SHA-256").digest(bytes).joinToString("") { "%02x".format(it) }
        require(hash==audit.getString("tflite_sha256")) { "Model hash mismatch" }
        val buffer=ByteBuffer.allocateDirect(bytes.size).order(ByteOrder.nativeOrder()).apply {put(bytes);rewind()}
        interpreter=Interpreter(buffer,Interpreter.Options().setNumThreads(2))
        require(interpreter.inputTensorCount==1 && interpreter.outputTensorCount==1)
        require(interpreter.getInputTensor(0).shape().contentEquals(intArrayOf(1,3,224,224)))
        require(interpreter.getInputTensor(0).dataType()==DataType.FLOAT32)
        require(interpreter.getOutputTensor(0).shape().contentEquals(intArrayOf(1,31)))
        require(interpreter.getOutputTensor(0).dataType()==DataType.FLOAT32)
    }
    fun userPredictionsAvailable():Boolean = false // No validated quality/energy/calibration config exists.
    fun classify(bitmap:Bitmap):PhotoPrediction {
        require(bitmap.width>=32 && bitmap.height>=32) { "Ảnh quá nhỏ; chọn ảnh rõ hơn." }
        val resized=Bitmap.createScaledBitmap(bitmap,224,224,true)
        val pixels=IntArray(224*224);resized.getPixels(pixels,0,224,0,0,224,224)
        val input=ByteBuffer.allocateDirect(3*224*224*4).order(ByteOrder.nativeOrder())
        val means=floatArrayOf(.485f,.456f,.406f);val stds=floatArrayOf(.229f,.224f,.225f)
        for(channel in 0..2) for(pixel in pixels) {
            val value=when(channel){0->Color.red(pixel);1->Color.green(pixel);else->Color.blue(pixel)}
            input.putFloat((value/255f-means[channel])/stds[channel])
        }
        if(resized!==bitmap)resized.recycle()
        input.rewind();val output=arrayOf(FloatArray(31));val started=System.nanoTime()
        interpreter.run(input,output);require(output[0].all {it.isFinite()})
        return PhotoScores.fromLogits(output[0],labels,(System.nanoTime()-started)/1_000_000)
    }
    private val labels:List<String> = JSONObject(context.assets.open("class_names.json").bufferedReader().use {it.readText()}).getJSONArray("class_names").let { a ->
        require(a.length()==31);(0 until a.length()).map {a.getString(it)}
    }
    fun diagnosticZeroInput():FloatArray {
        val input=ByteBuffer.allocateDirect(3*224*224*4).order(ByteOrder.nativeOrder())
        val output=arrayOf(FloatArray(31))
        interpreter.run(input,output)
        require(output[0].all {it.isFinite()})
        return output[0]
    }
    fun diagnosticRgbPattern():FloatArray {
        val input=ByteBuffer.allocateDirect(3*224*224*4).order(ByteOrder.nativeOrder())
        val means=floatArrayOf(.485f,.456f,.406f)
        val stds=floatArrayOf(.229f,.224f,.225f)
        for(channel in 0..2) for(y in 0 until 224) for(x in 0 until 224) {
            val pixel=when(channel) {0->x%256;1->y%256;else->(x+y)%256}
            input.putFloat((pixel/255f-means[channel])/stds[channel])
        }
        input.rewind()
        val output=arrayOf(FloatArray(31))
        interpreter.run(input,output)
        require(output[0].all {it.isFinite()})
        return output[0]
    }
    override fun close()=interpreter.close()
}
