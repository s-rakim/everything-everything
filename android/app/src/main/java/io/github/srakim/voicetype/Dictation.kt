package io.github.srakim.voicetype

import android.Manifest
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.os.VibrationEffect
import android.os.Vibrator
import android.os.VibratorManager
import android.util.Log
import android.speech.SpeechRecognizer
import android.view.accessibility.AccessibilityNodeInfo
import android.view.accessibility.AccessibilityNodeInfo.AccessibilityAction
import org.json.JSONObject

/**
 * Start, pause, resume and stop, and what happens to each phrase heard: the Rust
 * engine decides the change, this applies it to the text box. Main thread only.
 */
object Dictation : Listener.Events {

    enum class State(val wire: String) { IDLE("idle"), LISTENING("listening"), PAUSED("paused"), ERROR("error") }

    private val main = Handler(Looper.getMainLooper())
    private var app: Context? = null
    private var prefs: Prefs? = null
    private var listener: Listener? = null

    @Volatile
    var state = State.IDLE
        private set

    @Volatile
    var detail = ""
        private set

    @Volatile
    var last = ""
        private set

    private var mode: String? = null
    private var held = false
    private var lent = false
    private val sessions = HashMap<String, String>()

    /** The bubble's page listens here; the notification follows the state. */
    var onEvent: ((JSONObject) -> Unit)? = null
    var onState: ((State) -> Unit)? = null

    // apps that edit rich documents: add to them by pasting rather than rewriting the whole text
    private val RICH = setOf(
        "com.google.android.apps.docs.editors.docs",
        "com.microsoft.office.word",
        "com.microsoft.office.officehubrow",
        "com.microsoft.office.outlook",
        "com.google.android.gm",
    )

    fun attach(context: Context) {
        app = context.applicationContext
        prefs = Prefs(context)
    }

    fun detach() {
        listener?.destroy()
        listener = null
        state = State.IDLE
        detail = ""
        onEvent = null
        onState = null
        app = null
    }

    fun control(cmd: String) {
        when (cmd) {
            "start" -> start()
            "pause" -> pause()
            "resume" -> resume()
            "stop" -> stop()
            "toggle" -> when (state) {
                State.IDLE, State.ERROR -> start()
                State.LISTENING -> pause()
                State.PAUSED -> resume()
            }
        }
    }

    private fun start() {
        val ctx = app ?: return
        if (ctx.checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            trouble("VoiceType needs the microphone. Open VoiceType and allow it.")
            return
        }
        if (!SpeechRecognizer.isRecognitionAvailable(ctx)) {
            trouble("This phone has no speech recogniser. Install the Google app, then try again.")
            return
        }
        sessions.clear()
        if (TypingService.instance == null) say("warn", "Typing is off, so I can hear you but can't type. Turn it on in VoiceType.")
        listen()
        Assistant.warm(ctx)
    }

    private fun listen() {
        val ctx = app ?: return
        val l = listener ?: Listener(ctx, this).also { listener = it }
        set(State.LISTENING)
        if (!held && !lent) l.start(prefs?.language.orEmpty())
    }

    /** Mutes the microphone while VoiceType talks, so it doesn't hear itself. */
    fun hold(on: Boolean) {
        if (on == held) return
        held = on
        if (state != State.LISTENING) return
        if (on) listener?.stop() else if (!lent) listener?.start(prefs?.language.orEmpty())
    }

    /** Lets another assistant (Breeno) use the microphone, and takes it back afterwards. */
    fun lendMic(on: Boolean) {
        if (on == lent) return
        lent = on
        if (state != State.LISTENING) return
        if (on) listener?.stop() else if (!held) listener?.start(prefs?.language.orEmpty())
    }

    private fun pause() {
        if (state != State.LISTENING) return
        listener?.stop()
        set(State.PAUSED)
    }

    private fun resume() {
        if (state != State.PAUSED) {
            start()
            return
        }
        listen()
    }

    private fun stop() {
        Assistant.reset()
        listener?.stop()
        set(State.IDLE)
    }

