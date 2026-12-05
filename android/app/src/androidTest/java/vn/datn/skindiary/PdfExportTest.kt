package vn.datn.skindiary

import android.graphics.Bitmap
import android.graphics.Color
import android.graphics.pdf.PdfRenderer
import android.os.ParcelFileDescriptor
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assert.*
import org.junit.Test
import vn.datn.skindiary.data.JournalPdf
import vn.datn.skindiary.data.JournalScan
import java.io.ByteArrayOutputStream
import java.io.File

class PdfExportTest {
    @Test fun exportHandlesPortraitImagesAndLongNotesAcrossPages() {
        val context=InstrumentationRegistry.getInstrumentation().targetContext
        val photo=Bitmap.createBitmap(100,600,Bitmap.Config.ARGB_8888).apply {eraseColor(Color.rgb(196,172,137))}
        val jpeg=ByteArrayOutputStream().apply {photo.compress(Bitmap.CompressFormat.JPEG,85,this)}.toByteArray();photo.recycle()
        val record=JournalScan("pdf-fixture","pdf-region","Vùng thử xuất PDF","Tay trái","Ghi chú thử, không phải dữ liệu sức khỏe. ".repeat(45),1791250000000L,jpeg)
        val file=File.createTempFile("pdf-qa-",".pdf",context.cacheDir)
        try {
            file.outputStream().use {JournalPdf.write(listOf(record,record.copy(id="second",note="Bản ghi thứ hai.")),it)}
            assertTrue(file.length()>1000)
            PdfRenderer(ParcelFileDescriptor.open(file,ParcelFileDescriptor.MODE_READ_ONLY)).use {renderer->
                assertTrue("Long notes must continue onto further pages",renderer.pageCount>=3)
                val dir=File(context.getExternalFilesDir(null),"ui-qa").apply {mkdirs()}
                for(index in listOf(0,renderer.pageCount-1))renderer.openPage(index).use {page->
                    val bitmap=Bitmap.createBitmap(page.width,page.height,Bitmap.Config.ARGB_8888).apply {eraseColor(Color.WHITE)}
                    page.render(bitmap,null,null,PdfRenderer.Page.RENDER_MODE_FOR_DISPLAY)
                    File(dir,"pdf-page-$index.png").outputStream().use {bitmap.compress(Bitmap.CompressFormat.PNG,100,it)}
                    bitmap.recycle()
                }
            }
        } finally {file.delete()}
    }
}
