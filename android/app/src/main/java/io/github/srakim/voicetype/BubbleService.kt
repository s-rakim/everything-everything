package io.github.srakim.voicetype

import android.animation.ValueAnimator
import android.annotation.SuppressLint
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.content.res.Configuration
import android.graphics.Color
import android.graphics.PixelFormat
import android.graphics.drawable.Icon
import android.os.Build
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import android.provider.Settings
import android.util.Log
import android.view.Gravity
import android.view.MotionEvent
import android.view.View
import android.view.ViewConfiguration
import android.view.WindowManager
import android.view.animation.DecelerateInterpolator
import android.webkit.JavascriptInterface
import android.webkit.WebResourceRequest
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.FrameLayout
import org.json.JSONObject
import kotlin.math.abs
import kotlin.math.roundToInt

/**
 * The floating bubble. A small transparent window over every app that never takes
 * the keyboard's focus, so the text box you're typing in keeps its cursor. The
 * bubble itself is a web page (ui/android/blob.ts); dragging it is handled here.
 */
class BubbleService : Service() {

    companion object {
        @Volatile
        var running = false
            private set

        private const val CHANNEL = "bubble"
        private const val NOTE = 1

        fun show(context: Context) {
            context.startForegroundService(Intent(context, BubbleService::class.java))
        }

        fun hide(context: Context) {
            context.stopService(Intent(context, BubbleService::class.java))
        }
    }

    private val main = Handler(Looper.getMainLooper())
    private lateinit var wm: WindowManager
    private lateinit var prefs: Prefs
    private var frame: BubbleFrame? = null
    private var web: WebView? = null
    private val lp = WindowManager.LayoutParams()
    private var side = "right"
    private var homeY = 0
    private var cssW = 84
    private var cssH = 84
    private var dragging = false
    private var ready = false
    private val pending = ArrayList<String>()

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onCreate() {
        super.onCreate()
        prefs = Prefs(this)
        wm = getSystemService(WindowManager::class.java)
        val foreground = runCatching {
            if (Build.VERSION.SDK_INT >= 29) {
                startForeground(NOTE, notification(), ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE)
            } else {
                startForeground(NOTE, notification())
            }
        }.isSuccess
        if (!foreground || !Settings.canDrawOverlays(this)) {
            stopSelf()
            return
        }
        running = true
        Dictation.attach(this)
        Dictation.onEvent = { send(it.toString()) }
        Dictation.onState = { refreshNotification() }
        addBubble()
        MainActivity.refresh()
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        when (val action = intent?.getStringExtra("do")) {
            "start", "pause", "resume", "toggle", "stop" -> Dictation.control(action)
            "hide" -> stopSelf()
            "panel" -> send("""{"type":"panel","open":true}""")
        }
        // Phrases handed in as if they'd been heard. The service isn't exported, so only
        // VoiceType itself (or a test run with root) can do this.
        intent?.getStringExtra("say")?.let { phrase -> main.post { Dictation.onFinal(phrase) } }
        intent?.getStringExtra("llmtest")?.let { Llm.selfTest(it) }
        return START_NOT_STICKY
    }

    override fun onDestroy() {
        running = false
        Dictation.detach()
        frame?.let { runCatching { wm.removeView(it) } }
        web?.destroy()
        frame = null
        web = null
        MainActivity.refresh()
        super.onDestroy()
    }

    override fun onConfigurationChanged(newConfig: Configuration) {
        super.onConfigurationChanged(newConfig)
        main.postDelayed({ place() }, 150) // screen rotated: stay on the same edge
    }

    // ---- the notification Android requires while the microphone may be used ----------------------

