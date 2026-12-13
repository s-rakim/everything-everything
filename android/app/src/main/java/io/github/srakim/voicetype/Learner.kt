package io.github.srakim.voicetype

import android.accessibilityservice.AccessibilityServiceInfo
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.os.Handler
import android.os.Looper
import android.util.Log
import android.view.accessibility.AccessibilityEvent
import org.json.JSONObject
import java.io.File
import java.util.Calendar

/**
 * For a day, three days or a week after the model arrives (or when you ask), VoiceType notes
 * how you use the phone so the model understands you better: which apps you open and at what
 * hour, the buttons you tap and in what order, and who you talk to in which app.
 *
 * What it never notes: anything you type, notifications, message text, numbers, and anything
 * at all from private apps (banks, money, passwords, your own list) or private screens
 * (passwords, PINs, codes, money details, the lock screen). It's kept on the phone, outside
 * backups, and "Forget everything" deletes it.
 */
object Learner {
    private val main = Handler(Looper.getMainLooper())
    private const val CHANNEL = "learning"
    private const val NOTE_ID = 7
    private var data: JSONObject? = null
    private var dirty = false
    private var lastApp: String? = null
    private var lastTap: Pair<String, Long>? = null
    private var people: Pair<Long, List<String>>? = null
    private var screenOk: Triple<String, Long, Boolean>? = null
    private val save = Runnable { flush() }
    private val end = Runnable { stopIfDone() }

    private fun file(ctx: Context) = File(ctx.noBackupFilesDir, "learned.json")
    private fun historyFile(ctx: Context) = File(ctx.noBackupFilesDir, "history.json")

    fun on(ctx: Context): Boolean = Prefs(ctx).learnUntil > System.currentTimeMillis() && Llm.installed(ctx) != null

    fun learned(ctx: Context): JSONObject {
        data?.let { return it }
        val d = runCatching { JSONObject(file(ctx).readText()) }.getOrElse { JSONObject() }
        data = d
        return d
    }

    fun start(ctx: Context, days: Int) {
        val p = Prefs(ctx)
        p.learnUntil = System.currentTimeMillis() + days * 86_400_000L
        update(ctx)
        Log.i(LOG_TAG, "learning for $days days")
    }

    fun stop(ctx: Context) {
        Prefs(ctx).learnUntil = 0
        update(ctx)
        flush()
    }

    fun forget(ctx: Context) {
        data = JSONObject()
        dirty = false
        file(ctx).delete()
        historyFile(ctx).delete()
        Log.i(LOG_TAG, "learning forgotten")
    }

    /** Turns tap watching on or off and shows or clears the notice, to match the settings. */
    fun update(ctx: Context) {
        val learning = on(ctx)
        TypingService.instance?.let { svc ->
            runCatching {
                val info = svc.serviceInfo ?: return@runCatching
                val want = if (learning) info.eventTypes or AccessibilityEvent.TYPE_VIEW_CLICKED
                else info.eventTypes and AccessibilityEvent.TYPE_VIEW_CLICKED.inv()
                if (want != info.eventTypes) {
                    info.eventTypes = want
                    svc.serviceInfo = info
                }
            }
        }
        notice(ctx, learning)
        main.removeCallbacks(end)
        if (learning) main.postDelayed(end, (Prefs(ctx).learnUntil - System.currentTimeMillis()).coerceIn(1000, 3_600_000))
        MainActivity.learningChanged()
    }

    private fun stopIfDone() {
        val ctx = TypingService.instance ?: return
        update(ctx)
        if (!on(ctx)) flush()
    }

    private fun notice(ctx: Context, show: Boolean) {
        val nm = ctx.getSystemService(NotificationManager::class.java) ?: return
        if (!show) {
            nm.cancel(NOTE_ID)
            return
        }
        if (nm.getNotificationChannel(CHANNEL) == null) {
            nm.createNotificationChannel(NotificationChannel(CHANNEL, "Learning", NotificationManager.IMPORTANCE_LOW))
        }
        val open = PendingIntent.getActivity(
            ctx, 7,
            Intent(ctx, MainActivity::class.java).putExtra("section", "helper").addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
        )
        val until = java.text.DateFormat.getDateTimeInstance(java.text.DateFormat.MEDIUM, java.text.DateFormat.SHORT)
            .format(java.util.Date(Prefs(ctx).learnUntil))
        val n = Notification.Builder(ctx, CHANNEL)
            .setSmallIcon(R.drawable.ic_notify)
            .setContentTitle("VoiceType is learning how you use your phone")
            .setContentText("Until $until. Never banking, payment or password apps. Tap to stop.")
            .setOngoing(true)
            .setContentIntent(open)
            .build()
        runCatching { nm.notify(NOTE_ID, n) }
    }

    // ---- what it notes -------------------------------------------------------------------------------

    private fun obj(parent: JSONObject, key: String): JSONObject =
        parent.optJSONObject(key) ?: JSONObject().also { parent.put(key, it) }

    private fun bump(o: JSONObject, key: String) {
        o.put(key, o.optInt(key) + 1)
    }

    private fun changed() {
        dirty = true
        main.removeCallbacks(save)
        main.postDelayed(save, 30_000)
    }

