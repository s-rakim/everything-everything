package io.github.srakim.voicetype

import android.content.Context
import android.media.AudioAttributes
import android.os.Handler
import android.os.Looper
import android.speech.tts.TextToSpeech
import android.speech.tts.UtteranceProgressListener
import java.util.Locale

/**
 * Reads VoiceType's replies aloud with the phone's own text-to-speech voice, so you can
 * follow along without looking. The microphone is held while it talks, so VoiceType
 * doesn't hear itself. With "Speak replies" off, replies only show on the bubble.
 */
object Speaker {
    private val main = Handler(Looper.getMainLooper())
    private var tts: TextToSpeech? = null
    private var ready = false
    private var failed = false
    private val waiting = mutableListOf<Pair<String, (() -> Unit)?>>()
    private val after = HashMap<String, () -> Unit>()
    private var next = 0

    fun say(context: Context, text: String, then: (() -> Unit)? = null) {
        val prefs = Prefs(context)
        if (!prefs.speak || failed) {
            then?.let { main.post(it) }
            return
        }
        if (tts == null) {
            start(context, prefs)
            // a phone with no working voice: carry on silently rather than wait forever
            main.postDelayed({ if (!ready) giveUp() }, 5000)
        }
        if (!ready) {
            waiting += text to then
            return
        }
        speakNow(text, then)
    }

    fun stop() {
        runCatching { tts?.stop() }
        val pending = after.values.toList()
        after.clear()
        pending.forEach { main.post(it) }
        Dictation.hold(false)
    }

    private fun giveUp() {
        failed = true
        runCatching { tts?.shutdown() }
        tts = null
        waiting.forEach { (_, then) -> then?.let { main.post(it) } }
        waiting.clear()
        Dictation.hold(false)
    }

    private fun start(context: Context, prefs: Prefs) {
        tts = TextToSpeech(context.applicationContext) { status ->
            main.post {
                val t = tts
                if (failed) return@post
                if (status != TextToSpeech.SUCCESS || t == null) return@post giveUp()
                val lang = prefs.language.ifEmpty { Locale.getDefault().toLanguageTag() }
                val wanted = Locale.forLanguageTag(lang)
                if (t.isLanguageAvailable(wanted) >= TextToSpeech.LANG_AVAILABLE) t.language = wanted
                t.setAudioAttributes(
                    AudioAttributes.Builder()
                        .setUsage(AudioAttributes.USAGE_ASSISTANT)
                        .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
                        .build(),
                )
                t.setOnUtteranceProgressListener(object : UtteranceProgressListener() {
                    override fun onStart(utteranceId: String?) {}

                    override fun onDone(utteranceId: String?) = finished(utteranceId)

                    @Deprecated("Deprecated in Java")
                    override fun onError(utteranceId: String?) = finished(utteranceId)

                    override fun onError(utteranceId: String?, errorCode: Int) = finished(utteranceId)
                })
                ready = true
                waiting.forEach { (text, then) -> speakNow(text, then) }
                waiting.clear()
            }
        }
    }

    private fun speakNow(text: String, then: (() -> Unit)?) {
        val id = "vt${next++}"
        after[id] = { then?.invoke() }
        Dictation.hold(true)
        val ok = tts?.speak(text, TextToSpeech.QUEUE_ADD, null, id) == TextToSpeech.SUCCESS
        if (!ok) finished(id)
        // if the voice never says it's done, don't keep the microphone off
        else main.postDelayed({ finished(id) }, 3000L + text.length * 120L)
    }

    private fun finished(id: String?) {
        main.post {
            val then = after.remove(id ?: return@post)
            if (after.isEmpty()) Dictation.hold(false)
            then?.invoke()
        }
    }
}