    private fun notification(): Notification {
        val nm = getSystemService(NotificationManager::class.java)
        if (nm.getNotificationChannel(CHANNEL) == null) {
            nm.createNotificationChannel(
                NotificationChannel(CHANNEL, getString(R.string.channel_name), NotificationManager.IMPORTANCE_LOW).apply {
                    description = getString(R.string.channel_description)
                    setShowBadge(false)
                },
            )
        }
        val flags = PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT
        val open = PendingIntent.getActivity(this, 0, Intent(this, MainActivity::class.java), flags)
        fun act(label: String, what: String, code: Int) = Notification.Action.Builder(
            Icon.createWithResource(this, R.drawable.ic_notify),
            label,
            PendingIntent.getService(this, code, Intent(this, BubbleService::class.java).putExtra("do", what), flags),
        ).build()

        val s = Dictation.state
        val (title, text) = when (s) {
            Dictation.State.LISTENING -> "Listening" to "Talk, and it types where your cursor is"
            Dictation.State.PAUSED -> "Paused" to "Your place is kept"
            Dictation.State.ERROR -> "Needs attention" to Dictation.detail
            Dictation.State.IDLE -> "Bubble is on" to "Tap the bubble, then Start"
        }
        val b = Notification.Builder(this, CHANNEL)
            .setSmallIcon(R.drawable.ic_notify)
            .setColor(0xFF557BB3.toInt())
            .setContentTitle(title)
            .setContentText(text)
            .setContentIntent(open)
            .setOngoing(true)
            .setShowWhen(false)
            .setCategory(Notification.CATEGORY_SERVICE)
        val toggle = when (s) {
            Dictation.State.LISTENING -> "Pause"
            Dictation.State.PAUSED -> "Resume"
            else -> "Start"
        }
        b.addAction(act(toggle, "toggle", 1))
        if (s == Dictation.State.LISTENING || s == Dictation.State.PAUSED) b.addAction(act("Stop", "stop", 2))
        b.addAction(act("Hide bubble", "hide", 3))
        return b.build()
    }

    private fun refreshNotification() {
        if (!running) return
        runCatching { getSystemService(NotificationManager::class.java).notify(NOTE, notification()) }
    }

    // ---- the window -------------------------------------------------------------------------------

    private fun dp(v: Int): Int = (v * resources.displayMetrics.density).roundToInt()

    private val margin get() = dp(4)

    private fun screenW() = resources.displayMetrics.widthPixels

    private fun screenH() = resources.displayMetrics.heightPixels

    private fun clampY(y: Int, h: Int): Int = y.coerceIn(dp(24), (screenH() - h - dp(24)).coerceAtLeast(dp(24)))

    @SuppressLint("SetJavaScriptEnabled")
    private fun addBubble() {
        side = prefs.bubbleSide
        val w = WebView(this)
        w.setBackgroundColor(Color.TRANSPARENT)
        w.settings.javaScriptEnabled = true
        w.settings.allowFileAccess = false
        w.settings.allowContentAccess = false
        w.isVerticalScrollBarEnabled = false
        w.isHorizontalScrollBarEnabled = false
        w.overScrollMode = View.OVER_SCROLL_NEVER
        w.webViewClient = object : WebViewClient() {
            override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean = true

            override fun onPageFinished(view: WebView, url: String) {
                ready = true
                pending.forEach { js(it) }
                pending.clear()
            }
        }
        w.addJavascriptInterface(Bridge(), "VT")

        val f = BubbleFrame(this, object : BubbleFrame.Host {
            private var startX = 0
            private var startY = 0

            override fun canDrag(x: Float, y: Float): Boolean {
                val size = dp(84)
                val onBlob = if (side == "left") x < size else x > lp.width - size
                return onBlob && y < size
            }

            override fun dragStart() {
                dragging = true
                startX = lp.x
                startY = lp.y
            }

            override fun dragTo(dx: Int, dy: Int) {
                lp.x = (startX + dx).coerceIn(-lp.width / 2, screenW() - lp.width / 2)
                lp.y = clampY(startY + dy, lp.height)
                update()
            }

            override fun dragEnd() {
                dragging = false
                val newSide = if (lp.x + lp.width / 2 < screenW() / 2) "left" else "right"
                homeY = lp.y
                prefs.bubbleY = homeY
                prefs.bubbleSide = newSide
                val changed = newSide != side
                side = newSide
                if (changed) send(JSONObject().put("type", "side").put("side", side).toString())
                snap()
            }

            override fun outside() {
                send("""{"type":"outside"}""")
            }
        })
        f.addView(w, FrameLayout.LayoutParams(FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT))

        lp.type = WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY
        lp.flags = WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or
            WindowManager.LayoutParams.FLAG_NOT_TOUCH_MODAL or
            WindowManager.LayoutParams.FLAG_WATCH_OUTSIDE_TOUCH or
            WindowManager.LayoutParams.FLAG_HARDWARE_ACCELERATED
        lp.format = PixelFormat.TRANSLUCENT
        lp.gravity = Gravity.TOP or Gravity.START
        lp.width = dp(cssW)
        lp.height = dp(cssH)
        homeY = prefs.bubbleY.takeIf { it >= 0 } ?: (screenH() * 0.32f).toInt()
        lp.y = clampY(homeY, lp.height)
        lp.x = edgeX(lp.width)
        if (Build.VERSION.SDK_INT >= 31) lp.alpha = 1f
        wm.addView(f, lp)
        Log.i(LOG_TAG, "bubble shown")
        w.loadUrl("file:///android_asset/ui/blob.html")
        frame = f
        web = w
    }