    private fun flush() {
        val ctx = TypingService.instance ?: return
        val d = data ?: return
        if (!dirty) return
        dirty = false
        val text = d.toString()
        Thread { runCatching { file(ctx).writeText(text) } }.start()
    }

    /** An app came to the front. */
    fun opened(ctx: Context, pkg: String) {
        if (!on(ctx) || pkg == lastApp) return
        lastApp = pkg
        if (Privacy.app(ctx, pkg) != null) return
        val apps = obj(learned(ctx), "apps")
        val a = obj(apps, pkg)
        if (!a.has("name")) {
            a.put("name", runCatching { ctx.packageManager.getApplicationLabel(ctx.packageManager.getApplicationInfo(pkg, 0)).toString() }.getOrDefault(pkg))
        }
        bump(a, "opens")
        val hours = a.optJSONArray("hours") ?: org.json.JSONArray(List(24) { 0 }).also { a.put("hours", it) }
        val h = Calendar.getInstance().get(Calendar.HOUR_OF_DAY)
        hours.put(h, hours.optInt(h) + 1)
        changed()
    }

    /** Is the screen this tap was on a private one? Checked once a second at most. */
    private fun privateScreen(svc: TypingService, pkg: String): Boolean {
        val now = System.currentTimeMillis()
        screenOk?.let { (p, at, ok) -> if (p == pkg && now - at < 1500) return !ok }
        val root = svc.rootInActiveWindow
        val bad = root == null || root.packageName?.toString() != pkg || Privacy.screen(svc, root) != null
        screenOk = Triple(pkg, now, !bad)
        return bad
    }

    private fun contactNames(ctx: Context): List<String> {
        val now = System.currentTimeMillis()
        people?.let { (at, names) -> if (now - at < 600_000) return names }
        val names = runCatching {
            val all = Contacts.all(ctx)
            (0 until all.length()).map { Contacts.sayable(all.getJSONObject(it).optString("name")) }.filter { it.length >= 2 }
        }.getOrDefault(emptyList()).sortedByDescending { it.length }
        people = now to names
        return names
    }

    /** Something was tapped. Only its short name is kept, and only on screens that aren't private. */
    fun tapped(svc: TypingService, event: AccessibilityEvent) {
        if (!on(svc)) return
        val pkg = event.packageName?.toString() ?: return
        if (TypingService.ignored(svc, pkg) || Privacy.app(svc, pkg) != null) return
        val src = event.source
        if (src != null && (src.isPassword || src.isEditable)) return
        val label = (event.contentDescription?.toString()?.takeIf { it.isNotBlank() }
            ?: event.text.joinToString(" ").takeIf { it.isNotBlank() }
            ?: src?.let { Screen.label(it) })?.trim()?.replace(Regex("\\s+"), " ") ?: return
        if (label.isEmpty() || privateScreen(svc, pkg)) return
        val d = learned(svc)
        // a chat or contact in a list: note who, not what the row says
        val low = Contacts.sayable(label).lowercase()
        contactNames(svc).firstOrNull { n -> low == n.lowercase() || low.startsWith(n.lowercase() + " ") }?.let { name ->
            bump(obj(obj(d, "people"), pkg), name)
            changed()
            return
        }
        // buttons only: short, and no numbers (amounts, codes, phone numbers)
        if (label.length > 30 || label.count { it.isDigit() } > 2 || label.split(' ').size > 4) return
        bump(obj(obj(d, "taps"), pkg), label)
        val now = System.currentTimeMillis()
        lastTap?.let { (prev, at) ->
            if (now - at < 20_000 && prev.substringBefore('|') == pkg) bump(obj(obj(d, "paths"), pkg), "${prev.substringAfter('|')}>$label")
        }
        lastTap = "$pkg|$label" to now
        changed()
    }

    /** VoiceType made a call for you through an app. */
    fun called(ctx: Context, pkg: String, name: String) {
        if (!on(ctx) || Privacy.app(ctx, pkg) != null || name.isBlank()) return
        bump(obj(obj(learned(ctx), "calls"), pkg), name)
        changed()
    }

    // ---- requests the model got right ------------------------------------------------------------------

    fun history(ctx: Context): org.json.JSONArray =
        runCatching { org.json.JSONArray(historyFile(ctx).readText()) }.getOrElse { org.json.JSONArray() }

    /** A guess you said yes to: kept (the last 60) as an example for next time. */
    fun remember(ctx: Context, say: String, steps: org.json.JSONArray) {
        val h = history(ctx)
        val kept = org.json.JSONArray()
        for (i in maxOf(0, h.length() - 59) until h.length()) {
            val e = h.optJSONObject(i) ?: continue
            if (e.optString("say") != say) kept.put(e)
        }
        kept.put(JSONObject().put("say", say).put("steps", steps))
        runCatching { historyFile(ctx).writeText(kept.toString()) }
    }

    /** For the home screen: {on, until, lines, words}. */
    fun status(ctx: Context): JSONObject {
        val lines = runCatching {
            JSONObject(Core.assistant(JSONObject().put("op", "profile").put("learned", learned(ctx)).toString())).optJSONArray("lines")
        }.getOrNull() ?: org.json.JSONArray()
        return JSONObject()
            .put("on", on(ctx))
            .put("until", Prefs(ctx).learnUntil)
            .put("lines", lines)
            .put("words", Prefs(ctx).aliases())
    }
}
