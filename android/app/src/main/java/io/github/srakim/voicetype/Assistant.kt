package io.github.srakim.voicetype

import android.Manifest
import android.accessibilityservice.AccessibilityService
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Rect
import android.net.Uri
import android.app.DownloadManager
import android.media.AudioManager
import android.os.BatteryManager
import android.os.Build
import android.os.Bundle
import android.view.KeyEvent
import android.os.Handler
import android.os.Looper
import android.util.Log
import android.view.accessibility.AccessibilityNodeInfo
import org.json.JSONArray
import org.json.JSONObject
import java.text.DateFormat
import java.util.Date

/**
 * "VoiceType, call Mom". Phrases that start with VoiceType's name are instructions; everything
 * else is dictation, so "call mom later" typed into a chat stays text. The Rust core works out
 * what was asked (core/src/assistant.rs), this does it and says what it's doing.
 *
 * While VoiceType is waiting on an answer ("Calling Mom. Say stop to cancel", "Which one?"),
 * the next phrase is the answer and needs no name in front.
 */
object Assistant {
    private val main = Handler(Looper.getMainLooper())

    private sealed class Waiting {
        /** About to do something; it goes ahead by itself unless you say stop. */
        class Confirm(val go: () -> Unit, val auto: Boolean) : Waiting()

        /** Several contacts matched. */
        class Choose(val people: List<Person>, val then: (Person) -> Unit) : Waiting()

        /** The app asked something ("Delete for me / Delete for everyone / Cancel"): say one. */
        class Buttons(val labels: List<String>) : Waiting()

        /** You said just "VoiceType": the next phrase is the instruction. */
        object Command : Waiting()
    }

    data class Person(val id: Long, val name: String)

    private var waiting: Waiting? = null
    private var queue = ArrayDeque<JSONObject>()

    /** What was asked, after "VoiceType": handed on whole when VoiceType doesn't understand it. */
    private var asked = ""
    private val timeout = Runnable { giveUp() }
    private val countdown = Runnable { confirmed() }

    /** Takes the phrase if it's for the assistant. False means type it as usual. */
    fun handle(ctx: Context, phrase: String): Boolean {
        val w = waiting
        if (w != null) return answer(ctx, w, phrase)
        val res = parse(ctx, phrase) ?: return false
        if (!res.optBoolean("addressed")) return false
        asked = res.optString("rest")
        run(ctx, res.optJSONArray("steps") ?: JSONArray())
        return true
    }

    fun busy(): Boolean = waiting != null

    fun reset() {
        main.removeCallbacks(timeout)
        main.removeCallbacks(countdown)
        waiting = null
        queue.clear()
    }

    private fun core(req: JSONObject): JSONObject? =
        runCatching { JSONObject(Core.assistant(req.toString())) }.getOrNull()

    /** The core's reading of a phrase, with your own words ("the boss") swapped in. */
    private fun parse(ctx: Context, phrase: String): JSONObject? =
        core(JSONObject().put("op", "parse").put("phrase", phrase).put("aliases", Prefs(ctx).aliases()))

    private fun tell(ctx: Context, text: String, kind: String = "cmd", then: (() -> Unit)? = null) {
        Dictation.show(kind, text)
        Speaker.say(ctx, text, then)
    }

    private fun wait(w: Waiting, seconds: Long = 15) {
        waiting = w
        main.removeCallbacks(timeout)
        main.postDelayed(timeout, seconds * 1000)
    }

    private fun giveUp() {
        val w = waiting ?: return
        waiting = null
        queue.clear()
        if (w is Waiting.Choose) Dictation.show("cmd", "Didn't hear a choice, so I left it.")
    }

    // ---- answers ---------------------------------------------------------------------------------

    private fun answer(ctx: Context, w: Waiting, phrase: String): Boolean {
        // a fresh "VoiceType, …" replaces whatever was being asked
        val fresh = parse(ctx, phrase)
        if (fresh?.optBoolean("addressed") == true && w !is Waiting.Command) {
            val steps = fresh.optJSONArray("steps") ?: JSONArray()
            val first = steps.optJSONObject(0)?.optString("do")
            if (first != null && first != "listening" && first != "unknown") {
                reset()
                asked = fresh.optString("rest")
                run(ctx, steps)
                return true
            }
        }
        if (w is Waiting.Command) {
            reset()
            val res = parse(ctx, "voicetype $phrase") ?: return true
            asked = res.optString("rest")
            run(ctx, res.optJSONArray("steps") ?: JSONArray())
            return true
        }
        if (w is Waiting.Buttons) {
            buttonAnswer(ctx, w, phrase)
            return true
        }
        val a = core(JSONObject().put("op", "answer").put("phrase", phrase)) ?: return true
        when (a.optString("answer")) {
            "cancel" -> {
                reset()
                Speaker.stop()
                tell(ctx, "Cancelled.")
            }
            "yes" -> when (w) {
                is Waiting.Confirm -> confirmed()
                is Waiting.Choose -> if (w.people.size == 1) pick(w, 0) else askWhich(ctx, w.people)
                else -> {}
            }
            "pick" -> when (w) {
                is Waiting.Choose -> {
                    val i = a.optInt("n") - 1
                    if (i in w.people.indices) pick(w, i) else askWhich(ctx, w.people)
                }
                else -> {}
            }
            "name" -> when (w) {
                is Waiting.Choose -> {
                    val people = JSONArray(w.people.map { JSONObject().put("id", it.id).put("name", it.name).put("nicknames", JSONArray()) })
                    val m = core(JSONObject().put("op", "match").put("name", a.optString("text")).put("contacts", people))
                    val ids = m?.optJSONArray("matches")?.let { arr -> (0 until arr.length()).map { arr.getJSONObject(it).getLong("id") } }.orEmpty()
                    val i = w.people.indexOfFirst { it.id == ids.firstOrNull() }
                    if (ids.size == 1 && i >= 0) pick(w, i) else askWhich(ctx, w.people)
                }
                // talking over the countdown: don't type it, don't cancel the call either
                else -> {}
            }
        }
        return true
    }

    private fun pick(w: Waiting.Choose, i: Int) {
        reset()
        w.then(w.people[i])
    }

    private fun confirmed() {
        val w = waiting as? Waiting.Confirm ?: return
        main.removeCallbacks(countdown)
        main.removeCallbacks(timeout)
        waiting = null
        w.go()
    }

