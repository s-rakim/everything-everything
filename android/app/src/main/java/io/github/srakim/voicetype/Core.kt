package io.github.srakim.voicetype

/** The Rust text engine (android/core). Both calls take and return JSON. */
object Core {
    init {
        System.loadLibrary("voicetype_core")
    }

    /** What to do with one heard phrase, given the text box it's going into. */
    @JvmStatic
    external fun process(request: String): String

    /** The voice command list for the app's help section. */
    @JvmStatic
    external fun commands(): String
}
