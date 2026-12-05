package vn.datn.skindiary.model

import org.junit.Assert.*
import org.junit.Test

class PhotoScoresTest {
    private val labels=(0 until 31).map {"Class $it"}
    @Test fun stableSoftmaxRanksExactClassMapping() {
        val logits=FloatArray(31){1000f};logits[7]=1003f;logits[2]=1002f;logits[30]=1001f
        val result=PhotoScores.fromLogits(logits,labels,15)
        assertEquals(listOf(7,2,30),result.top.map {it.index})
        assertEquals("Class 7",result.top[0].label)
        assertTrue(result.top.all {it.score.isFinite()&&it.score in 0.0..1.0})
        assertFalse(result.outsideScope)
    }
    @Test fun positiveEnergyUsesResearchConvention() {
        val zero=PhotoScores.fromLogits(FloatArray(31),labels,1)
        assertEquals(kotlin.math.ln(31.0),zero.energy,1e-8)
        assertTrue(zero.outsideScope)
        val shifted=PhotoScores.fromLogits(FloatArray(31){2f},labels,1)
        assertFalse(shifted.outsideScope)
        assertEquals(zero.top[0].score,shifted.top[0].score,1e-8)
    }
    @Test(expected=IllegalArgumentException::class) fun rejectsWrongMapping() {PhotoScores.fromLogits(FloatArray(31),listOf("wrong"),1)}
}
