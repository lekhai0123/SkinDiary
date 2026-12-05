package vn.datn.skindiary.domain

enum class GateResult { Passed, RejectedQuality, RejectedEnergy }
data class Prediction(val label: String, val score: Int)

/** Rejections cannot contain predictions, by construction. Demo labels only. */
sealed interface AnalysisResult {
    data class Accepted(val predictions: List<Prediction>) : AnalysisResult
    data class Rejected(val reason: GateResult) : AnalysisResult {
        init { require(reason != GateResult.Passed) }
    }
}

object DemoModelRunner {
    fun analyze(gate: GateResult): AnalysisResult = when (gate) {
        GateResult.Passed -> AnalysisResult.Accepted(listOf(
            Prediction("Khả năng A · nhãn mẫu", 46),
            Prediction("Khả năng B · nhãn mẫu", 28),
            Prediction("Khả năng C · nhãn mẫu", 16),
        ))
        else -> AnalysisResult.Rejected(gate)
    }
}

data class Consent(val storage: Boolean = false, val text: Boolean = false) {
    fun canSave(result: AnalysisResult?) = storage && result is AnalysisResult.Accepted
}
