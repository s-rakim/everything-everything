package io.github.srakim.voicetype

import android.content.Context
import android.content.Intent
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.speech.RecognitionListener
import android.speech.RecognizerIntent
import android.speech.SpeechRecognizer

/**
 * Keeps the phone's own speech recogniser listening until told to stop. Uses the
 * on-device recogniser where the phone has one (Android 12+), asks for offline
 * recognition everywhere else, and quietly restarts after each pause in speech.
 * Must be used from the main thread.
 */
class Listener(private val context: Context, private val events: Events) : RecognitionListener {

    interface Events {
        fun onLevel(level: Float)
        fun onPartial(text: String)
        fun onFinal(text: String)
        fun onTrouble(message: String)
    }

    private val main = Handler(Looper.getMainLooper())
    private var recognizer: SpeechRecognizer? = null
    private var language = ""
    private var onDevice = false
    private var active = false
    private var softErrors = 0
    private var lastLevel = 0L
    private var downloadAsked = false

    val isOnDevice: Boolean get() = onDevice

    fun start(lang: String) {
        language = lang
        active = true
        softErrors = 0
        if (recognizer == null) create()
        listen()
    }

    /** Stops the microphone. Whatever was said last still arrives through onFinal. */
    fun stop() {
        active = false
        main.removeCallbacksAndMessages(null)
        runCatching { recognizer?.stopListening() }
        events.onLevel(0f)
    }

    fun destroy() {
        active = false
        main.removeCallbacksAndMessages(null)
        runCatching { recognizer?.destroy() }
        recognizer = null
    }

    private fun create() {
        runCatching { recognizer?.destroy() }
        onDevice = Build.VERSION.SDK_INT >= 31 && SpeechRecognizer.isOnDeviceRecognitionAvailable(context)
        recognizer = if (onDevice) {
            SpeechRecognizer.createOnDeviceSpeechRecognizer(context)
        } else {
            SpeechRecognizer.createSpeechRecognizer(context)
        }
        recognizer?.setRecognitionListener(this)
    }

    private fun intent(): Intent = Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH).apply {
        putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
        putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, true)
        putExtra(RecognizerIntent.EXTRA_PREFER_OFFLINE, true)
        putExtra(RecognizerIntent.EXTRA_MAX_RESULTS, 1)
        putExtra(RecognizerIntent.EXTRA_CALLING_PACKAGE, context.packageName)
        if (language.isNotEmpty()) putExtra(RecognizerIntent.EXTRA_LANGUAGE, language)
        putExtra(RecognizerIntent.EXTRA_SPEECH_INPUT_COMPLETE_SILENCE_LENGTH_MILLIS, 1500L)
        putExtra(RecognizerIntent.EXTRA_SPEECH_INPUT_POSSIBLY_COMPLETE_SILENCE_LENGTH_MILLIS, 1200L)
        if (Build.VERSION.SDK_INT >= 33) {
            // one long session that hands back each sentence as you finish it
            putExtra(RecognizerIntent.EXTRA_SEGMENTED_SESSION, RecognizerIntent.EXTRA_SPEECH_INPUT_MINIMUM_LENGTH_MILLIS)
            putExtra(RecognizerIntent.EXTRA_SPEECH_INPUT_MINIMUM_LENGTH_MILLIS, 30 * 60_000L)
            putExtra(RecognizerIntent.EXTRA_ENABLE_FORMATTING, RecognizerIntent.FORMATTING_OPTIMIZE_QUALITY)
        }
    }

    private fun listen() {
        if (!active) return
        val r = recognizer ?: return
        runCatching { r.startListening(intent()) }.onFailure { later(400) }
    }

    private fun later(ms: Long, fresh: Boolean = false) {
        if (!active) return
        main.postDelayed({
            if (fresh) create()
            listen()
        }, ms)
    }

    private fun first(results: Bundle?): String =
        results?.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)?.firstOrNull()?.trim().orEmpty()

    // ---- RecognitionListener ------------------------------------------------------------------

    override fun onReadyForSpeech(params: Bundle?) {}

    override fun onBeginningOfSpeech() {
        softErrors = 0
    }

    override fun onRmsChanged(rmsdB: Float) {
        val now = System.currentTimeMillis()
        if (now - lastLevel < 40) return
        lastLevel = now
        events.onLevel(((rmsdB + 2f) / 12f).coerceIn(0f, 1f))
    }

    override fun onBufferReceived(buffer: ByteArray?) {}

    override fun onEndOfSpeech() {}

    override fun onPartialResults(partialResults: Bundle?) {
        val text = first(partialResults)
        if (text.isNotEmpty()) events.onPartial(text)
    }

    override fun onResults(results: Bundle?) {
        softErrors = 0
        val text = first(results)
        if (text.isNotEmpty()) events.onFinal(text)
        later(60)
    }

    override fun onSegmentResults(segmentResults: Bundle) {
        softErrors = 0
        val text = first(segmentResults)
        if (text.isNotEmpty()) events.onFinal(text)
    }

    override fun onEndOfSegmentedSession() {
        later(60)
    }

    override fun onEvent(eventType: Int, params: Bundle?) {}

    override fun onError(error: Int) {
        if (!active) return
        when (error) {
            SpeechRecognizer.ERROR_NO_MATCH, SpeechRecognizer.ERROR_SPEECH_TIMEOUT -> later(60) // silence
            SpeechRecognizer.ERROR_INSUFFICIENT_PERMISSIONS ->
                fail("VoiceType needs the microphone. Open VoiceType and allow it.")
            SpeechRecognizer.ERROR_NETWORK, SpeechRecognizer.ERROR_NETWORK_TIMEOUT, SpeechRecognizer.ERROR_SERVER ->
                fail(
                    "Your phone's speech recogniser wants the internet for this. Get the offline speech pack " +
                        "for your language (VoiceType › Offline speech), then try again.",
                )
            SpeechRecognizer.ERROR_LANGUAGE_NOT_SUPPORTED ->
                fail("Your phone can't recognise this language offline. Pick another one in VoiceType's settings.")
            SpeechRecognizer.ERROR_LANGUAGE_UNAVAILABLE -> {
                askForDownload()
                fail("The offline speech pack for this language isn't on the phone yet. Download it, then try again.")
            }
            SpeechRecognizer.ERROR_SERVER_DISCONNECTED -> soft(300, fresh = true)
            SpeechRecognizer.ERROR_RECOGNIZER_BUSY -> soft(500, fresh = softErrors > 2)
            SpeechRecognizer.ERROR_TOO_MANY_REQUESTS -> soft(1500)
            SpeechRecognizer.ERROR_AUDIO -> soft(1000, fresh = true)
            else -> soft(250, fresh = softErrors > 3)
        }
    }

    private fun soft(ms: Long, fresh: Boolean = false) {
        softErrors += 1
        if (softErrors > 8) {
            fail("Speech recognition keeps stopping. Another app may be using the microphone.")
            return
        }
        later(ms, fresh)
    }

    private fun fail(message: String) {
        active = false
        events.onLevel(0f)
        events.onTrouble(message)
    }

    private fun askForDownload() {
        if (downloadAsked || Build.VERSION.SDK_INT < 33 || !onDevice) return
        downloadAsked = true
        runCatching { recognizer?.triggerModelDownload(intent()) }
    }
}
