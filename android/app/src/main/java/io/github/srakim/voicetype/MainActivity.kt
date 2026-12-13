package io.github.srakim.voicetype

import android.Manifest
import android.annotation.SuppressLint
import android.app.Activity
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Color
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.provider.Settings
import android.speech.RecognitionSupport
import android.speech.RecognitionSupportCallback
import android.speech.RecognizerIntent
import android.speech.SpeechRecognizer
import android.view.View
import android.view.WindowInsets
import android.webkit.JavascriptInterface
import android.webkit.WebResourceRequest
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.FrameLayout
import android.widget.Toast
import org.json.JSONArray
import org.json.JSONObject
import java.util.Locale

/** The app's one screen: setup, settings, dictionary and the command list (ui/android/home.ts). */
class MainActivity : Activity() {

    companion object {
        @Volatile
        private var current: MainActivity? = null

        fun open(context: Context, section: String) {
            context.startActivity(
                Intent(context, MainActivity::class.java)
                    .putExtra("section", section)
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP),
            )
        }

        fun refresh() {
            current?.event(JSONObject().put("type", "status"))
        }

        fun notesChanged() {
            current?.event(JSONObject().put("type", "notes-changed"))
        }

        fun dictionaryChanged() {
            current?.event(JSONObject().put("type", "dictionary-changed"))
        }

        fun learningChanged() {
            current?.event(JSONObject().put("type", "learning"))
        }

        fun modelChanged() {
            current?.event(JSONObject().put("type", "model"))
        }