    private fun set(s: State, why: String = "") {
        state = s
        detail = why
        emit(JSONObject().put("type", "state").put("state", s.wire).put("detail", why))
        onState?.invoke(s)
        MainActivity.refresh()
    }

    private fun trouble(why: String) {
        listener?.stop()
        set(State.ERROR, why)
    }

    private fun emit(o: JSONObject) {
        onEvent?.invoke(o)
    }

    /** A line on the bubble, from the assistant. */
    fun show(kind: String, text: String) = say(kind, text)

    private fun say(kind: String, text: String) {
        if (text.isBlank()) return
        if (kind != "partial") last = text
        emit(JSONObject().put("type", "text").put("kind", kind).put("text", text))
    }

    fun buzz() {
        val ctx = app ?: return
        if (prefs?.haptics == false) return
        val v: Vibrator? = if (Build.VERSION.SDK_INT >= 31) {
            ctx.getSystemService(VibratorManager::class.java)?.defaultVibrator
        } else {
            @Suppress("DEPRECATION")
            ctx.getSystemService(Vibrator::class.java)
        }
        if (v?.hasVibrator() != true) return
        runCatching {
            if (Build.VERSION.SDK_INT >= 29) v.vibrate(VibrationEffect.createPredefined(VibrationEffect.EFFECT_CLICK))
            else v.vibrate(VibrationEffect.createOneShot(18, VibrationEffect.DEFAULT_AMPLITUDE))
        }
    }

    // ---- from the recogniser ---------------------------------------------------------------------

    override fun onLevel(level: Float) {
        emit(JSONObject().put("type", "level").put("value", level.toDouble()))
    }

    override fun onPartial(text: String) {
        val req = JSONObject().put("phrase", text).put("preview", true).put("dictionary", dictionary())
        val res = runCatching { JSONObject(Core.process(req.toString())) }.getOrNull() ?: return
        res.optJSONObject("feedback")?.let { say("partial", it.optString("text")) }
    }

    override fun onFinal(text: String) {
        runCatching { type(text) }.onFailure { say("warn", "Couldn't type that one. Try again.") }
    }

    override fun onTrouble(message: String) {
        Log.w(LOG_TAG, "recogniser: $message")
        set(State.ERROR, message)
        say("warn", message)
    }

    private fun dictionary(): JSONObject =
        runCatching { JSONObject(prefs?.dictionary ?: "{}") }.getOrElse { JSONObject() }

    // ---- typing ------------------------------------------------------------------------------------

