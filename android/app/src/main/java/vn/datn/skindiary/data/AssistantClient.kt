package vn.datn.skindiary.data

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL

data class AssistantReply(val status:String,val answer:String,val footer:String,val sources:List<String>)
data class KnowledgeCard(val id:String,val title:String,val sourceUrl:String,val publisher:String?,val publicationYear:String?,val chunkCount:Int,val pages:List<Int>)
data class LibraryContentPage(val totalChunks:Int,val chunks:List<String>)

/** Consent is checked before opening a connection and before publishing its result. */
class AssistantClient(private val consent:()->Boolean, private val exchange:(String,String?)->String=::localExchange) {
    suspend fun catalogue():List<KnowledgeCard> = withContext(Dispatchers.IO) {
        check(consent())
        val items=JSONObject(exchange("/api/library",null)).getJSONArray("items")
        check(consent())
        (0 until items.length()).map {items.getJSONObject(it).let { c ->
            val publisher=c.optString("publisher").takeIf {it.isNotBlank()&&!it.equals("null",true)}
            val year=if(c.has("publication_year")&&!c.isNull("publication_year"))c.get("publication_year").toString() else null
            val pages=c.optJSONArray("pages")?.let {a->(0 until a.length()).map {i->a.getInt(i)}}.orEmpty()
            KnowledgeCard(c.getString("document_id"),c.getString("title"),c.getString("source_url"),publisher,year,c.getInt("chunk_count"),pages)
        }}
    }
    suspend fun libraryDocument(id:String,offset:Int=0):LibraryContentPage = withContext(Dispatchers.IO) {
        check(consent())
        require(offset>=0)
        val chunks=JSONObject(exchange("/api/library/"+java.net.URLEncoder.encode(id,"UTF-8").replace("+","%20")+"?offset="+offset+"&limit=30",null))
        check(consent())
        val items=chunks.getJSONArray("chunks")
        LibraryContentPage(chunks.getInt("total_chunks"),(0 until items.length()).map {index->items.getJSONObject(index).let {c->c.getString("text")+"\n\nNguồn: "+sourceDetails(c)}})
    }
    suspend fun health():JSONObject=withContext(Dispatchers.IO) {
        check(consent()) { "Cần đồng ý gửi văn bản trong Cài đặt." }
        val response=JSONObject(exchange("/api/health",null))
        check(consent()) { "Đồng ý đã được thu hồi." }
        response
    }
    suspend fun reportStatus():JSONObject=withContext(Dispatchers.IO) {
        check(consent());val response=JSONObject(exchange("/api/report/status",null));check(consent());response
    }
    suspend fun ask(question:String,preview:Boolean=false):AssistantReply=withContext(Dispatchers.IO) {
        check(consent()) { "Cần đồng ý gửi văn bản trong Cài đặt." }
        require(question.isNotBlank() && question.length<=1600)
        val payload=JSONObject().put("question",question.trim())
        if(preview)payload.put("preview_consent",true)
        val response=JSONObject(exchange(if(preview)"/api/report/chat" else "/api/chat",payload.toString()))
        check(consent()) { "Đồng ý đã được thu hồi." }
        val citations=response.getJSONArray("citations")
        AssistantReply(response.getString("status"),response.getString("answer"),response.getString("footer"),
            (0 until citations.length()).map { index -> citations.getJSONObject(index).let { c -> "[${index+1}] "+sourceDetails(c) } })
    }
}

private fun sourceDetails(source:JSONObject):String {
    fun optional(name:String):String? = if(source.has(name) && !source.isNull(name)) source.optString(name).takeIf {it.isNotBlank()} else null
    val metadata=mutableListOf<String>()
    optional("publisher")?.let { metadata.add(it) }
    optional("publication_year")?.let { metadata.add(it) }
    optional("document_version")?.let { metadata.add("Phiên bản $it") }
    source.optJSONArray("pages")?.let { pages ->
        if(pages.length()>0) metadata.add("tr. "+(0 until pages.length()).joinToString(", ") {pages.getInt(it).toString()})
    }
    return listOfNotNull(optional("title"),metadata.joinToString(" · ").takeIf {it.isNotBlank()},optional("quote")?.let {"Đoạn bằng chứng: $it"},optional("url") ?: optional("source_url")).joinToString("\n")
}

private fun localExchange(path:String,body:String?):String =
    java.net.URL("http://127.0.0.1:8765$path").openConnection().let { connection ->
        val http = connection as HttpURLConnection
        try {
            // Backend chat can use up to 100s retrieval + 80s generation.
            http.connectTimeout=5000; http.readTimeout=190000
            http.setRequestProperty("Accept","application/json")
            if(body!=null) {
                http.requestMethod="POST";http.doOutput=true
                http.setRequestProperty("Content-Type","application/json; charset=utf-8")
                http.outputStream.use { it.write(body.toByteArray(Charsets.UTF_8)) }
            }
            check(http.responseCode in 200..299) { "Máy chủ từ chối yêu cầu (${http.responseCode})." }
            http.inputStream.bufferedReader(Charsets.UTF_8).use { it.readText() }
        } finally { http.disconnect() }
    }
