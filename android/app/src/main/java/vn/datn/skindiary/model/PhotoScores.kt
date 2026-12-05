package vn.datn.skindiary.model

import kotlin.math.exp
import kotlin.math.ln

data class ClassScore(val index:Int,val label:String,val score:Double)
data class PhotoPrediction(val top:List<ClassScore>,val energy:Double,val outsideScope:Boolean,val elapsedMs:Long)

object PhotoScores {
    // analyze_b.py: positive energy, T=1, retains 95% of test_clean. Experimental, not independent calibration.
    const val EXPERIMENTAL_ENERGY_THRESHOLD=4.24598772
    fun fromLogits(logits:FloatArray,labels:List<String>,elapsedMs:Long):PhotoPrediction {
        require(logits.size==31 && labels.size==31 && logits.all {it.isFinite()})
        val maximum=logits.max().toDouble()
        val exps=logits.map {exp(it.toDouble()-maximum)};val total=exps.sum()
        val energy=maximum+ln(total)
        val top=logits.indices.sortedByDescending {logits[it]}.take(3).map {ClassScore(it,labels[it],exps[it]/total)}
        return PhotoPrediction(top,energy,energy<EXPERIMENTAL_ENERGY_THRESHOLD,elapsedMs)
    }
}