        private const val PICK_MODEL = 41
    }

    private val main = Handler(Looper.getMainLooper())
    private lateinit var web: WebView
    private lateinit var prefs: Prefs
    private var ready = false

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        prefs = Prefs(this)

        web = WebView(this)
        web.setBackgroundColor(Color.TRANSPARENT)
        web.settings.javaScriptEnabled = true
        web.settings.allowFileAccess = false
        web.settings.allowContentAccess = false
        web.webViewClient = object : WebViewClient() {
            override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean = true

            override fun onPageFinished(view: WebView, url: String) {
                ready = true
            }
        }
        web.addJavascriptInterface(Bridge(), "VT")

        val root = FrameLayout(this)
        root.setBackgroundColor(Color.parseColor("#E9F0F9"))
        root.addView(web, FrameLayout.LayoutParams(FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT))
        root.setOnApplyWindowInsetsListener { v, insets ->
            if (Build.VERSION.SDK_INT >= 30) {
                val bars = insets.getInsets(WindowInsets.Type.systemBars() or WindowInsets.Type.ime())
                v.setPadding(bars.left, bars.top, bars.right, bars.bottom)
            } else {
                @Suppress("DEPRECATION")
                v.setPadding(insets.systemWindowInsetLeft, insets.systemWindowInsetTop, insets.systemWindowInsetRight, insets.systemWindowInsetBottom)
            }
            insets
        }
        setContentView(root)
        edgeToEdge() // after setContentView: before it the window has no decor, and its insets controller throws

        val section = intent.getStringExtra("section")
        web.loadUrl("file:///android_asset/ui/home.html" + if (section != null) "?section=$section" else "")
        current = this
    }

    /** Draw under the status and navigation bars on every Android version, and pad for them ourselves. */
    @Suppress("DEPRECATION")
    private fun edgeToEdge() {
        window.statusBarColor = Color.TRANSPARENT
        window.navigationBarColor = Color.TRANSPARENT
        if (Build.VERSION.SDK_INT >= 30) {
            window.setDecorFitsSystemWindows(false)
            window.insetsController?.setSystemBarsAppearance(
                android.view.WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS or
                    android.view.WindowInsetsController.APPEARANCE_LIGHT_NAVIGATION_BARS,
                android.view.WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS or
                    android.view.WindowInsetsController.APPEARANCE_LIGHT_NAVIGATION_BARS,
            )
        } else {
            window.decorView.systemUiVisibility = View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN or
                View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION or
                View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR or
                View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR
        }
    }

    @Deprecated("Activity results, kept simple")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        super.onActivityResult(requestCode, resultCode, data)
        if (requestCode != PICK_MODEL || resultCode != RESULT_OK) return
        val uri = data?.data ?: return
        Llm.import(this, uri) { modelChanged() }
    }

    override fun onResume() {
        super.onResume()
        current = this
        event(JSONObject().put("type", "status"))
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        intent.getStringExtra("section")?.let { event(JSONObject().put("type", "show").put("section", it)) }
    }

    override fun onDestroy() {
        if (current === this) current = null
        web.destroy()
        super.onDestroy()
    }

    override fun onRequestPermissionsResult(requestCode: Int, permissions: Array<out String>, grantResults: IntArray) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults)
        if (requestCode == 2) {
            val contacts = checkSelfPermission(Manifest.permission.READ_CONTACTS) == PackageManager.PERMISSION_GRANTED
            if (!contacts && !shouldShowRequestPermissionRationale(Manifest.permission.READ_CONTACTS)) {
                Toast.makeText(this, "Turn on Contacts and Phone under Permissions", Toast.LENGTH_LONG).show()
                openAppInfo()
            }
            event(JSONObject().put("type", "status"))
            return
        }
        val mic = checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED
        if (!mic && !shouldShowRequestPermissionRationale(Manifest.permission.RECORD_AUDIO)) {
            // Android won't ask again: the switch is in the app's settings now
            Toast.makeText(this, "Turn on Microphone under Permissions", Toast.LENGTH_LONG).show()
            openAppInfo()
        }
        event(JSONObject().put("type", "status"))
    }

    fun event(o: JSONObject) {
        main.post {
            if (ready && !isDestroyed) web.evaluateJavascript("window.vtEvent&&vtEvent(${JSONObject.quote(o.toString())})", null)
        }
    }

    private fun status(): String = JSONObject()
        .put("mic", checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED)
        .put("overlay", Settings.canDrawOverlays(this))
        .put("typing", TypingService.isEnabled(this))
        .put("bubble", BubbleService.running)
        .put("contacts", checkSelfPermission(Manifest.permission.READ_CONTACTS) == PackageManager.PERMISSION_GRANTED)
        .put("calls", checkSelfPermission(Manifest.permission.CALL_PHONE) == PackageManager.PERMISSION_GRANTED)
        .put(
            "onDevice",
            if (Build.VERSION.SDK_INT >= 31) SpeechRecognizer.isOnDeviceRecognitionAvailable(this) else JSONObject.NULL,
        )
        .put("speech", SpeechRecognizer.isRecognitionAvailable(this))
        .put("sdk", Build.VERSION.SDK_INT)
        .put("version", BuildConfig.VERSION_NAME)
        .put("state", Dictation.state.wire)
        .toString()

    private fun ask(what: String) {
        when (what) {
            "mic" -> {
                val wanted = mutableListOf(Manifest.permission.RECORD_AUDIO)
                if (Build.VERSION.SDK_INT >= 33) wanted += Manifest.permission.POST_NOTIFICATIONS
                requestPermissions(wanted.toTypedArray(), 1)
            }
            "overlay" -> tryOpen(
                Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION, Uri.parse("package:$packageName")),
                Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION),
            )
            "typing" -> {
                val component = ComponentName(this, TypingService::class.java).flattenToString()
                val details = Intent("android.settings.ACCESSIBILITY_DETAILS_SETTINGS")
                    .putExtra(Intent.EXTRA_COMPONENT_NAME, component)
                if (Build.VERSION.SDK_INT >= 33) {
                    Toast.makeText(
                        this,
                        "If Android says it's a restricted setting: App info › ⋮ › Allow restricted settings, then try again.",
                        Toast.LENGTH_LONG,
                    ).show()
                }
                if (Build.VERSION.SDK_INT >= 31) tryOpen(details, Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS))
                else tryOpen(Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS))
            }
            "contacts" -> requestPermissions(arrayOf(Manifest.permission.READ_CONTACTS, Manifest.permission.CALL_PHONE), 2)
            "appinfo" -> openAppInfo()
            "speechpack" -> speechPack()
        }
    }

    private fun openAppInfo() {
        tryOpen(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:$packageName")))
    }

    private fun tryOpen(vararg intents: Intent) {
        for (i in intents) if (runCatching { startActivity(i) }.isSuccess) return
    }

    /** Asks the phone to download its offline speech model for a language (the chosen one if none is given). */
    private fun speechPack(language: String? = null) {
        val lang = language?.takeIf { it.isNotBlank() } ?: prefs.language.ifEmpty { Locale.getDefault().toLanguageTag() }
        if (Build.VERSION.SDK_INT >= 33 && SpeechRecognizer.isOnDeviceRecognitionAvailable(this)) {
            val asked = runCatching {
                val r = SpeechRecognizer.createOnDeviceSpeechRecognizer(this)
                r.triggerModelDownload(
                    Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH).putExtra(RecognizerIntent.EXTRA_LANGUAGE, lang),
                )
                main.postDelayed({ runCatching { r.destroy() } }, 5000)
            }.isSuccess
            if (asked) {
                Toast.makeText(this, "Asked Android for the offline speech pack ($lang).", Toast.LENGTH_LONG).show()
                return
            }
        }
        Toast.makeText(this, "Look for “offline speech recognition” and download your language.", Toast.LENGTH_LONG).show()
        tryOpen(
            Intent(Settings.ACTION_VOICE_INPUT_SETTINGS),
            Intent(Settings.ACTION_INPUT_METHOD_SETTINGS),
            Intent(Settings.ACTION_SETTINGS),
        )
    }

    /**
     * Which languages the phone can recognise without the internet: downloaded, downloading,
     * and the ones it could download. Android only says from version 13, and only for an
     * on-device recogniser. Answers with a "languages" event.
     */
    private fun languages() {
        fun answer(o: JSONObject) = event(o.put("type", "languages"))
        if (Build.VERSION.SDK_INT < 33) return answer(JSONObject().put("ok", false).put("reason", "old"))
        if (!SpeechRecognizer.isOnDeviceRecognitionAvailable(this)) {
            return answer(JSONObject().put("ok", false).put("reason", "none"))
        }
        val r = runCatching { SpeechRecognizer.createOnDeviceSpeechRecognizer(this) }.getOrNull()
            ?: return answer(JSONObject().put("ok", false).put("reason", "none"))
        var done = false
        fun finish(o: JSONObject) {
            if (done) return
            done = true
            runCatching { r.destroy() }
            answer(o)
        }
        val asked = runCatching {
            r.checkRecognitionSupport(
                Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH),
                mainExecutor,
                object : RecognitionSupportCallback {
                    override fun onSupportResult(s: RecognitionSupport) {
                        finish(
                            JSONObject().put("ok", true)
                                .put("installed", JSONArray(s.installedOnDeviceLanguages))
                                .put("pending", JSONArray(s.pendingOnDeviceLanguages))
                                .put("available", JSONArray(s.supportedOnDeviceLanguages)),
                        )
                    }

                    override fun onError(error: Int) {
                        finish(JSONObject().put("ok", false).put("reason", "error"))
                    }
                },
            )
        }.isSuccess
        if (!asked) finish(JSONObject().put("ok", false).put("reason", "error"))
        else main.postDelayed({ finish(JSONObject().put("ok", false).put("reason", "error")) }, 8000)
    }

    inner class Bridge {
        @JavascriptInterface
        fun status(): String = this@MainActivity.status()

        @JavascriptInterface
        fun ask(what: String) {
            main.post { this@MainActivity.ask(what) }
        }

        @JavascriptInterface
        fun bubble(show: Boolean) {
            main.post {
                if (show) BubbleService.show(this@MainActivity) else BubbleService.hide(this@MainActivity)
            }
        }

        @JavascriptInterface
        fun languages() {
            main.post { this@MainActivity.languages() }
        }

        @JavascriptInterface
        fun download(language: String) {
            main.post {
                speechPack(language)
                main.postDelayed({ this@MainActivity.languages() }, 2000)
            }
        }

        @JavascriptInterface
        fun settings(): String = prefs.settingsJson()

        @JavascriptInterface
        fun saveSettings(json: String) {
            prefs.saveSettings(json)
        }

        @JavascriptInterface
        fun dictionary(): String = prefs.dictionary

        @JavascriptInterface
        fun saveDictionary(json: String) {
            prefs.saveDictionary(json)
        }

        @JavascriptInterface
        fun notes(): String = prefs.notes().toString()

        @JavascriptInterface
        fun deleteNote(index: Int) {
            prefs.deleteNote(index)
        }

        /** {"mine": [{pkg, name}], "found": [{pkg, name, why}]}: apps VoiceType keeps out of. */
        @JavascriptInterface
        fun privateApps(): String =
            JSONObject().put("mine", prefs.privateList()).put("found", Privacy.found(this@MainActivity)).toString()

        @JavascriptInterface
        fun installedApps(): String = Privacy.installed(this@MainActivity).toString()

        @JavascriptInterface
        fun setPrivate(pkg: String, name: String, on: Boolean) {
            if (on || Privacy.builtIn(this@MainActivity, pkg) == null) prefs.setPrivate(pkg, name, on)
        }

        /** The phone's assistants VoiceType can hand requests to: [{pkg, name, text, breeno}]. */
        @JavascriptInterface
        fun assistants(): String = PhoneAssistant.findJson(this@MainActivity).toString()

        @JavascriptInterface
        fun model(): String = Llm.status(this@MainActivity).toString()

        /** The model's download page, in the browser: VoiceType itself can't go online. */
        @JavascriptInterface
        fun modelDownload(id: String) {
            val c = Llm.CHOICES.firstOrNull { it.id == id } ?: return
            main.post {
                runCatching { startActivity(Intent(Intent.ACTION_VIEW, android.net.Uri.parse(c.url)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) }
            }
        }

        @JavascriptInterface
        fun modelImport() {
            main.post {
                // open on Downloads: "Recent" doesn't list model files, so they look impossible to pick
                val downloads = android.provider.DocumentsContract.buildDocumentUri("com.android.providers.downloads.documents", "downloads")
                val pick = Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType("*/*")
                    .putExtra(android.provider.DocumentsContract.EXTRA_INITIAL_URI, downloads)
                @Suppress("DEPRECATION")
                runCatching { startActivityForResult(pick, PICK_MODEL) }
            }
        }

        @JavascriptInterface
        fun modelDelete() {
            main.post {
                Learner.stop(this@MainActivity)
                Llm.delete(this@MainActivity)
                main.postDelayed({ modelChanged() }, 300)
            }
        }

        @JavascriptInterface
        fun learning(): String = Learner.status(this@MainActivity).toString()

        @JavascriptInterface
        fun learn(days: Int) {
            main.post { if (days > 0) Learner.start(this@MainActivity, days.coerceIn(1, 7)) else Learner.stop(this@MainActivity) }
        }

        @JavascriptInterface
        fun forget() {
            main.post {
                Learner.forget(this@MainActivity)
                learningChanged()
            }
        }

        @JavascriptInterface
        fun unteach(say: String) {
            prefs.unteach(say)
            main.post { learningChanged() }
        }

        @JavascriptInterface
        fun commands(): String = runCatching { Core.commands() }.getOrDefault("[]")

        @JavascriptInterface
        fun control(cmd: String) {
            main.post { Dictation.control(cmd) }
        }
    }
}
