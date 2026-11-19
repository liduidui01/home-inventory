package app.homeinventory

import org.junit.Assert.assertArrayEquals
import org.junit.Test

class HouseholdDictationTest {
    @Test fun raisesQuietSamplesWithoutTouchingTheUnusedBuffer() {
        val samples = shortArrayOf(-400, 200, 1, 12000)
        boostQuietSpeech(samples, 3)
        assertArrayEquals(shortArrayOf(-3000, 1500, 8, 12000), samples)
    }

    @Test fun capsGainAndLeavesNoiseAndNormalSpeechUnchanged() {
        val veryQuiet = shortArrayOf(32, -16)
        boostQuietSpeech(veryQuiet, veryQuiet.size)
        assertArrayEquals(shortArrayOf(256, -128), veryQuiet)

        for (samples in arrayOf(shortArrayOf(0, -31, 10), shortArrayOf(1, 1800, Short.MIN_VALUE))) {
            val original = samples.copyOf()
            boostQuietSpeech(samples, samples.size)
            assertArrayEquals(original, samples)
        }
    }
}
