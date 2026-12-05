package vn.datn.skindiary.media

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Matrix
import android.net.Uri
import androidx.exifinterface.media.ExifInterface
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlin.math.max
import kotlin.math.roundToInt

object Images {
    fun bounded(bitmap:Bitmap,maxSide:Int=1600):Bitmap {
        val factor=maxSide.toFloat()/max(bitmap.width,bitmap.height)
        return if(factor>=1) bitmap else Bitmap.createScaledBitmap(bitmap,(bitmap.width*factor).roundToInt().coerceAtLeast(1),(bitmap.height*factor).roundToInt().coerceAtLeast(1),true)
    }
    suspend fun read(context:Context,uri:Uri):Bitmap=withContext(Dispatchers.IO) {
        val resolver=context.contentResolver
        val bounds=BitmapFactory.Options().apply { inJustDecodeBounds=true }
        resolver.openInputStream(uri).use { BitmapFactory.decodeStream(it,null,bounds) }
        require(bounds.outWidth>0 && bounds.outHeight>0) { "Không đọc được ảnh này" }
        var sample=1
        while(max(bounds.outWidth,bounds.outHeight)/sample>3200) sample*=2
        val bitmap=resolver.openInputStream(uri).use { BitmapFactory.decodeStream(it,null,BitmapFactory.Options().apply { inSampleSize=sample }) }?:error("Không giải mã được ảnh")
        val orientation=resolver.openInputStream(uri).use { stream -> if(stream==null) ExifInterface.ORIENTATION_NORMAL else ExifInterface(stream).getAttributeInt(ExifInterface.TAG_ORIENTATION,ExifInterface.ORIENTATION_NORMAL) }
        val matrix=Matrix().apply {
            when(orientation) {
                ExifInterface.ORIENTATION_FLIP_HORIZONTAL -> setScale(-1f,1f)
                ExifInterface.ORIENTATION_ROTATE_180 -> setRotate(180f)
                ExifInterface.ORIENTATION_FLIP_VERTICAL -> setScale(1f,-1f)
                ExifInterface.ORIENTATION_TRANSPOSE -> { setRotate(90f); postScale(-1f,1f) }
                ExifInterface.ORIENTATION_ROTATE_90 -> setRotate(90f)
                ExifInterface.ORIENTATION_TRANSVERSE -> { setRotate(-90f); postScale(-1f,1f) }
                ExifInterface.ORIENTATION_ROTATE_270 -> setRotate(-90f)
            }
        }
        bounded(Bitmap.createBitmap(bitmap,0,0,bitmap.width,bitmap.height,matrix,true))
    }
}
