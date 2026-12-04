package com.onevoice.nativeapp

data class Narrator(
    val label: String,
    val code: String,
    val speakerId: Int,
    // 1.0 leaves the original voice unchanged. Values below 1.0 deepen pitch.
    val pitchRatio: Float = 1.0f,
    val synthesisSpeedMultiplier: Float = 1.0f
)

object VoiceCatalog {
    // Kokoro 1.0 speaker IDs. Santa is a NEW STYLE PRESET based on the
    // existing am_fenrir English male speaker, not an invented model voice.
    val voices = listOf(
        Narrator("Heart — US female", "af_heart", 3),
        Narrator("Bella — US female", "af_bella", 2),
        Narrator("Michael — US male", "am_michael", 16),
        Narrator("Fenrir — US male", "am_fenrir", 14),
        Narrator("Emma — British female", "bf_emma", 21),
        Narrator("George — British male", "bm_george", 26),
        Narrator("🎅 Santa Claus — warm, deep male", "santa_claus", 14,
            pitchRatio = 0.88f, synthesisSpeedMultiplier = 1.10f)
    )

    const val SANTA_CODE = "santa_claus"
    fun isSanta(narrator: Narrator): Boolean = narrator.code == SANTA_CODE
}
