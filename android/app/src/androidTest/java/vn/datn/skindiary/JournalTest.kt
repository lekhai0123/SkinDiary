package vn.datn.skindiary

import android.graphics.Bitmap
import androidx.test.platform.app.InstrumentationRegistry
import kotlinx.coroutines.runBlocking
import org.junit.Assert.*
import org.junit.Test
import vn.datn.skindiary.data.HealthCipher
import vn.datn.skindiary.data.JournalRepository
import vn.datn.skindiary.media.Images
import java.util.UUID

class JournalTest {
    private val context get()=InstrumentationRegistry.getInstrumentation().targetContext
    @Test fun encryptedPersistenceConsentAndIsolatedDeletion() = runBlocking {
        org.junit.Assume.assumeTrue(InstrumentationRegistry.getArguments().getString("localBackend")=="true")
        val suffix=UUID.randomUUID().toString()
        val db="journal-test-$suffix.db"
        val alias="journal-test-$suffix"
        val previousStorage=context.getSharedPreferences("consent",0).getBoolean("storage_server_v1",false)
        val previousText=context.getSharedPreferences("consent",0).getBoolean("text",false)
        var repo=JournalRepository(context,db,alias)
        val photo=Bitmap.createBitmap(24,24,Bitmap.Config.ARGB_8888)
        try {
            repo.setConsent(false,true)
            assertTrue(runCatching { repo.save(photo,"Sensitive journal marker","Tay trái","Private note marker") }.isFailure)
            assertTrue(repo.load().isEmpty())
            repo.setConsent(true,false)
            val first=repo.save(photo,"Sensitive journal marker","Tay trái","Private note marker")
            val other=repo.save(photo,"Other lesion","Chân phải","")
            repo.close()
            repo=JournalRepository(context,db,alias)
            assertEquals(2,repo.load().size)
            assertEquals(24,repo.load().first().bitmap()!!.width)
            assertFalse(context.getDatabasePath(db).exists())
            val deviceToken=context.getSharedPreferences(db,0).getString("token",null)!!
            val connection=java.net.URL("http://127.0.0.1:8765/api/journal").openConnection() as java.net.HttpURLConnection
            try {
                connection.setRequestProperty("Authorization","Bearer $deviceToken")
                val rows=org.json.JSONObject(connection.inputStream.bufferedReader().use {it.readText()}).getJSONArray("items")
                for(index in 0 until rows.length()) {
                    val payload=android.util.Base64.decode(rows.getJSONObject(index).getString("payload"),android.util.Base64.NO_WRAP).toString(Charsets.ISO_8859_1)
                    assertFalse(payload.contains("Sensitive journal marker"))
                    assertFalse(payload.contains("Private note marker"))
                }
            } finally {connection.disconnect()}
            repo.setConsent(false,false)
            assertTrue(runCatching {repo.save(photo,"Blocked","Tay trái","")}.isFailure)
            assertEquals(2,repo.load().size)
            repo.deleteLesion(first)
            assertEquals(other,repo.load().single().lesionId)
            repo.clear()
            assertTrue(repo.load().isEmpty())
        } finally {
            repo.setConsent(previousStorage,previousText)
            runCatching {repo.clear()};repo.close();context.getSharedPreferences(db,0).edit().clear().commit()
        }
    }
    @Test fun authenticatedEncryptionRejectsTampering() {
        val crypto=HealthCipher("tamper-test-${UUID.randomUUID()}")
        val original="private-health-fixture".toByteArray()
        val first=crypto.encrypt(original);val second=crypto.encrypt(original)
        assertFalse(first.contentEquals(second))
        assertArrayEquals(original,crypto.decrypt(first))
        first[first.lastIndex]=(first.last().toInt() xor 1).toByte()
        assertTrue(runCatching {crypto.decrypt(first)}.isFailure)
    }
    @Test fun serverStorageRequiresNewConsentInsteadOfReusingOldLocalGrant() {
        val preferences=context.getSharedPreferences("consent",0)
        val previousLegacy=preferences.getBoolean("storage",false)
        val previousServer=preferences.getBoolean("storage_server_v1",false)
        val repository=JournalRepository(context,"migration-fixture")
        try {
            preferences.edit().putBoolean("storage",true).remove("storage_server_v1").commit()
            assertFalse(repository.storageConsent())
        } finally {
            preferences.edit().putBoolean("storage",previousLegacy).putBoolean("storage_server_v1",previousServer).commit()
            repository.close()
        }
    }
    @Test fun imageIsBoundedBeforeRetention() {
        val original=Bitmap.createBitmap(4000,2000,Bitmap.Config.ARGB_8888)
        val result=Images.bounded(original)
        assertEquals(1600,result.width);assertEquals(800,result.height)
        original.recycle();result.recycle()
    }
    @Test fun selectedImageDecoderAppliesExifRotation()=runBlocking {
        val file=java.io.File.createTempFile("exif-fixture-",".jpg",context.cacheDir)
        try {
            val original=Bitmap.createBitmap(240,120,Bitmap.Config.ARGB_8888)
            file.outputStream().use {original.compress(Bitmap.CompressFormat.JPEG,90,it)}
            original.recycle()
            androidx.exifinterface.media.ExifInterface(file).apply {
                setAttribute(androidx.exifinterface.media.ExifInterface.TAG_ORIENTATION,androidx.exifinterface.media.ExifInterface.ORIENTATION_ROTATE_90.toString())
                saveAttributes()
            }
            val decoded=Images.read(context,android.net.Uri.fromFile(file))
            assertEquals(120,decoded.width);assertEquals(240,decoded.height)
            decoded.recycle()
        } finally {file.delete()}
    }
}
