package vn.datn.skindiary

import android.content.Context
import android.content.SharedPreferences
import android.graphics.Bitmap
import android.net.Uri
import android.util.Base64
import androidx.activity.compose.setContent
import androidx.compose.ui.graphics.asAndroidBitmap
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.test.platform.app.InstrumentationRegistry
import kotlinx.coroutines.runBlocking
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.rules.ExternalResource
import org.junit.rules.RuleChain
import vn.datn.skindiary.data.*
import vn.datn.skindiary.media.Images
import vn.datn.skindiary.ui.*
import java.io.File
import java.io.InputStream
import java.net.InetAddress
import java.net.ServerSocket
import java.net.Socket
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicBoolean

/** Captures production composables on the physical phone, never a mockup.
 * All data transport is a disposable in-process loopback fixture. Original
 * preferences and existing PDFs are restored/preserved; no real journal writes.
 */
class ReportCaptureTest {
    private val ui=createAndroidComposeRule<MainActivity>()
    private val instrument get()=InstrumentationRegistry.getInstrumentation()
    private val context get()=instrument.targetContext
    private val running=AtomicBoolean(false)
    private lateinit var socket:ServerSocket
    private val pool=Executors.newCachedThreadPool()
    private lateinit var data:JSONObject
    private lateinit var scans:List<JournalScan>
    private val snapshots=linkedMapOf<String,Map<String,*>>()
    private var initialPdfIds=emptySet<String>()
    private val captured=mutableListOf<String>()
    private val environment=object:ExternalResource() {
        override fun before() {
            for(name in listOf("consent","backend_endpoint","journal-device","assistant","appearance"))
                snapshots[name]=context.getSharedPreferences(name,0).all.toMap()
            initialPdfIds=JournalPdfExports.list(context).map {it.id}.toSet()
            data=JSONObject(instrument.context.assets.open("report-capture-response.json").bufferedReader(Charsets.UTF_8).use {it.readText()})
            val jpeg=instrument.context.assets.open("report-photo-fixture.jpg").use {it.readBytes()}
            scans=listOf(
                JournalScan("report-capture-1","report-capture-region","Vùng quan sát minh họa","Tay trái","Mốc ảnh kiểm thử cho báo cáo; không phải hồ sơ bệnh nhân.",1796396400000L,jpeg),
                JournalScan("report-capture-2","report-capture-region","Vùng quan sát minh họa","Tay trái","Ảnh minh họa thao tác đối chiếu; không đánh giá tiến triển bệnh.",1796050800000L,jpeg)
            )
            socket=ServerSocket(0,8,InetAddress.getByName("127.0.0.1"));running.set(true)
            pool.submit {while(running.get())runCatching {val s=socket.accept();pool.submit {serve(s)}}}
            context.getSharedPreferences("backend_endpoint",0).edit().putString("origin_v2","http://127.0.0.1:${socket.localPort}").commit()
            context.getSharedPreferences("journal-device",0).edit().putString("token","09".repeat(32)).commit()
            context.getSharedPreferences("consent",0).edit().putBoolean("storage_server_v1",true).putBoolean("text",true).putBoolean("onboarded_server_v1",true).commit()
            context.getSharedPreferences("assistant",0).edit().putBoolean("report_preview",false).commit()
            context.getSharedPreferences("appearance",0).edit().putBoolean("reduced_motion",true).commit()
        }
        override fun after() {
            running.set(false);runCatching {socket.close()};pool.shutdownNow()
            for(pdf in JournalPdfExports.list(context))if(pdf.id !in initialPdfIds && pdf.title=="Nhật ký da — Vùng quan sát minh họa")JournalPdfExports.delete(context,pdf)
            for((name,values) in snapshots) {
                val p=context.getSharedPreferences(name,0);val editor=p.edit().clear()
                for((k,v) in values)when(v) {
                    is String->editor.putString(k,v);is Boolean->editor.putBoolean(k,v)
                    is Int->editor.putInt(k,v);is Long->editor.putLong(k,v);is Float->editor.putFloat(k,v)
                    is Set<*>->editor.putStringSet(k,v.filterIsInstance<String>().toSet())
                }
                assertTrue(editor.commit());assertEquals("Preferences restored: $name",values,p.all)
            }
            val manifest=JSONObject().put("device",android.os.Build.MODEL).put("capture","Compose application windows only; external overlays excluded").put("transport","disposable loopback fixtures; saved answer replay; no live backend or LLM").put("preferences_restored",true).put("screenshots",JSONArray(captured))
            File(directory(),"capture-manifest.json").writeText(manifest.toString(2))
        }
    }
    @get:Rule val rules:RuleChain=RuleChain.outerRule(environment).around(ui)
    private fun directory()=File(context.getExternalFilesDir(null),"report-capture-20261204").apply {mkdirs()}
    private fun readLine(input:InputStream):String {
        val bytes=ArrayList<Byte>();while(true){val b=input.read();if(b<0||b==10)break;if(b!=13)bytes.add(b.toByte())}
        return bytes.toByteArray().toString(Charsets.US_ASCII)
    }
    private fun serve(s:Socket) {s.use {connection->runCatching {
        connection.soTimeout=5000
        val input=connection.getInputStream();val first=readLine(input);val path=first.split(' ').getOrNull(1).orEmpty()
        var length=0
        while(true){val line=readLine(input);if(line.isEmpty())break;if(line.startsWith("Content-Length:",true))length=line.substringAfter(':').trim().toInt()}
        val body=ByteArray(length);var pos=0;while(pos<length){val count=input.read(body,pos,length-pos);if(count<0)break;pos+=count}
        val response=when {
            path=="/api/journal" -> JSONObject().put("items",JSONArray(scans.map {scan->
                val value=JSONObject().put("version",1).put("lesionId",scan.lesionId).put("name",scan.name).put("site",scan.site).put("note",scan.note).put("capturedAt",scan.capturedAt).put("jpeg",Base64.encodeToString(scan.jpeg,Base64.NO_WRAP))
                JSONObject().put("id",scan.id).put("payload",Base64.encodeToString(HealthCipher().encrypt(value.toString().toByteArray(Charsets.UTF_8)),Base64.NO_WRAP))
            })).toString()
            path=="/api/health" -> "{\"kb_ready\":true,\"status\":\"ok\"}"
            path=="/api/report/status" -> "{\"available\":false,\"ready\":false}"
            path=="/api/library" -> data.getJSONObject("library").toString()
            path.startsWith("/api/library/") -> "{\"total_chunks\":0,\"chunks\":[]}"
            path=="/api/chat" -> {assertEquals(data.getString("question"),JSONObject(body.toString(Charsets.UTF_8)).getString("question"));data.getJSONObject("response").toString()}
            else -> "{}"
        }.toByteArray(Charsets.UTF_8)
        connection.getOutputStream().apply {write("HTTP/1.1 200 OK\r\nContent-Type: application/json; charset=utf-8\r\nContent-Length: ${response.size}\r\nConnection: close\r\n\r\n".toByteArray(Charsets.US_ASCII));write(response);flush()}
    }}}
    private fun shot(name:String,dialog:Boolean=false) {
        ui.mainClock.advanceTimeBy(500)
        ui.waitForIdle()
        val target=if(dialog)ui.onAllNodes(isDialog()).onLast() else ui.onAllNodes(isRoot()).onLast()
        val bitmap=target.captureToImage().asAndroidBitmap()
        File(directory(),"$name.png").outputStream().use {bitmap.compress(Bitmap.CompressFormat.PNG,100,it)}
        captured.add(name)
    }
    @Test fun captureCurrentPhoneScreens():Unit=runBlocking {
        ui.waitUntil(20000){ui.onAllNodesWithText("Vùng quan sát minh họa").fetchSemanticsNodes().isNotEmpty()}
        shot("01-home")
        ui.onNodeWithText("Theo dõi").performClick();ui.waitForIdle();shot("02-tracking")
        val list=ui.onNodeWithTag("journal-list")
        list.performScrollToNode(hasTestTag("pick-report-capture-1"));ui.onNodeWithTag("pick-report-capture-1").performClick()
        list.performScrollToNode(hasTestTag("pick-report-capture-2"));ui.onNodeWithTag("pick-report-capture-2").performClick()
        ui.onNodeWithText("So sánh").performClick();shot("03-compare",true)
        ui.onNodeWithTag("photo-zoom").performSemanticsAction(androidx.compose.ui.semantics.SemanticsActions.SetProgress){it(1.5f)}
        shot("04-compare-zoom",true)
        ui.onNodeWithContentDescription("Đóng xem ảnh").performClick()
        list.performScrollToNode(hasText("Xuất nhật ký vùng này · PDF"));ui.onNodeWithText("Xuất nhật ký vùng này · PDF").performClick()
        shot("05-export-confirm",true)
        ui.onNodeWithText("Tạo và mở PDF").performClick()
        ui.waitUntil(20000){ui.onAllNodesWithContentDescription("Trang 1 của",substring=true).fetchSemanticsNodes().isNotEmpty()}
        ui.waitForIdle();shot("06-pdf-reader")
        // Re-enter the real application composable, preserving the generated PDF shelf.
        ui.runOnUiThread {ui.activity.setContent {DiaryTheme {DiaryApp()}}};ui.waitForIdle()
        ui.onNodeWithText("Theo dõi").performClick()
        ui.onNodeWithTag("journal-list").performScrollToNode(hasText("Mở kệ PDF đã xuất"));ui.onNodeWithText("Mở kệ PDF đã xuất").performClick();shot("07-pdf-shelf")
        ui.runOnUiThread {ui.activity.setContent {DiaryTheme {DiaryApp()}}};ui.waitForIdle()
        ui.onNodeWithText("Thư viện").performClick()
        ui.waitUntil(10000){ui.onAllNodesWithText("Hướng dẫn chẩn đoán và điều trị",substring=true).fetchSemanticsNodes().isNotEmpty()};shot("08-library")
        ui.onNodeWithText("Hỏi đáp").performClick()
        ui.onNodeWithText("Câu hỏi của bạn").performTextInput(data.getString("question"))
        ui.runOnUiThread {(ui.activity.getSystemService(Context.INPUT_METHOD_SERVICE) as android.view.inputmethod.InputMethodManager).hideSoftInputFromWindow(ui.activity.window.decorView.windowToken,0)}
        ui.onNodeWithContentDescription("Gửi câu hỏi").performClick()
        ui.waitUntil(10000){ui.onAllNodesWithText("TRẢ LỜI CÓ NGUỒN").fetchSemanticsNodes().isNotEmpty()};shot("09-chat")
        ui.onAllNodesWithContentDescription("Xem chi tiết nguồn").onFirst().performClick();shot("10-chat-source")
        val photo=File(context.cacheDir,"report-capture-photo.jpg")
        instrument.context.assets.open("report-photo-fixture.jpg").use {i->photo.outputStream().use {i.copyTo(it)}}
        val bitmap=Images.read(context,Uri.fromFile(photo))
        ui.runOnUiThread {ui.activity.setContent {DiaryTheme {DiaryPage {
            LocalPhoto(bitmap,"Ảnh kiểm thử từ dữ liệu test_clean")
            PhotoPredictionView(bitmap,{})
        }}}}
        ui.onNodeWithTag("analyze-photo").performScrollTo().performClick()
        ui.waitUntil(30000){ui.onAllNodesWithText("Actinic keratosis").fetchSemanticsNodes().isNotEmpty()}
        ui.onNodeWithText("Actinic keratosis").performScrollTo();shot("11-photo-prediction")
        ui.runOnUiThread {ui.activity.setContent {DiaryTheme {ObservationDialog(scans,scans[0].lesionId,{}, {_,_,_,_->})}}}
        ui.onNodeWithText("Ghi chú (không bắt buộc)").performTextInput("Ghi nhận minh họa chức năng nhật ký.")
        shot("12-observation-form",true)
        photo.delete()
        assertEquals(12,captured.size)
    }
}