    private fun type(phrase: String) {
        val p = prefs ?: return
        // "VoiceType, call Mom" and answers to its questions; everything else is dictation
        app?.let { if (Assistant.handle(it, phrase)) return }
        val node = TypingService.instance?.focusedInput()
        val settings = JSONObject().put("spoken_punctuation", p.spokenPunctuation).put("commands", p.commands)
        val req = JSONObject()
            .put("phrase", phrase)
            .put("settings", settings)
            .put("dictionary", dictionary())
            .put("mode", mode ?: JSONObject.NULL)

        if (node == null) {
            // commands like "stop listening" or "open youtube" still work with no text box
            req.put("readable", false).put("session", JSONObject())
            val res = JSONObject(Core.process(req.toString()))
            mode = res.optString("mode").takeIf { it == "caps" || it == "title" }
            if (res.optString("action") == "control") {
                control(res.optString("control"), res)
            } else {
                val off = TypingService.instance == null
                Log.i(LOG_TAG, if (off) "no typing service" else "no text box has the cursor")
                val why = if (off) "Typing is off. Turn it on in VoiceType." else "Tap a text box first, then talk."
                say("warn", "$why Heard “$phrase”")
            }
            return
        }
        Privacy.input(app ?: return, node)?.let { why ->
            Log.i(LOG_TAG, "kept out of a private box")
            say("warn", Privacy.refusal(why, typing = true))
            return
        }

        val raw = node.text?.toString()
        // An empty box reports its placeholder ("Message") as its text. Most apps flag that, but some,
        // WhatsApp among them, don't, so also treat text that's exactly the box's hint as empty.
        val hintText = if (Build.VERSION.SDK_INT >= 26) node.hintText?.toString()?.trim() else null
        val hint = Build.VERSION.SDK_INT >= 26 &&
            (node.isShowingHintText || (!hintText.isNullOrEmpty() && raw?.trim() == hintText))
        val canSet = node.actionList.any { it.id == AccessibilityNodeInfo.ACTION_SET_TEXT }
        val text = if (hint) "" else raw.orEmpty()
        val readable = canSet && (raw != null || hint)
        val start = node.textSelectionStart
        val end = node.textSelectionEnd
        val key = "${node.packageName}|${node.windowId}|${node.viewIdResourceName ?: node.className}"

        req.put("text", text)
            .put("sel_start", if (start < 0 || end < 0) -1 else start)
            .put("sel_end", if (start < 0 || end < 0) -1 else end)
            .put("readable", readable)
            .put("session", runCatching { JSONObject(sessions[key] ?: "{}") }.getOrElse { JSONObject() })

        val res = JSONObject(Core.process(req.toString()))
        res.optJSONObject("session")?.let { sessions[key] = it.toString() }
        mode = res.optString("mode").takeIf { it == "caps" || it == "title" }
        val rich = node.packageName?.toString() in RICH || text.length > 4000

        var ok = true
        when (res.optString("action")) {
            "edit" -> ok = edit(node, res, canSet, rich)
            "select" -> ok = select(node, res.optInt("sel_start"), res.optInt("sel_end"))
            "key" -> ok = key(node, res, canSet, rich)
            "control" -> {
                control(res.optString("control"), res)
                return
            }
        }
        Log.i(LOG_TAG, "${res.optString("action")} ${if (ok) "done" else "refused"} in ${node.packageName}")
        val fb = res.optJSONObject("feedback")
        if (!ok) {
            say("warn", "This app didn't let VoiceType change its text.")
        } else if (fb != null) {
            say(fb.optString("kind", "text"), fb.optString("text"))
        }
    }

