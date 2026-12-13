package io.github.srakim.voicetype

/** Tag for the few lines VoiceType writes to the system log. They say what happened, never what you said. */
internal const val LOG_TAG = "VoiceType"

/** The Rust text engine (android/core). Both calls take and return JSON. */
object Core {
    init {
        System.loadLibrary("voicetype_core")
    }

    /** What to do with one heard phrase, given the text box it's going into. */
    @JvmStatic
    external fun process(request: String): String

    /** "VoiceType, call Mom": {"op": "parse" | "answer" | "match", ...}. See core/src/assistant.rs. */
    @JvmStatic
    external fun assistant(request: String): String

    /** The voice command list for the app's help section. */
    @JvmStatic
    external fun commands(): String
}
