package vn.datn.skindiary.domain

import org.junit.Assert.*
import org.junit.Test

class ScreeningTest {
    @Test fun rejectedGatesNeverProduceAcceptedResults() {
        listOf(GateResult.RejectedQuality, GateResult.RejectedEnergy).forEach {
            val result = DemoModelRunner.analyze(it)
            assertTrue(result is AnalysisResult.Rejected)
            assertEquals(it, (result as AnalysisResult.Rejected).reason)
        }
    }
    @Test fun storageConsentIsRequiredRegardlessOfTextConsent() {
        val result = DemoModelRunner.analyze(GateResult.Passed)
        assertFalse(Consent(text = true).canSave(result))
        assertTrue(Consent(storage = true).canSave(result))
        assertFalse(Consent(storage = true).canSave(DemoModelRunner.analyze(GateResult.RejectedEnergy)))
    }
}
