package vn.datn.skindiary.data

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.security.KeyStore
import java.util.UUID
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

class HealthCipher(private val alias: String="skin-diary-health-v1") {
    private fun key(): SecretKey {
        val store=KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        (store.getKey(alias,null) as? SecretKey)?.let { return it }
        return KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES,"AndroidKeyStore").apply {
            init(KeyGenParameterSpec.Builder(alias,KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM).setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).build())
        }.generateKey()
    }
    fun encrypt(bytes: ByteArray): ByteArray = Cipher.getInstance("AES/GCM/NoPadding").run {
        init(Cipher.ENCRYPT_MODE,key()); byteArrayOf(iv.size.toByte()) + iv + doFinal(bytes)
    }
    fun decrypt(bytes: ByteArray): ByteArray {
        require(bytes.isNotEmpty()) { "Dữ liệu mã hóa không hợp lệ" }
        val size=bytes[0].toInt() and 255
        require(size==12 && bytes.size>size+17) { "Dữ liệu mã hóa không hợp lệ" }
        return Cipher.getInstance("AES/GCM/NoPadding").run {
            init(Cipher.DECRYPT_MODE,key(),GCMParameterSpec(128,bytes.copyOfRange(1,1+size)))
            doFinal(bytes.copyOfRange(1+size,bytes.size))
        }
    }
}

data class JournalScan(val id:String,val lesionId:String,val name:String,val site:String,val note:String,val capturedAt:Long,val jpeg:ByteArray) {
    fun bitmap(): Bitmap? = BitmapFactory.decodeByteArray(jpeg,0,jpeg.size)
}

class JournalRepository(context:Context, identityName:String="journal-device", alias:String="skin-diary-health-v1", private val backendOrigin:()->String={"http://127.0.0.1:8765"}, private val backendToken:()->String?={null}) {
    private val app=context.applicationContext
    private val cipher=HealthCipher(alias)
    private val consent=app.getSharedPreferences("consent",Context.MODE_PRIVATE)
    private val identity=app.getSharedPreferences(identityName,Context.MODE_PRIVATE)
    private fun token():String {
        identity.getString("token",null)?.let {return it}
        val bytes=ByteArray(32).apply {java.security.SecureRandom().nextBytes(this)}
        val value=bytes.joinToString("") {"%02x".format(it)}
        check(identity.edit().putString("token",value).commit())
        return value
    }
    private fun exchange(method:String,path:String="",body:String?=null):JSONObject {
        val connection=java.net.URL(backendOrigin().trimEnd('/')+"/api/journal$path").openConnection() as java.net.HttpURLConnection
        try {
            connection.requestMethod=method;connection.connectTimeout=5000;connection.readTimeout=30000
            connection.setRequestProperty("Authorization","Bearer "+token())
            backendToken()?.let {connection.setRequestProperty("X-DATN-Tunnel-Token",it)}
            if(body!=null) {
                connection.doOutput=true;connection.setRequestProperty("Content-Type","application/json; charset=utf-8")
                connection.outputStream.use {it.write(body.toByteArray(Charsets.UTF_8))}
            }
            check(connection.responseCode in 200..299) {"Không truy cập được nhật ký máy chủ (${connection.responseCode})"}
            return JSONObject(connection.inputStream.bufferedReader(Charsets.UTF_8).use {it.readText()})
        } finally {connection.disconnect()}
    }
    fun storageConsent()=consent.getBoolean("storage_server_v1",false)
    fun textConsent()=consent.getBoolean("text",false)
    fun onboardingDone()=consent.getBoolean("onboarded_server_v1",false)
    fun setConsent(storage:Boolean,text:Boolean) { check(consent.edit().putBoolean("storage_server_v1",storage).putBoolean("text",text).commit()) }
    fun finishOnboarding() { consent.edit().putBoolean("onboarded_server_v1",true).apply() }
    suspend fun load():List<JournalScan> = withContext(Dispatchers.IO) {
        if(identity.getString("token",null)==null) return@withContext emptyList()
        val rows=exchange("GET").getJSONArray("items")
        (0 until rows.length()).map { index ->
            val row=rows.getJSONObject(index)
            val value=JSONObject(String(cipher.decrypt(Base64.decode(row.getString("payload"),Base64.NO_WRAP)),Charsets.UTF_8))
            require(value.getInt("version")==1)
            JournalScan(row.getString("id"),value.getString("lesionId"),value.getString("name"),value.getString("site"),value.getString("note"),value.getLong("capturedAt"),Base64.decode(value.getString("jpeg"),Base64.NO_WRAP))
        }.sortedByDescending { it.capturedAt }
    }
    suspend fun save(bitmap:Bitmap,name:String,site:String,note:String,lesionId:String?=null):String=withContext(Dispatchers.IO) {
        check(storageConsent()) { "Chưa có đồng ý lưu dữ liệu" }
        require(name.trim().isNotEmpty() && name.length<=100 && note.length<=2000)
        val image=ByteArrayOutputStream().use { stream -> check(bitmap.compress(Bitmap.CompressFormat.JPEG,90,stream)); stream.toByteArray() }
        val lesion=lesionId?:UUID.randomUUID().toString()
        val data=JSONObject().put("version",1).put("lesionId",lesion).put("name",name.trim()).put("site",site).put("note",note.trim()).put("capturedAt",System.currentTimeMillis()).put("jpeg",Base64.encodeToString(image,Base64.NO_WRAP)).toString().toByteArray()
        val row=JSONObject().put("id",UUID.randomUUID().toString()).put("payload",Base64.encodeToString(cipher.encrypt(data),Base64.NO_WRAP))
        // Recheck after encoding in case consent was revoked while work was running.
        check(storageConsent()) { "Đồng ý lưu đã được thu hồi" }
        exchange("POST",body=row.toString())
        lesion
    }
    suspend fun deleteLesion(id:String)=withContext(Dispatchers.IO) {
        val scanIds=load().filter { it.lesionId==id }.map { it.id }
        exchange("POST","/delete",JSONObject().put("ids",org.json.JSONArray(scanIds)).toString())
    }
    suspend fun clear()=withContext(Dispatchers.IO) {if(identity.getString("token",null)!=null)exchange("DELETE");Unit}
    fun close()=Unit
}