    /** Says what's about to happen, then does it after a few seconds unless told to stop. */
    private fun confirm(ctx: Context, text: String, go: () -> Unit) {
        wait(Waiting.Confirm(go, auto = true), 30)
        tell(ctx, text) {
            if (waiting is Waiting.Confirm) main.postDelayed(countdown, 3500)
        }
    }

    /** Asks before doing something that isn't what was asked; nothing happens without a yes. */
    private fun ask(ctx: Context, text: String, go: () -> Unit) {
        wait(Waiting.Confirm(go, auto = false), 15)
        tell(ctx, text)
    }

    // ---- running steps -----------------------------------------------------------------------------

    private fun run(ctx: Context, steps: JSONArray) {
        queue = ArrayDeque((0 until steps.length()).mapNotNull { steps.optJSONObject(it) })
        // "open WhatsApp and call Mom": the call opens WhatsApp itself
        val list = queue.toList()
        for (i in 0 until list.size - 1) {
            val open = list[i]
            val call = list[i + 1]
            // the call opens the app itself, or calls through the contact
            if (open.optString("do") == "open" && call.optString("do") == "call" && call.optString("via").isNotEmpty() &&
                call.optString("via") != "null" && call.optString("via") != "phone"
            ) queue.remove(open)
        }
        next(ctx)
    }

    /** Steps that look at or touch what's on the screen, so never run on a private one. */
    private val TOUCHES = setOf("press", "hold", "pick", "choices", "swipe", "scroll", "read_screen", "tap", "search", "open_file", "keys")

    /** Why the screen in front is off limits, or null. */
    private fun kept(ctx: Context): String? = Privacy.screen(ctx, TypingService.instance?.rootInActiveWindow)

    private fun next(ctx: Context) {
        val s = queue.removeFirstOrNull() ?: return
        val done: () -> Unit = { main.postDelayed({ next(ctx) }, 400) }
        val kind = s.optString("do")
        Log.i(LOG_TAG, "assistant: $kind")
        if (kind in TOUCHES) {
            val why = kept(ctx)
            if (why != null) {
                queue.clear()
                tell(ctx, Privacy.refusal(why), "warn")
                return
            }
        }
        when (kind) {
            "private_app" -> privateApp(ctx, s.optBoolean("on"), done)
            "say" -> tell(ctx, s.optString("text"), then = done)
            "teach" -> {
                val say = s.optString("say").trim()
                val mean = s.optString("mean").trim()
                if (say.isEmpty() || mean.isEmpty()) tell(ctx, "Say it like: VoiceType, when I say the boss, I mean Jane.", "warn")
                else {
                    Prefs(ctx).teach(say, mean)
                    MainActivity.learningChanged()
                    tell(ctx, "OK. When you say $say, I'll take it as $mean.", then = done)
                }
            }
            "untaught" -> {
                val say = s.optString("say").trim()
                val gone = Prefs(ctx).unteach(say)
                MainActivity.learningChanged()
                tell(ctx, if (gone) "OK, I've forgotten what $say means." else "You hadn't taught me $say.", then = done)
            }
            "learn" -> learn(ctx, s.optInt("days"), done)
            "listening" -> {
                wait(Waiting.Command, 10)
                tell(ctx, "Yes?")
            }
            "call" -> call(ctx, s, done)
            "keys" -> keys(ctx, s.optString("keys"), done)
            "open" -> open(ctx, s, done)
            "note" -> {
                val text = s.optString("text").trim()
                if (text.isEmpty()) tell(ctx, "What should the note say? Say “VoiceType, take a note” and then the note.")
                else {
                    Prefs(ctx).addNote(text)
                    MainActivity.notesChanged()
                    tell(ctx, "Saved your note: $text", then = done)
                }
            }
            "read_notes" -> readNotes(ctx, done)
            "delete_note" -> {
                val gone = Prefs(ctx).deleteLastNote()
                MainActivity.notesChanged()
                tell(ctx, if (gone == null) "You don't have any notes." else "Deleted the note: $gone", then = done)
            }
            "nav" -> nav(ctx, s.optString("to"), done)
            "scroll" -> scroll(ctx, s.optString("dir") == "down", done)
            "read_screen" -> readScreen(ctx, done)
            "tap" -> tap(ctx, s.optString("label"), done)
            "press" -> press(ctx, s, done)
            "hold" -> hold(ctx, s, done)
            "pick" -> pickItem(ctx, s.optInt("n", 1), done)
            "choices" -> main.postDelayed({ readChoices(ctx) }, 900)
            "swipe" -> withService(ctx) { svc ->
                Screen.swipe(svc, s.optString("dir"))
                main.postDelayed(done, 600)
            }
            "media" -> media(ctx, s.optString("key"), done)
            "volume" -> volume(ctx, s.optString("dir"), done)
            "search" -> search(ctx, s.optString("text"), s.optBoolean("quiet"), done)
            "downloads" -> downloads(ctx, done)
            "open_file" -> openFile(ctx, done)
            "time" -> tell(ctx, "It's ${DateFormat.getTimeInstance(DateFormat.SHORT).format(Date())}.", then = done)
            "date" -> tell(ctx, "It's ${DateFormat.getDateInstance(DateFormat.FULL).format(Date())}.", then = done)
            "battery" -> battery(ctx, done)
            "speech" -> {
                val on = s.optBoolean("on")
                val p = Prefs(ctx)
                if (on) {
                    p.speak = true
                    tell(ctx, "OK, I'll talk.", then = done)
                } else {
                    Speaker.stop()
                    tell(ctx, "OK, I'll stay quiet.")
                    p.speak = false
                    done()
                }
                MainActivity.refresh()
            }
            "stop_listening" -> tell(ctx, "Stopped listening.") { Dictation.control("stop") }
            "help" -> {
                MainActivity.open(ctx, "help")
                tell(ctx, "Start with VoiceType, then say things like: call Mom, call Mom on WhatsApp, take a note, read the screen, go back, or what time is it.")
            }
            else -> {
                queue.clear()
                if (!help(ctx)) tell(ctx, "Sorry, I didn't get that. Say “VoiceType, help” to hear what I can do.", "warn")
            }
        }
    }

    // ---- calls -------------------------------------------------------------------------------------
    //
    // Which way a call goes: the app you named ("call Mom on Telegram"); else the app you're in, if it
    // can call; else the phone book. Apps that make calls put "Voice call" and "Video call" entries on
    // your contacts (WhatsApp, Telegram, Signal, Viber, Meet and others), and those are found for any
    // app that adds them. Apps that don't (Instagram, Messenger…) are called from inside: VoiceType
    // opens the person's chat and taps its call button.

