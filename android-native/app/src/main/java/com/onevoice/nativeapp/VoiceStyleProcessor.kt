package com.onevoice.nativeapp

import kotlin.math.ceil
import kotlin.math.min

/**
 * Lightweight native-device styling for the Santa Claus narration preset.
 *
 * The Kokoro source voice remains an English male (am_fenrir). We lower
 * its perceived pitch, slightly warm the timbre, and compensate some of
 * the slower playback by raising TTS synthesis rate beforehand.
 *
 * This is not a cloned voice, a separate pretrained actor, or a voice model.
 * Sample text (including "Ho, ho, ho!") is read faithfully as written.
 */
object VoiceStyleProcessor {
    fun process(samples: FloatArray, pitchRatio: Float): FloatArray {
        if (samples.isEmpty() || pitchRatio == 1.0f) return samples
        require(pitchRatio in 0.75f..1.0f) { "Unsupported pitch ratio" }
        val outputSize = ceil(samples.size.toDouble() / pitchRatio.toDouble())
            .toInt().coerceAtMost(samples.size * 2)
        val result = FloatArray(outputSize)
        val last = samples.lastIndex
        var smoothed = 0f
        for (i in 0 until outputSize) {
            val pos = (i * pitchRatio).coerceAtMost(last.toFloat())
            val left = pos.toInt()
            val fraction = pos - left
            val right = min(left + 1, last)
            // Interpolation avoids rough nearest-neighbor digital artifacts.
            val original = samples[left] * (1.0f - fraction) + samples[right] * fraction
            // Small low-frequency mix lends warmth without hiding consonants.
            smoothed += 0.20f * (original - smoothed)
            result[i] = (0.84f * original + 0.16f * smoothed).coerceIn(-1f, 1f)
        }
        return result
    }

    fun synthesisSpeed(requestedSpeed: Float, voice: Narrator): Float =
        (requestedSpeed * voice.synthesisSpeedMultiplier).coerceIn(0.70f, 1.50f)
}
