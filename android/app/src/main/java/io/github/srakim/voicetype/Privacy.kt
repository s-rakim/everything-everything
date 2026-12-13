package io.github.srakim.voicetype

import android.app.KeyguardManager
import android.content.Context
import android.content.Intent
import android.view.accessibility.AccessibilityNodeInfo
import org.json.JSONArray
import org.json.JSONObject
import java.util.concurrent.ConcurrentHashMap

/**
 * Where VoiceType never goes: banking, money and payment apps, password managers and
 * authenticators, any screen showing a password, PIN, card number or one-time code, the
 * phone while it's locked, and apps you add yourself. The rules are in core/src/privacy.rs.
 *
 * Everything that types, reads the screen, taps, learns or asks a model checks here first.
 * The built-in list can't be switched off; your own additions can be taken back.
 */
object Privacy {
    const val MONEY = "money"
    const val PASSWORDS = "passwords"
    const val SECRET = "secret"
    const val YOURS = "yours"

    private val apps = ConcurrentHashMap<String, String>()

    private fun ask(req: JSONObject): String? = runCatching {
        val res = JSONObject(Core.assistant(req.put("op", "private").toString()))
        if (res.optBoolean("private")) res.optString("why", SECRET) else null
    }.getOrNull()

    private fun label(ctx: Context, pkg: String): String = runCatching {
        val pm = ctx.packageManager
        pm.getApplicationLabel(pm.getApplicationInfo(pkg, 0)).toString()
    }.getOrDefault("")

    /** Built in: is this a money or password app? Doesn't count the ones you added. */
    fun builtIn(ctx: Context, pkg: String): String? {
        apps[pkg]?.let { return it.ifEmpty { null } }
        val why = ask(JSONObject().put("pkg", pkg).put("label", label(ctx, pkg)))
        apps[pkg] = why.orEmpty()
        return why
    }

    /** Why VoiceType keeps out of this app, or null if it may use it. */
    fun app(ctx: Context, pkg: String?): String? {
        if (pkg.isNullOrEmpty()) return null
        if (pkg in Prefs(ctx).privateApps()) return YOURS
        return builtIn(ctx, pkg)
    }

    fun locked(ctx: Context): Boolean =
        ctx.getSystemService(KeyguardManager::class.java)?.isKeyguardLocked == true

    private fun describe(n: AccessibilityNodeInfo): JSONObject {
        val o = JSONObject().put("t", Screen.label(n).take(400))
        if (n.isPassword) o.put("p", true)
        if (n.isEditable) o.put("e", true)
        n.viewIdResourceName?.let { o.put("i", it) }
        if (android.os.Build.VERSION.SDK_INT >= 26) n.hintText?.let { o.put("h", it.toString().take(200)) }
        return o
    }

    /** Hosts USSD menus (*334# for M-PESA and the like) as well as ordinary phone screens. */
    private const val USSD = "com.android.phone"

    /** Why VoiceType keeps off this screen: its app, the lock screen, or a secret on it. */
    fun screen(ctx: Context, root: AccessibilityNodeInfo?): String? {
        if (root == null) return null
        val pkg = root.packageName?.toString()
        app(ctx, pkg)?.let { return it }
        if (locked(ctx)) return SECRET
        val nodes = JSONArray()
        for (n in Screen.all(root, 600)) {
            if (n.isPassword) return SECRET
            // a USSD menu waiting for a reply
            if (pkg == USSD && n.isEditable) return MONEY
            if (n.isEditable || Screen.label(n).isNotEmpty()) nodes.put(describe(n))
        }
        return ask(JSONObject().put("nodes", nodes))
    }

    /** Why VoiceType won't type into this box: its app, or it's for a password, PIN or code. */
    fun input(ctx: Context, node: AccessibilityNodeInfo): String? {
        app(ctx, node.packageName?.toString())?.let { return it }
        if (node.isPassword) return SECRET
        if (node.packageName?.toString() == USSD) return MONEY
        return ask(JSONObject().put("input", describe(node)))
    }

    /** A request about money or passwords, which VoiceType won't pass on to another assistant. */
    fun phrase(text: String): String? = ask(JSONObject().put("phrase", text))

    /** What to say when VoiceType keeps out. */
    fun refusal(why: String, typing: Boolean = false): String = when (why) {
        MONEY -> "That's a banking or money app, so VoiceType keeps out of it."
        PASSWORDS -> "That's a password app, so VoiceType keeps out of it."
        YOURS -> "You asked VoiceType to keep out of this app."
        else -> if (typing) "VoiceType doesn't type passwords, PINs or codes. Type it yourself so no one hears it."
        else "There's a password, PIN, code or money detail on this screen, so VoiceType is keeping out."
    }

    /** Installed apps the built-in rules cover, to show which are kept private: [{pkg, name, why}]. */
    fun found(ctx: Context): JSONArray {
        val pm = ctx.packageManager
        val main = Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER)
        val out = JSONArray()
        val seen = HashSet<String>()
        runCatching { pm.queryIntentActivities(main, 0) }.getOrDefault(emptyList())
            .sortedBy { it.loadLabel(pm).toString().lowercase() }
            .forEach { ri ->
                val pkg = ri.activityInfo.packageName
                if (!seen.add(pkg)) return@forEach
                val why = builtIn(ctx, pkg) ?: return@forEach
                // the SIM menu is named after the network ("Safaricom"), which reads oddly here
                val label = ri.loadLabel(pm).toString()
                val name = if (pkg.split('.').contains("stk")) "SIM menu ($label)" else label
                out.put(JSONObject().put("pkg", pkg).put("name", name).put("why", why))
            }
        return out
    }

    /** Every app with an icon, for picking ones to keep private: [{pkg, name, auto}]. */
    fun installed(ctx: Context): JSONArray {
        val pm = ctx.packageManager
        val main = Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER)
        val out = JSONArray()
        val seen = HashSet<String>()
        runCatching { pm.queryIntentActivities(main, 0) }.getOrDefault(emptyList())
            .sortedBy { it.loadLabel(pm).toString().lowercase() }
            .forEach { ri ->
                val pkg = ri.activityInfo.packageName
                if (pkg == ctx.packageName || !seen.add(pkg)) return@forEach
                out.put(JSONObject().put("pkg", pkg).put("name", ri.loadLabel(pm).toString()).put("auto", builtIn(ctx, pkg) != null))
            }
        return out
    }
}