    private fun granted(ctx: Context, p: String) = ctx.checkSelfPermission(p) == PackageManager.PERMISSION_GRANTED

    /** Apps known to call from a chat screen without adding anything to contacts. A hint, not a limit. */
    private val CHAT_CALLERS = setOf(
        "com.instagram.android", "com.facebook.orca", "com.facebook.mlite", "com.facebook.katana",
        "com.snapchat.android", "com.discord", "com.microsoft.teams", "com.skype.raider", "com.skype.m2",
        "jp.naver.line.android", "com.tencent.mm", "com.imo.android.imoim", "im.thebot.messenger",
        "com.linkedin.android", "com.google.android.apps.dynamite",
    )
    private val VOICE_BUTTONS = listOf("voice call", "audio call", "call", "start call", "start voice call", "start audio call", "phone", "dial")
    private val VIDEO_BUTTONS = listOf("video call", "start video call", "video chat", "video")

    private fun appName(ctx: Context, pkg: String): String =
        runCatching { ctx.packageManager.getApplicationLabel(ctx.packageManager.getApplicationInfo(pkg, 0)).toString() }.getOrDefault(pkg)

    /** The app you're using, not counting VoiceType, the status bar, the keyboard or the home screen. */
    private fun currentApp(ctx: Context): String? {
        val svc = TypingService.instance ?: return null
        val active = svc.rootInActiveWindow?.packageName?.toString()
        val pkg = active?.takeUnless { TypingService.ignored(svc, it) } ?: TypingService.foreground ?: return null
        val home = ctx.packageManager.resolveActivity(Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_HOME), 0)
        return pkg.takeUnless { it == home?.activityInfo?.packageName }
    }

    /** Is the app you're in one that calls? Any app that adds call entries to contacts, or shows a call button. */
    private fun canCall(ctx: Context, pkg: String): Boolean {
        if (Privacy.app(ctx, pkg) != null) return false
        if (pkg in CHAT_CALLERS || Contacts.addsCalls(ctx, pkg)) return true
        val root = TypingService.instance?.rootInActiveWindow ?: return false
        return root.packageName?.toString() == pkg &&
            Screen.find(root, listOf("voice call", "audio call", "video call"), false, screenH(ctx)) != null
    }

    /** The installed app meant by "telegram", "whatsapp business", "the Signal app"… */
    private fun packagesFor(ctx: Context, said: String): List<String> {
        val pm = ctx.packageManager
        val open = core(JSONObject().put("op", "parse").put("phrase", "voicetype open $said"))
            ?.optJSONArray("steps")?.optJSONObject(0)
        val known = strings(open ?: JSONObject(), "packages").filter { pm.getLaunchIntentForPackage(it) != null }
        if (known.isNotEmpty()) return known
        val found = findApp(ctx, said.removeSuffix(" app")) ?: return emptyList()
        return listOfNotNull(found.`package` ?: found.component?.packageName)
    }

    private fun call(ctx: Context, s: JSONObject, done: () -> Unit) {
        val video = s.optBoolean("video")
        val via = s.optString("via").takeIf { it.isNotEmpty() && it != "null" }
        val here = currentApp(ctx)
        val number = s.optString("number").takeIf { it.isNotEmpty() }
        if (number != null) {
            if (via != null && via != "phone") {
                tell(ctx, "Apps only call people saved in your contacts, so I'll call the number on the phone.")
            }
            confirm(ctx, "Calling ${number.chunked(3).joinToString(" ")}. Say stop to cancel.") {
                phoneCall(ctx, number)
                done()
            }
            return
        }
        val who = s.optString("who").trim()

        // the app to use, when there is one: named, or the one you're in
        val apps: List<String> = when {
            via == "phone" -> emptyList()
            via != null -> packagesFor(ctx, via).ifEmpty {
                tell(ctx, "I couldn't find $via on this phone.", "warn")
                return
            }
            here != null && canCall(ctx, here) -> listOf(here)
            else -> emptyList()
        }

        val contactsOk = granted(ctx, Manifest.permission.READ_CONTACTS)
        if (!contactsOk && apps.isEmpty()) {
            tell(ctx, "I need to see your contacts to call someone by name. Open VoiceType and allow Calls and contacts.", "warn")
            MainActivity.open(ctx, "setup")
            return
        }
        val people = if (contactsOk) {
            val contacts = runCatching { Contacts.all(ctx) }.getOrElse { JSONArray() }
            val m = core(JSONObject().put("op", "match").put("name", who).put("contacts", contacts))
            val arr = m?.optJSONArray("matches") ?: JSONArray()
            if (arr.length() == 0 && apps.isEmpty()) {
                val extra = if (m?.optBoolean("unsayable") == true) {
                    " Some of your contacts are saved with only emoji. Give them a nickname in Contacts, like Mom, and I'll find them."
                } else ""
                tell(ctx, "I couldn't find $who in your contacts.$extra", "warn")
                return
            }
            (0 until arr.length()).map { arr.getJSONObject(it) }.map { Person(it.getLong("id"), it.optString("name")) }
        } else emptyList()

        // not in your contacts, but the app has its own people (Instagram, Messenger…): find them there
        if (people.isEmpty()) {
            chatCall(ctx, apps.first(), who, video, done)
            return
        }
        val go = { p: Person -> callPerson(ctx, p, who, apps, video, done) }
        if (people.size == 1) go(people[0])
        else {
            wait(Waiting.Choose(people, go))
            askWhich(ctx, people)
        }
    }

    private fun askWhich(ctx: Context, people: List<Person>) {
        val ord = listOf("first", "second", "third", "fourth", "fifth")
        val list = people.mapIndexed { i, p -> "${ord.getOrElse(i) { "next" }}, ${say(p.name)}" }.joinToString("; ")
        wait(Waiting.Choose(people, (waiting as? Waiting.Choose)?.then ?: return))
        tell(ctx, "I found ${people.size}: $list. Which one?")
    }

    private fun say(name: String) = Contacts.sayable(name).ifEmpty { "a contact with no name" }

    private fun callPerson(ctx: Context, p: Person, who: String, apps: List<String>, video: Boolean, done: () -> Unit) {
        val name = say(p.name)
        val rows = Contacts.callRows(ctx, p.id)
        val doing = if (video) "Video calling" else "Calling"
        if (apps.isNotEmpty()) {
            val row = rows.firstOrNull { it.pkg in apps && it.video == video }
            val app = appName(ctx, apps.first())
            when {
                row != null -> confirm(ctx, "$doing $name on $app. Say stop to cancel.") {
                    appCall(ctx, row)
                    Learner.called(ctx, row.pkg, name)
                    done()
                }
                // an app that adds call entries but has none for them: they're not on it
                apps.any { Contacts.addsCalls(ctx, it) } -> {
                    val number = Contacts.bestNumber(ctx, p.id)
                    if (number == null || video) {
                        tell(ctx, "$name isn't on $app.", "warn")
                        return
                    }
                    ask(ctx, "$name isn't on $app. Call on the phone instead? Say yes or stop.") {
                        phoneCall(ctx, number)
                        done()
                    }
                }
                else -> chatCall(ctx, apps.first(), Contacts.sayable(p.name).ifEmpty { who }, video, done)
            }
            return
        }
        if (video) {
            // the phone book can't video call: use the app you've used most lately that can call them
            val row = rows.filter { it.video }.maxByOrNull { TypingService.lastUsed[it.pkg] ?: 0L }
            if (row == null) {
                tell(ctx, "$name has no app I can video call them on. Say “call” for a voice call.", "warn")
                return
            }
            confirm(ctx, "Video calling $name on ${appName(ctx, row.pkg)}. Say stop to cancel.") {
                appCall(ctx, row)
                Learner.called(ctx, row.pkg, name)
                done()
            }
            return
        }
        val number = Contacts.bestNumber(ctx, p.id)
        if (number == null) {
            tell(ctx, "$name has no phone number saved.", "warn")
            return
        }
        confirm(ctx, "Calling $name. Say stop to cancel.") {
            phoneCall(ctx, number)
            done()
        }
    }

    private fun starter(ctx: Context): Context = TypingService.instance ?: ctx

    private fun phoneCall(ctx: Context, number: String) {
        val uri = Uri.fromParts("tel", number, null)
        val direct = granted(ctx, Manifest.permission.CALL_PHONE)
        val intent = Intent(if (direct) Intent.ACTION_CALL else Intent.ACTION_DIAL, uri).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        val ok = runCatching { starter(ctx).startActivity(intent) }.isSuccess
        Log.i(LOG_TAG, "phone call ${if (ok) (if (direct) "placed" else "dialer opened") else "failed"}")
        if (!ok) tell(ctx, "The phone wouldn't start the call.", "warn")
        else if (!direct) tell(ctx, "I opened the dialer. Allow VoiceType to make calls and next time I'll ring straight away.")
    }

    /** A call through an app's own entry on the contact, the way the Contacts app starts one. */
    private fun appCall(ctx: Context, row: Contacts.CallRow) {
        val intent = Intent(Intent.ACTION_VIEW)
            .setDataAndType(Uri.parse("content://com.android.contacts/data/${row.id}"), row.mime)
            .setPackage(row.pkg)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        val ok = runCatching { starter(ctx).startActivity(intent) }.isSuccess ||
            runCatching { starter(ctx).startActivity(intent.setPackage(null)) }.isSuccess
        Log.i(LOG_TAG, "app call ${if (ok) "started" else "failed"}")
        if (!ok) tell(ctx, "${appName(ctx, row.pkg)} wouldn't start the call.", "warn")
    }

    /** Calling from inside an app: its chat with them, then its call button. */
    private fun chatCall(ctx: Context, pkg: String, who: String, video: Boolean, done: () -> Unit) {
        val app = appName(ctx, pkg)
        val buttons = if (video) VIDEO_BUTTONS else VOICE_BUTTONS
        val doing = if (video) "Video calling" else "Calling"
        confirm(ctx, "$doing $who on $app. Say stop to cancel.") {
            Learner.called(ctx, pkg, who)
            val svc = TypingService.instance
            val root = svc?.rootInActiveWindow?.takeIf { kept(ctx) == null }
            // already in their chat: just press call
            if (svc != null && root?.packageName?.toString() == pkg &&
                Screen.find(root, listOf(who), true, screenH(ctx)) != null
            ) {
                val btn = Screen.find(root, buttons, false, screenH(ctx))
                if (btn != null) {
                    Screen.tap(svc, btn)
                    Log.i(LOG_TAG, "chat call started")
                    done()
                    return@confirm
                }
            }
            val steps = mutableListOf<JSONObject>()
            if (root?.packageName?.toString() != pkg) {
                steps += JSONObject().put("do", "open").put("app", app).put("name", app).put("packages", JSONArray().put(pkg))
            }
            steps += JSONObject().put("do", "search").put("text", who).put("quiet", true)
            steps += JSONObject().put("do", "press").put("labels", JSONArray().put(who)).put("what", who).put("fuzzy", true).put("quiet", true)
            steps += JSONObject().put("do", "press").put("labels", JSONArray(buttons)).put("what", if (video) "Video call" else "Call")
            steps.asReversed().forEach { queue.addFirst(it) }
            next(ctx)
        }
    }

    // ---- the keypad during a call --------------------------------------------------------------------

    private val KEYPAD = listOf("keypad", "dialpad", "dial pad", "show dialpad", "show keypad", "keyboard")

    private fun keys(ctx: Context, keys: String, done: () -> Unit) {
        val svc = TypingService.instance
        if (svc == null) {
            tell(ctx, "Turn on Typing in VoiceType so I can press keys.", "warn")
            return
        }
        fun press(): Boolean {
            val root = svc.rootInActiveWindow ?: return false
            return keys.all { k -> clickExact(root, k.toString()) }
        }
        val root = svc.rootInActiveWindow
        if (root != null && keys.all { findExact(root, it.toString()) != null }) {
            press()
            tell(ctx, "Pressed ${spell(keys)}.", then = done)
            return
        }
        // open the call screen's keypad first
        if (root != null && KEYPAD.any { clickExact(root, it) }) {
            main.postDelayed({
                if (press()) tell(ctx, "Pressed ${spell(keys)}.", then = done)
                else tell(ctx, "I couldn't find the keypad.", "warn")
            }, 700)
            return
        }
        tell(ctx, "I couldn't find the keypad. Is a call on the screen?", "warn")
    }

    private fun spell(keys: String) = keys.map { if (it == '#') "hash" else if (it == '*') "star" else it.toString() }.joinToString(" ")

    // ---- the screen ------------------------------------------------------------------------------------

    private fun label(n: AccessibilityNodeInfo): String =
        (n.contentDescription ?: n.text)?.toString()?.trim().orEmpty()

    private fun findExact(root: AccessibilityNodeInfo, text: String): AccessibilityNodeInfo? {
        val want = Contacts.sayable(text).lowercase().ifEmpty { text.lowercase() }
        val hits = runCatching { root.findAccessibilityNodeInfosByText(text) }.getOrDefault(emptyList())
        return hits.filter { it.isVisibleToUser }.firstOrNull {
            val l = label(it).lowercase()
            l == text.lowercase() || Contacts.sayable(l).lowercase() == want ||
                // keypad buttons often read "1" with the letters after: "2, ABC"
                (text.length == 1 && (l.startsWith("$text,") || l.startsWith("$text ")))
        }
    }

    private fun clickable(n: AccessibilityNodeInfo?): AccessibilityNodeInfo? {
        var t = n
        while (t != null && !t.isClickable) t = t.parent
        return t
    }

    private fun clickExact(root: AccessibilityNodeInfo, text: String): Boolean =
        clickable(findExact(root, text))?.performAction(AccessibilityNodeInfo.ACTION_CLICK) == true

    private fun tap(ctx: Context, label: String, done: () -> Unit) {
        val root = TypingService.instance?.rootInActiveWindow
        if (root == null) {
            tell(ctx, "Turn on Typing in VoiceType so I can tap things.", "warn")
            return
        }
        val exact = findExact(root, label)
        val near = exact ?: runCatching { root.findAccessibilityNodeInfosByText(label) }.getOrDefault(emptyList())
            .filter { it.isVisibleToUser && clickable(it) != null }
            .minByOrNull { label(it).length }
        val target = clickable(near)
        if (target?.performAction(AccessibilityNodeInfo.ACTION_CLICK) == true) {
            tell(ctx, "Tapped ${label(near!!).ifEmpty { label }}.", then = done)
        } else {
            tell(ctx, "I couldn't find $label on the screen.", "warn")
        }
    }

    private fun nav(ctx: Context, to: String, done: () -> Unit) {
        val svc = TypingService.instance
        if (svc == null) {
            tell(ctx, "Turn on Typing in VoiceType so I can move around the phone.", "warn")
            return
        }
        val (action, said) = when (to) {
            "back" -> AccessibilityService.GLOBAL_ACTION_BACK to "Back."
            "home" -> AccessibilityService.GLOBAL_ACTION_HOME to "Home."
            "recents" -> AccessibilityService.GLOBAL_ACTION_RECENTS to "Recent apps."
            "notifications" -> AccessibilityService.GLOBAL_ACTION_NOTIFICATIONS to "Notifications."
            else -> AccessibilityService.GLOBAL_ACTION_QUICK_SETTINGS to "Quick settings."
        }
        svc.performGlobalAction(action)
        tell(ctx, said, then = done)
    }

    private fun scroll(ctx: Context, down: Boolean, done: () -> Unit) {
        val root = TypingService.instance?.rootInActiveWindow
        if (root == null) {
            tell(ctx, "Turn on Typing in VoiceType so I can scroll.", "warn")
            return
        }
        val all = mutableListOf<AccessibilityNodeInfo>()
        fun walk(n: AccessibilityNodeInfo, depth: Int) {
            if (depth > 40) return
            if (n.isScrollable && n.isVisibleToUser) all += n
            for (i in 0 until n.childCount) n.getChild(i)?.let { walk(it, depth + 1) }
        }
        walk(root, 0)
        val biggest = all.maxByOrNull { Rect().also(it::getBoundsInScreen).let { r -> r.width() * r.height() } }
        val action = if (down) AccessibilityNodeInfo.ACTION_SCROLL_FORWARD else AccessibilityNodeInfo.ACTION_SCROLL_BACKWARD
        if (biggest?.performAction(action) == true) tell(ctx, if (down) "Scrolled down." else "Scrolled up.", then = done)
        else tell(ctx, "There's nothing to scroll here.", "warn")
    }

    private fun readScreen(ctx: Context, done: () -> Unit) {
        val root = TypingService.instance?.rootInActiveWindow
        if (root == null) {
            tell(ctx, "Turn on Typing in VoiceType so I can read the screen.", "warn")
            return
        }
        val bits = LinkedHashSet<String>()
        fun walk(n: AccessibilityNodeInfo, depth: Int) {
            if (depth > 40 || bits.size >= 40) return
            if (!n.isVisibleToUser) return
            val l = label(n)
            if (l.isNotEmpty() && !n.isPassword) bits += l.replace(Regex("\\s+"), " ")
            for (i in 0 until n.childCount) n.getChild(i)?.let { walk(it, depth + 1) }
        }
        walk(root, 0)
        val app = root.packageName?.toString()?.let { pkg ->
            runCatching { ctx.packageManager.getApplicationLabel(ctx.packageManager.getApplicationInfo(pkg, 0)).toString() }.getOrNull()
        }
        if (bits.isEmpty()) {
            tell(ctx, "I can't see any words on this screen.", then = done)
            return
        }
        var text = bits.joinToString(". ")
        if (text.length > 900) text = text.take(900).substringBeforeLast(". ") + ". And more."
        tell(ctx, (if (app != null) "$app. " else "") + text, then = done)
    }

    // ---- inside apps ----------------------------------------------------------------------------------

    private fun withService(ctx: Context, then: (TypingService) -> Unit) {
        val svc = TypingService.instance
        if (svc == null) {
            queue.clear()
            tell(ctx, "Turn on Typing in VoiceType so I can use other apps for you.", "warn")
            MainActivity.open(ctx, "setup")
            return
        }
        then(svc)
    }

    private fun screenH(ctx: Context) = ctx.resources.displayMetrics.heightPixels

    private fun strings(s: JSONObject, key: String): List<String> =
        s.optJSONArray(key)?.let { a -> (0 until a.length()).map { a.optString(it) } }.orEmpty()

    /** Taps the first of the step's labels that's on the screen. */
    private fun press(ctx: Context, s: JSONObject, done: () -> Unit) = withService(ctx) { svc ->
        val what = s.optString("what")
        val root = svc.rootInActiveWindow
        val node = root?.let { Screen.find(it, strings(s, "labels"), s.optBoolean("fuzzy"), screenH(ctx)) }
        if (node != null && Screen.tap(svc, node)) {
            if (!s.optBoolean("quiet")) Dictation.show("cmd", what)
            if (queue.isEmpty() && !s.optBoolean("quiet")) Speaker.say(ctx, "$what.")
            main.postDelayed(done, 1200)
            return@withService
        }
        val orOpen = s.optString("or_open")
        if (orOpen.isNotEmpty()) {
            val res = core(JSONObject().put("op", "parse").put("phrase", "voicetype open $orOpen"))
            res?.optJSONArray("steps")?.optJSONObject(0)?.let { open(ctx, it, done) }
            return@withService
        }
        queue.clear()
        if (s.optBoolean("guess")) {
            if (help(ctx)) return@withService
            tell(ctx, "Sorry, I didn't get “$what”, and there's nothing by that name on the screen. Say “VoiceType, help” for ideas.", "warn")
        } else {
            tell(ctx, "I couldn't find $what on this screen.", "warn")
        }
    }

    private fun hold(ctx: Context, s: JSONObject, done: () -> Unit) = withService(ctx) { svc ->
        val root = svc.rootInActiveWindow
        val what = s.optString("what")
        val node = when {
            root == null -> null
            s.optBoolean("last") -> Screen.mainList(root)?.let { Screen.items(it).lastOrNull() }
            else -> Screen.find(root, strings(s, "labels"), s.optBoolean("fuzzy", true), screenH(ctx))
        }
        if (node == null) {
            queue.clear()
            tell(ctx, "I couldn't find $what on this screen.", "warn")
            return@withService
        }
        val ms = s.optLong("ms", 900)
        if (ms == 0L) {
            // a voice note records while its button is held down; one held touch lasts 10 seconds
            Screen.hold(svc, node, 10_000)
            tell(ctx, "Recording for 10 seconds.")
            return@withService
        }
        Screen.hold(svc, node, ms)
        main.postDelayed(done, 900)
    }

    private fun pickItem(ctx: Context, n: Int, done: () -> Unit) = withService(ctx) { svc ->
        val list = svc.rootInActiveWindow?.let { Screen.mainList(it) }
        val items = list?.let { Screen.items(it) }.orEmpty()
        val item = if (n < 0) items.lastOrNull() else items.getOrNull(n - 1)
        if (item == null) {
            queue.clear()
            tell(ctx, if (items.isEmpty()) "I can't see a list here." else "There are only ${items.size} on the screen.", "warn")
            return@withService
        }
        val target = Screen.clickable(item) ?: Screen.all(item).firstOrNull { it.isClickable } ?: item
        Screen.tap(svc, target)
        val l = Screen.label(item).take(80)
        tell(ctx, if (l.isNotEmpty()) "Opened $l." else "Done.", then = { main.postDelayed(done, 600) })
    }

    /** After "delete": the app's own question, read out, answered by voice. */
    private fun readChoices(ctx: Context) = withService(ctx) { svc ->
        val root = svc.rootInActiveWindow ?: return@withService
        val buttons = Screen.dialogButtons(root, screenH(ctx)).map { Screen.label(it) }
        if (buttons.isEmpty()) {
            tell(ctx, "Done.")
            return@withService
        }
        wait(Waiting.Buttons(buttons), 30)
        tell(ctx, "It asks: ${buttons.joinToString(", or ")}. Which one?")
    }

    private fun buttonAnswer(ctx: Context, w: Waiting.Buttons, phrase: String) {
        val said = Screen.norm(phrase).removePrefix("voicetype ").removePrefix("voice type ")
        val labels = w.labels
        val exact = labels.firstOrNull { Screen.norm(it) == said }
        val choice = exact ?: run {
            val options = JSONArray(labels.mapIndexed { i, l -> JSONObject().put("id", i).put("name", l).put("nicknames", JSONArray()) })
            val m = core(JSONObject().put("op", "match").put("name", said).put("contacts", options))
            val ids = m?.optJSONArray("matches")?.let { a -> (0 until a.length()).map { a.getJSONObject(it).getInt("id") } }.orEmpty()
            when {
                ids.size == 1 -> labels[ids[0]]
                else -> {
                    val a = core(JSONObject().put("op", "answer").put("phrase", phrase))
                    when (a?.optString("answer")) {
                        "cancel" -> labels.firstOrNull { Screen.norm(it) in setOf("cancel", "no", "close", "not now") } ?: "cancel"
                        "pick" -> labels.getOrNull(a.optInt("n") - 1)
                        "yes" -> labels.filter { Screen.norm(it) !in setOf("cancel", "no", "close", "not now") }.singleOrNull()
                        else -> null
                    }
                }
            }
        }
        if (choice == null) {
            tell(ctx, "Say one of: ${labels.joinToString(", ")}.")
            wait(w, 30)
            return
        }
        reset()
        val svc = TypingService.instance ?: return
        val node = svc.rootInActiveWindow?.let { Screen.find(it, listOf(choice), false, screenH(ctx)) }
        if (node == null) {
            if (choice == "cancel") svc.performGlobalAction(AccessibilityService.GLOBAL_ACTION_BACK)
            tell(ctx, if (choice == "cancel") "Cancelled." else "That choice is gone from the screen.")
            return
        }
        Screen.tap(svc, node)
        tell(ctx, "$choice.")
    }

    private fun media(ctx: Context, key: String, done: () -> Unit) {
        val am = ctx.getSystemService(AudioManager::class.java) ?: return
        val code = when (key) {
            "next" -> KeyEvent.KEYCODE_MEDIA_NEXT
            "previous" -> KeyEvent.KEYCODE_MEDIA_PREVIOUS
            else -> KeyEvent.KEYCODE_MEDIA_PLAY_PAUSE
        }
        // a video app with nothing registered for media keys: tap its play/pause button instead
        val active = am.isMusicActive
        am.dispatchMediaKeyEvent(KeyEvent(KeyEvent.ACTION_DOWN, code))
        am.dispatchMediaKeyEvent(KeyEvent(KeyEvent.ACTION_UP, code))
        if (key == "play_pause") {
            main.postDelayed({
                if (am.isMusicActive == active && kept(ctx) == null) {
                    press(ctx, JSONObject().put("labels", JSONArray(listOf("pause", "play", "pause video", "play video", "resume"))).put("what", "Play or pause"), done)
                } else done()
            }, 500)
        } else done()
    }

    private fun volume(ctx: Context, dir: String, done: () -> Unit) {
        val am = ctx.getSystemService(AudioManager::class.java) ?: return
        val how = when (dir) {
            "up" -> AudioManager.ADJUST_RAISE
            "down" -> AudioManager.ADJUST_LOWER
            "mute" -> AudioManager.ADJUST_MUTE
            else -> AudioManager.ADJUST_UNMUTE
        }
        repeat(if (dir == "up" || dir == "down") 2 else 1) {
            am.adjustStreamVolume(AudioManager.STREAM_MUSIC, how, AudioManager.FLAG_SHOW_UI)
        }
        done()
    }

    private fun search(ctx: Context, text: String, quiet: Boolean, done: () -> Unit) = withService(ctx) { svc ->
        // results take a moment to show
        val searched = { if (quiet) main.postDelayed(done, 1500) else tell(ctx, "Searching for $text.", then = done) }
        fun typeIt(): Boolean {
            val root = svc.rootInActiveWindow ?: return false
            val box = svc.focusedInput() ?: Screen.firstEditable(root) ?: return false
            box.performAction(AccessibilityNodeInfo.ACTION_FOCUS)
            val args = Bundle().apply { putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE, text) }
            if (!box.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT, args)) return false
            if (Build.VERSION.SDK_INT >= 30) {
                box.performAction(AccessibilityNodeInfo.AccessibilityAction.ACTION_IME_ENTER.id)
            }
            return true
        }
        val root = svc.rootInActiveWindow
        val box = svc.focusedInput()
        if (box != null && typeIt()) {
            searched()
            return@withService
        }
        val searchBtn = root?.let { Screen.find(it, listOf("search", "search or type", "search here", "search youtube", "search bar", "find"), true, screenH(ctx)) }
        if (searchBtn != null) Screen.tap(svc, searchBtn)
        main.postDelayed({
            if (typeIt()) searched()
            else tell(ctx, "I couldn't find a search box here.", "warn")
        }, 900)
    }

    private fun downloads(ctx: Context, done: () -> Unit) {
        val ok = runCatching {
            starter(ctx).startActivity(Intent(DownloadManager.ACTION_VIEW_DOWNLOADS).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        }.isSuccess
        if (ok) tell(ctx, "Your downloads.", then = done)
        else {
            val res = core(JSONObject().put("op", "parse").put("phrase", "voicetype open files"))
            res?.optJSONArray("steps")?.optJSONObject(0)?.let { open(ctx, it, done) }
        }
    }

    private fun openFile(ctx: Context, done: () -> Unit) = withService(ctx) { svc ->
        val root = svc.rootInActiveWindow
        val file = root?.let { Screen.lastFile(it) }
        if (file != null) {
            Screen.tap(svc, file)
            tell(ctx, "Opening ${Screen.label(file).take(60)}.", then = done)
        } else {
            press(ctx, JSONObject().put("labels", JSONArray(listOf("open", "view", "open document", "open file", "document"))).put("what", "the file"), done)
        }
    }

    // ---- help with what the rules don't cover ------------------------------------------------------------

    /**
     * Something VoiceType didn't understand: pass it to the phone's assistant (Breeno) when that's
     * switched on. Never from a private app, and never a request about money or passwords.
     * False means nothing took it.
     */
    private fun help(ctx: Context): Boolean {
        val request = asked.trim()
        if (request.isEmpty()) return false
        val p = Prefs(ctx)
        if (p.helper == "model" && Llm.ready(ctx)) {
            think(ctx, request)
            return true
        }
        if (p.helper != "assistant") return false
        val a = PhoneAssistant.chosen(ctx) ?: return false
        val here = currentApp(ctx)
        if (Privacy.app(ctx, here) != null || Privacy.phrase(request) != null) {
            tell(ctx, "That's to do with money or passwords, so I won't pass it on to ${a.name}.", "warn")
            return true
        }
        tell(ctx, if (a.text) "Asking ${a.name}." else "Opening ${a.name}. Say it again once it's listening.") {
            if (!PhoneAssistant.handOver(ctx, a, request)) tell(ctx, "${a.name} wouldn't open.", "warn")
        }
        return true
    }

    /** The names on the screen's buttons, for the model: short labels only, never typed text. */
    private fun buttons(root: AccessibilityNodeInfo): List<String> {
        val out = LinkedHashSet<String>()
        for (n in Screen.all(root, 800)) {
            if (n.isEditable || n.isPassword || !n.isClickable) continue
            val l = Screen.label(n).ifEmpty { Screen.all(n, 6).map { Screen.label(it) }.firstOrNull { it.isNotEmpty() }.orEmpty() }
            if (l.isEmpty() || l.length > 40 || l.count { it.isDigit() } > 2) continue
            out += l.replace(Regex("\\s+"), " ")
            if (out.size >= 50) break
        }
        return out.toList()
    }

    private fun promptFor(ctx: Context, request: String, withScreen: Boolean): JSONObject? {
        val root = if (withScreen) TypingService.instance?.rootInActiveWindow else null
        val pkg = root?.packageName?.toString()?.takeUnless { TypingService.ignored(ctx, it) }
        val app = if (pkg != null) JSONObject().put("pkg", pkg).put("name", appName(ctx, pkg)) else JSONObject()
        return core(
            JSONObject().put("op", "llm_prompt").put("phrase", request).put("app", app)
                .put("screen", JSONArray(if (pkg != null && root != null) buttons(root) else emptyList<String>()))
                .put("learned", Learner.learned(ctx))
                .put("history", Learner.history(ctx)),
        )
    }

    /** Gets the model ready while you start talking, so the first request isn't slow. */
    fun warm(ctx: Context) {
        if (Prefs(ctx).helper != "model" || !Llm.ready(ctx)) return
        promptFor(ctx, "", withScreen = false)?.let { Llm.warm(ctx, it) }
    }

    /** Asks the downloaded model, then checks its guess with you before doing anything. */
    private fun think(ctx: Context, request: String) {
        kept(ctx)?.let { why ->
            tell(ctx, Privacy.refusal(why), "warn")
            return
        }
        if (Privacy.phrase(request) != null) {
            tell(ctx, "That's to do with money or passwords, so I'll leave it to you.", "warn")
            return
        }
        val prompt = promptFor(ctx, request, withScreen = true) ?: return
        Dictation.show("cmd", "Thinking…")
        Llm.ask(ctx, prompt) { out ->
            val res = out?.let { core(JSONObject().put("op", "llm_steps").put("output", it)) }
            val steps = res?.optJSONArray("steps")
            if (res?.optBoolean("ok") != true || steps == null || steps.length() == 0) {
                tell(ctx, "Sorry, I didn't get that. Say “VoiceType, help” to hear what I can do.", "warn")
                return@ask
            }
            val only = steps.optJSONObject(0)
            if (steps.length() == 1 && only?.optString("do") == "say") {
                tell(ctx, only.optString("text"))
                return@ask
            }
            ask(ctx, "I think you want me to ${res.optString("describe")}. Say yes or no.") {
                Learner.remember(ctx, request, steps)
                run(ctx, steps)
            }
        }
    }

    private fun learn(ctx: Context, days: Int, done: () -> Unit) {
        when {
            days <= 0 -> {
                Learner.stop(ctx)
                tell(ctx, "OK, I've stopped learning.", then = done)
            }
            !Llm.ready(ctx) -> {
                tell(ctx, "Learning goes with the downloaded model. Set it up under Smarter understanding in VoiceType.", "warn")
                MainActivity.open(ctx, "helper")
            }
            else -> {
                Learner.start(ctx, days)
                val span = when (days) { 1 -> "a day"; 7 -> "a week"; else -> "$days days" }
                tell(ctx, "OK, I'll learn how you use your phone for $span. I never look at banking, payment or password apps.", then = done)
            }
        }
    }

    // ---- private apps ------------------------------------------------------------------------------------

    /** "VoiceType, keep out of this app" and "you can use this app again". */
    private fun privateApp(ctx: Context, on: Boolean, done: () -> Unit) {
        val pkg = currentApp(ctx)
        if (pkg == null) {
            tell(ctx, "Open the app first, then say it again.", "warn")
            return
        }
        val name = appName(ctx, pkg)
        val p = Prefs(ctx)
        val built = Privacy.builtIn(ctx, pkg)
        when {
            on && built != null -> tell(ctx, "VoiceType already keeps out of $name.", then = done)
            on -> {
                p.setPrivate(pkg, name, true)
                MainActivity.refresh()
                tell(ctx, "OK. VoiceType will keep out of $name.", then = done)
            }
            built != null -> tell(ctx, "$name stays private. VoiceType always keeps out of ${if (built == Privacy.PASSWORDS) "password" else "banking and money"} apps.", "warn")
            pkg in p.privateApps() -> {
                p.setPrivate(pkg, name, false)
                MainActivity.refresh()
                tell(ctx, "OK, VoiceType can use $name again.", then = done)
            }
            else -> tell(ctx, "$name isn't on your private list.", then = done)
        }
    }

    // ---- the rest ----------------------------------------------------------------------------------------

    private fun open(ctx: Context, s: JSONObject, done: () -> Unit) {
        val pm = ctx.packageManager
        val pkgs = s.optJSONArray("packages")?.let { a -> (0 until a.length()).map { a.optString(it) } }.orEmpty()
        val asked = s.optString("app")
        val launch = pkgs.firstNotNullOfOrNull { pm.getLaunchIntentForPackage(it) } ?: findApp(ctx, asked)
        val name = s.optString("name").ifEmpty { asked }
        val pkg = launch?.`package` ?: launch?.component?.packageName
        Privacy.app(ctx, pkg)?.let { why ->
            queue.clear()
            val label = appName(ctx, pkg!!)
            tell(ctx, when (why) {
                Privacy.YOURS -> "You asked me to keep out of $label, so I won't open it."
                Privacy.PASSWORDS -> "$label keeps passwords, so I won't open it. VoiceType keeps out of password apps."
                else -> "$label is a money app, so I won't open it. VoiceType keeps out of banking and payment apps."
            }, "warn")
            return
        }
        if (launch == null) {
            val url = s.optString("url").takeIf { it.startsWith("https://") }
            if (url != null && runCatching {
                    starter(ctx).startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
                }.isSuccess
            ) {
                tell(ctx, "$name isn't installed, so I opened its website.") { main.postDelayed({ next(ctx) }, 1500) }
                return
            }
            // "open comments", "open settings" inside an app: something on the screen by that name
            if (TypingService.instance?.rootInActiveWindow != null) {
                press(ctx, JSONObject().put("labels", JSONArray().put(asked)).put("what", asked).put("fuzzy", true).put("guess", true), done)
                return
            }
            queue.clear()
            tell(ctx, "I couldn't find $name on this phone.", "warn")
            return
        }
        starter(ctx).startActivity(launch.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        tell(ctx, "Opening $name.") { main.postDelayed({ next(ctx) }, 800) }
    }

    /** An app by the name on its icon, for apps VoiceType doesn't know by heart. */
    private fun findApp(ctx: Context, name: String): Intent? {
        val pm = ctx.packageManager
        val want = Contacts.sayable(name).lowercase()
        if (want.isEmpty()) return null
        val main = Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER)
        val apps = runCatching { pm.queryIntentActivities(main, 0) }.getOrDefault(emptyList())
        val hit = apps.firstOrNull { it.loadLabel(pm).toString().lowercase() == want }
            ?: apps.firstOrNull { it.loadLabel(pm).toString().lowercase().startsWith(want) }
            ?: return null
        return pm.getLaunchIntentForPackage(hit.activityInfo.packageName)
    }

    private fun readNotes(ctx: Context, done: () -> Unit) {
        val notes = Prefs(ctx).notes()
        if (notes.length() == 0) {
            tell(ctx, "You don't have any notes yet. Say “VoiceType, take a note” and then the note.", then = done)
            return
        }
        val n = notes.length()
        val newest = (n - 1 downTo maxOf(0, n - 5)).map { notes.getJSONObject(it).optString("text") }
        val head = if (n == 1) "You have one note." else if (n > 5) "You have $n notes. The newest five:" else "You have $n notes."
        tell(ctx, "$head " + newest.mapIndexed { i, t -> "${i + 1}: $t." }.joinToString(" "), then = done)
    }

    private fun battery(ctx: Context, done: () -> Unit) {
        val bm = ctx.getSystemService(BatteryManager::class.java)
        val pct = bm?.getIntProperty(BatteryManager.BATTERY_PROPERTY_CAPACITY) ?: -1
        val charging = bm?.isCharging == true
        if (pct < 0) tell(ctx, "The phone didn't say how much battery is left.", then = done)
        else tell(ctx, "Battery is at $pct percent${if (charging) " and charging" else ""}.", then = done)
    }
}
