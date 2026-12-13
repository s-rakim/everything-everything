package io.github.srakim.voicetype

import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Handler
import android.os.Looper
import android.util.Log
import org.json.JSONArray
import org.json.JSONObject

/**
 * The phone's own assistant: Breeno on OPPO, OnePlus and realme phones, or whichever app answers
 * the assistant button elsewhere. VoiceType hands it the requests it doesn't understand itself.
 *
 * None of these assistants let other apps use their language model, so VoiceType can't ask
 * one what to tap the way it asks the downloaded model. It passes the request over, and the
 * assistant carries it out its own way. If the assistant takes text, the words go straight in;
 * if not, it opens listening and VoiceType lets go of the microphone so it can hear you.
 */
object PhoneAssistant {
    /** Breeno's package names across ColorOS versions. */
    private val BREENO = listOf("com.heytap.speechassist", "com.coloros.speechassist", "com.oplus.speechassist")

    data class Found(val pkg: String, val name: String, val text: Boolean, val breeno: Boolean) {
        fun json(): JSONObject = JSONObject().put("pkg", pkg).put("name", name).put("text", text).put("breeno", breeno)
    }

    private val main = Handler(Looper.getMainLooper())

    private fun installed(pm: PackageManager, pkg: String) = runCatching { pm.getApplicationInfo(pkg, 0) }.isSuccess

    private fun label(pm: PackageManager, pkg: String): String =
        runCatching { pm.getApplicationLabel(pm.getApplicationInfo(pkg, 0)).toString() }.getOrDefault(pkg)

    private fun handlers(pm: PackageManager, intent: Intent): List<String> =
        runCatching { pm.queryIntentActivities(intent, 0) }.getOrDefault(emptyList()).map { it.activityInfo.packageName }

    private fun takesText(pm: PackageManager, pkg: String): Boolean =
        handlers(pm, textIntent("", pkg, process = true)).isNotEmpty() || handlers(pm, textIntent("", pkg, process = false)).isNotEmpty()

    private fun textIntent(text: String, pkg: String, process: Boolean): Intent =
        if (process) Intent(Intent.ACTION_PROCESS_TEXT).setType("text/plain").setPackage(pkg)
            .putExtra(Intent.EXTRA_PROCESS_TEXT, text).putExtra(Intent.EXTRA_PROCESS_TEXT_READONLY, true)
        else Intent(Intent.ACTION_SEND).setType("text/plain").setPackage(pkg).putExtra(Intent.EXTRA_TEXT, text)

    /** The assistants on this phone, Breeno first. */
    fun find(ctx: Context): List<Found> {
        val pm = ctx.packageManager
        val pkgs = LinkedHashSet<String>()
        BREENO.filter { installed(pm, it) }.forEach { pkgs += it }
        handlers(pm, Intent(Intent.ACTION_ASSIST)).forEach { pkgs += it }
        handlers(pm, Intent(Intent.ACTION_VOICE_COMMAND)).forEach { pkgs += it }
        pkgs.remove(ctx.packageName)
        return pkgs.filter { Privacy.builtIn(ctx, it) == null }.map { pkg ->
            val name = label(pm, pkg)
            Found(pkg, name, takesText(pm, pkg), pkg in BREENO || name.contains("breeno", ignoreCase = true))
        }.sortedByDescending { it.breeno }
    }

    fun findJson(ctx: Context): JSONArray = JSONArray(find(ctx).map { it.json() })

    /** The one picked on the home screen, if it's still on the phone. */
    fun chosen(ctx: Context): Found? {
        val pkg = Prefs(ctx).assistantApp.ifEmpty { return null }
        return find(ctx).firstOrNull { it.pkg == pkg }
    }

    // ---- handing over ------------------------------------------------------------------------------

    @Volatile private var waitingFor: String? = null
    @Volatile private var appeared = false
    private val giveBack = Runnable { micBack() }

    /** Passes the request on. False if the assistant wouldn't open. */
    fun handOver(ctx: Context, a: Found, request: String): Boolean {
        val starter: Context = TypingService.instance ?: ctx
        val pm = ctx.packageManager
        if (a.text) {
            for (process in listOf(true, false)) {
                val intent = textIntent(request, a.pkg, process).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                if (handlers(pm, intent).isEmpty()) continue
                if (runCatching { starter.startActivity(intent) }.isSuccess) {
                    Log.i(LOG_TAG, "handed a request to the phone's assistant as text")
                    return true
                }
            }
        }
        // no way in for words: open it listening, and lend it the microphone
        val listen = listOf(Intent.ACTION_VOICE_COMMAND, Intent.ACTION_ASSIST).map { Intent(it).setPackage(a.pkg).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK) } +
            listOfNotNull(pm.getLaunchIntentForPackage(a.pkg)?.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        Dictation.lendMic(true)
        waitingFor = a.pkg
        appeared = false
        main.removeCallbacks(giveBack)
        main.postDelayed(giveBack, 25_000)
        for (intent in listen) {
            if (runCatching { starter.startActivity(intent) }.isSuccess) {
                Log.i(LOG_TAG, "opened the phone's assistant to listen")
                return true
            }
        }
        micBack()
        return false
    }

    /** Window changes from the typing service: once the assistant has come and gone, the mic comes back. */
    fun seen(pkg: String) {
        val w = waitingFor ?: return
        if (pkg == w) appeared = true
        else if (appeared && pkg != "com.android.systemui") main.postDelayed({ micBack() }, 800)
    }

    private fun micBack() {
        main.removeCallbacks(giveBack)
        if (waitingFor == null) return
        waitingFor = null
        appeared = false
        Dictation.lendMic(false)
    }
}