    private fun edit(node: AccessibilityNodeInfo, res: JSONObject, canSet: Boolean, rich: Boolean): Boolean {
        val edit = res.optJSONObject("edit")
        val pasteable = edit?.optBoolean("paste") == true
        if (pasteable && (rich || !canSet)) return paste(node, edit!!.optString("insert"))
        if (canSet) {
            val args = Bundle()
            args.putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE, res.optString("text"))
            if (node.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT, args)) {
                select(node, res.optInt("sel_start"), res.optInt("sel_end"))
                return true
            }
        }
        return pasteable && paste(node, edit!!.optString("insert"))
    }

    private fun select(node: AccessibilityNodeInfo, start: Int, end: Int): Boolean {
        val args = Bundle()
        args.putInt(AccessibilityNodeInfo.ACTION_ARGUMENT_SELECTION_START_INT, start)
        args.putInt(AccessibilityNodeInfo.ACTION_ARGUMENT_SELECTION_END_INT, end)
        return node.performAction(AccessibilityNodeInfo.ACTION_SET_SELECTION, args)
    }

    private fun paste(node: AccessibilityNodeInfo, text: String): Boolean {
        if (text.isEmpty()) return node.performAction(AccessibilityNodeInfo.ACTION_CUT)
        val ctx = app ?: return false
        val cm = ctx.getSystemService(ClipboardManager::class.java) ?: return false
        cm.setPrimaryClip(ClipData.newPlainText("VoiceType", text))
        return node.performAction(AccessibilityNodeInfo.ACTION_PASTE)
    }

    private fun imeEnter(node: AccessibilityNodeInfo): Boolean {
        if (Build.VERSION.SDK_INT < 30) return false
        val enter = AccessibilityAction.ACTION_IME_ENTER
        return node.actionList.any { it.id == enter.id } && node.performAction(enter.id)
    }

    private fun key(node: AccessibilityNodeInfo, res: JSONObject, canSet: Boolean, rich: Boolean): Boolean =
        when (res.optString("key")) {
            // a box that holds several lines (WhatsApp's) takes Enter as a new line, like the keyboard's Enter
            // key does; asking Android to "press Enter" there says yes and does nothing
            "enter" -> if (node.isMultiLine) edit(node, res, canSet, rich) else imeEnter(node) || edit(node, res, canSet, rich)
            "send" -> clickSend(node) || imeEnter(node) || run {
                say("warn", "Couldn't find a Send button here.")
                true
            }
            "copy" -> node.performAction(AccessibilityNodeInfo.ACTION_COPY)
            "cut" -> node.performAction(AccessibilityNodeInfo.ACTION_CUT)
            "paste" -> node.performAction(AccessibilityNodeInfo.ACTION_PASTE)
            else -> true
        }

    private val SEND = listOf(
        "send", "send message", "send sms", "send mms", "enviar", "envoyer", "senden", "invia", "verzenden",
        "wyślij", "gönder", "kirim", "отправить", "भेजें", "送信", "发送", "보내기",
    )

    /** Taps the app's Send button: the one nearest the text box. */
    private fun clickSend(node: AccessibilityNodeInfo): Boolean {
        val root = node.window?.root ?: return false
        val box = android.graphics.Rect().also { node.getBoundsInScreen(it) }
        val found = LinkedHashSet<AccessibilityNodeInfo>()
        for (word in SEND) {
            for (n in runCatching { root.findAccessibilityNodeInfosByText(word) }.getOrDefault(emptyList())) {
                val label = (n.contentDescription ?: n.text)?.toString()?.trim()?.lowercase() ?: continue
                if (label in SEND || (label.startsWith("send ") && label.split(' ').size <= 3)) found.add(n)
            }
        }
        val best = found.filter { it.isVisibleToUser }.minByOrNull {
            val r = android.graphics.Rect().also { b -> it.getBoundsInScreen(b) }
            Math.abs(r.centerY() - box.centerY()) + Math.abs(r.left - box.right) / 4
        } ?: return false
        var target: AccessibilityNodeInfo? = best
        while (target != null && !target.isClickable) target = target.parent
        return target?.performAction(AccessibilityNodeInfo.ACTION_CLICK) == true
    }

    private fun control(c: String, res: JSONObject) {
        val ctx = app ?: return
        val fb = res.optJSONObject("feedback")
        when {
            c == "stop" -> stop()
            c == "pause" -> pause()
            c == "help" -> MainActivity.open(ctx, "commands")
            c == "settings" || c == "dictionary" -> MainActivity.open(ctx, c)
            c.startsWith("open_url:") -> {
                val url = c.removePrefix("open_url:")
                val ok = runCatching {
                    ctx.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
                }.isSuccess
                if (!ok) say("warn", "Couldn't open $url")
            }
            c.startsWith("launch:") -> {
                val parts = c.removePrefix("launch:").split('|')
                val name = parts.first()
                val pm = ctx.packageManager
                val launch = parts.drop(1).firstNotNullOfOrNull { pm.getLaunchIntentForPackage(it) }
                val pkg = launch?.`package` ?: launch?.component?.packageName
                Privacy.app(ctx, pkg)?.let { why ->
                    say("warn", Privacy.refusal(why))
                    return
                }
                if (launch == null) {
                    // not installed: its website, when it has one
                    val url = parts.firstOrNull { it.startsWith("https://") }
                    val opened = url != null && runCatching {
                        ctx.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
                    }.isSuccess
                    if (!opened) {
                        say("warn", "Couldn't find $name on this phone.")
                        return
                    }
                }
                else ctx.startActivity(launch.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
            }
            c.startsWith("dict_add:") -> {
                val word = c.removePrefix("dict_add:")
                if (prefs?.addWord(word) == false) {
                    say("cmd", "“$word” is already in your dictionary")
                    return
                }
                MainActivity.dictionaryChanged()
            }
        }
        if (fb != null) say(fb.optString("kind", "cmd"), fb.optString("text"))
    }
}