    private fun edgeX(width: Int) = if (side == "left") margin else screenW() - width - margin

    private fun update() {
        frame?.let { runCatching { wm.updateViewLayout(it, lp) } }
    }

    /** Glide to the nearest side after a drag. */
    private fun snap() {
        val from = lp.x
        val to = edgeX(dp(cssW).coerceAtMost(screenW()))
        lp.width = dp(cssW).coerceAtMost(screenW())
        lp.height = dp(cssH)
        lp.y = clampY(homeY, lp.height)
        ValueAnimator.ofInt(from, to).apply {
            duration = 180
            interpolator = DecelerateInterpolator()
            addUpdateListener {
                lp.x = it.animatedValue as Int
                update()
            }
            start()
        }
    }

    /** The page asks for the size of what it's showing (in dp). */
    private fun resizeTo(w: Int, h: Int) {
        cssW = w.coerceIn(40, 600)
        cssH = h.coerceIn(40, 900)
        if (!dragging) place()
    }

    private fun place() {
        lp.width = dp(cssW).coerceAtMost(screenW())
        lp.height = dp(cssH)
        lp.x = edgeX(lp.width)
        lp.y = clampY(homeY, lp.height)
        update()
    }

    private fun js(json: String) {
        web?.evaluateJavascript("window.vtEvent&&vtEvent(${JSONObject.quote(json)})", null)
    }

    private fun send(json: String) {
        main.post {
            if (web == null) return@post
            if (ready) js(json) else pending.add(json)
        }
    }

    inner class Bridge {
        @JavascriptInterface
        fun control(cmd: String) {
            main.post { Dictation.control(cmd) }
        }

        @JavascriptInterface
        fun resize(w: Int, h: Int) {
            main.post { resizeTo(w, h) }
        }

        @JavascriptInterface
        fun open(section: String) {
            main.post { MainActivity.open(this@BubbleService, section) }
        }

        @JavascriptInterface
        fun hide() {
            main.post { stopSelf() }
        }

        @JavascriptInterface
        fun haptic() {
            main.post { Dictation.buzz() }
        }

        @JavascriptInterface
        fun snapshot(): String = JSONObject()
            .put("state", Dictation.state.wire)
            .put("detail", Dictation.detail)
            .put("side", side)
            .put("last", Dictation.last)
            .toString()
    }
}

/** Lets the bubble be dragged: once a touch on it moves past the slop, the window follows the finger. */
@SuppressLint("ViewConstructor")
class BubbleFrame(context: Context, private val host: Host) : FrameLayout(context) {

    interface Host {
        fun canDrag(x: Float, y: Float): Boolean
        fun dragStart()
        fun dragTo(dx: Int, dy: Int)
        fun dragEnd()
        fun outside()
    }

    private val slop = ViewConfiguration.get(context).scaledTouchSlop
    private var downX = 0f
    private var downY = 0f
    private var armed = false
    private var dragging = false

    override fun dispatchTouchEvent(ev: MotionEvent): Boolean {
        if (ev.actionMasked == MotionEvent.ACTION_OUTSIDE) {
            host.outside()
            return false
        }
        return super.dispatchTouchEvent(ev)
    }

    override fun onInterceptTouchEvent(ev: MotionEvent): Boolean {
        when (ev.actionMasked) {
            MotionEvent.ACTION_DOWN -> {
                downX = ev.rawX
                downY = ev.rawY
                armed = host.canDrag(ev.x, ev.y)
                dragging = false
            }
            MotionEvent.ACTION_MOVE -> if (armed && !dragging &&
                (abs(ev.rawX - downX) > slop || abs(ev.rawY - downY) > slop)
            ) {
                dragging = true
                host.dragStart()
                return true
            }
        }
        return dragging
    }

    @SuppressLint("ClickableViewAccessibility")
    override fun onTouchEvent(ev: MotionEvent): Boolean {
        when (ev.actionMasked) {
            MotionEvent.ACTION_MOVE -> if (dragging) {
                host.dragTo((ev.rawX - downX).roundToInt(), (ev.rawY - downY).roundToInt())
            }
            MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL -> if (dragging) {
                dragging = false
                host.dragEnd()
            }
        }
        return dragging
    }
}
