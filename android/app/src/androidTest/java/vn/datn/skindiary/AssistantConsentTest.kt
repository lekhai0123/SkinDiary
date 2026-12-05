package vn.datn.skindiary

import androidx.test.ext.junit.runners.AndroidJUnit4
import kotlinx.coroutines.runBlocking
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import vn.datn.skindiary.data.AssistantClient

@RunWith(AndroidJUnit4::class)
class AssistantConsentTest {
    @Test fun phoneGetsPublishedAnswerWithRealCitations()=runBlocking {
        org.junit.Assume.assumeTrue(androidx.test.platform.app.InstrumentationRegistry.getArguments().getString("localBackend")=="true")
        val client=AssistantClient({true})
        assertTrue(client.reportStatus().getBoolean("ready"))
        val response=client.ask("Bệnh vảy nến có những biểu hiện nào?")
        assertTrue(response.status in listOf("answered","fallback"))
        assertTrue(response.sources.isNotEmpty())
        assertTrue(response.sources.any {it.contains("tr.")})
        assertTrue(response.footer.contains("bác sĩ"))
    }
    @Test fun phoneReachesLocalBackendWhenIntegrationIsEnabled()=runBlocking {
        // Optional real-network test: adb reverse and -Pandroid.testInstrumentationRunnerArguments.localBackend=true.
        org.junit.Assume.assumeTrue(androidx.test.platform.app.InstrumentationRegistry.getArguments().getString("localBackend")=="true")
        val response=AssistantClient({true}).health()
        assertEquals("ok",response.getString("status"))
        assertEquals("gemma-4-e2b-it",response.getString("model"))
    }
    @Test fun noConnectionWithoutConsent()=runBlocking {
        var connections=0
        val client=AssistantClient({false}) { _,_ -> connections++; "{}" }
        assertTrue(runCatching {client.health()}.isFailure)
        assertTrue(runCatching {client.ask("fixture")}.isFailure)
        assertEquals(0,connections)
    }
    @Test fun onlyQuestionIsSentAndRevocationSuppressesResponse()=runBlocking {
        var allowed=true
        val client=AssistantClient({allowed}) {path,body ->
            assertEquals("/api/chat",path)
            val request=org.json.JSONObject(body!!)
            assertEquals(setOf("question"),request.keys().asSequence().toSet())
            allowed=false
            """{"status":"refused","answer":"fixture","footer":"fixture","citations":[]}"""
        }
        assertTrue(runCatching {client.ask("fixture")}.isFailure)
    }
    @Test fun retrievalServiceFailureRemainsDistinctFromMedicalRefusal()=runBlocking {
        val client=AssistantClient({true}) {path,body ->
            assertEquals("/api/chat",path)
            assertEquals("fixture",org.json.JSONObject(body!!).getString("question"))
            """{"status":"unavailable","answer":"Chưa truy xuất được nguồn đã kiểm duyệt lúc này.","footer":"fixture","citations":[],"kb_version":"fixture"}"""
        }
        val response=client.ask("fixture")
        assertEquals("unavailable",response.status)
        assertTrue(response.answer.contains("Chưa truy xuất được nguồn"))
        assertTrue(response.sources.isEmpty())
    }
}
