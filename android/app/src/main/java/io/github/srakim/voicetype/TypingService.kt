package io.github.srakim.voicetype

import android.accessibilityservice.AccessibilityService
import android.accessibilityservice.AccessibilityServiceInfo
import android.content.Context
import android.content.Intent
import android.util.Log
import android.view.accessibility.AccessibilityEvent
import android.view.accessibility.AccessibilityManager
import android.view.accessibility.AccessibilityNodeInfo

/**
 * The part of Android that lets VoiceType type into other apps and act in them. Apart from
 * noting which app is on screen (so "call Mom" can use the app you're in), it doesn't watch
 * anything: it's asked, when a phrase arrives, which text box has the cursor or what's showing.
 */
class TypingService : AccessibilityService() {

    companion object {
        @Volatile
        var instance: TypingService? = null
            private set

        /** The app last on screen, and when each app was last used: for "call Mom" in the app you're in. */
        @Volatile
        var foreground: String? = null
            private set
        val lastUsed = java.util.concurrent.ConcurrentHashMap<String, Long>()

        private var keyboards: Set<String>? = null

        /** VoiceType itself, the status bar and keyboards aren't "the app you're using". */
        fun ignored(context: Context, pkg: String): Boolean {
            if (pkg == context.packageName || pkg == "com.android.systemui" || pkg == "android") return true
            val ime = keyboards ?: runCatching {
                context.getSystemService(android.view.inputmethod.InputMethodManager::class.java)
                    ?.enabledInputMethodList?.map { it.packageName }?.toSet()
            }.getOrNull().orEmpty().also { keyboards = it }
            return pkg in ime
        }

        fun isEnabled(context: Context): Boolean {
            val am = context.getSystemService(AccessibilityManager::class.java) ?: return false
            return am.getEnabledAccessibilityServiceList(AccessibilityServiceInfo.FEEDBACK_ALL_MASK).any {
                val si = it.resolveInfo.serviceInfo
                si.packageName == context.packageName && si.name == TypingService::class.java.name
            }
        }
    }

    override fun onServiceConnected() {
        instance = this
        Log.i(LOG_TAG, "typing service connected")
        Learner.update(this)
    }

    override fun onAccessibilityEvent(event: AccessibilityEvent?) {
        if (event?.eventType == AccessibilityEvent.TYPE_VIEW_CLICKED) {
            Learner.tapped(this, event)
            return
        }
        if (event?.eventType != AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED) return
        val pkg = event.packageName?.toString() ?: return
        PhoneAssistant.seen(pkg)
        if (ignored(this, pkg)) return
        foreground = pkg
        // banks, payment and password apps leave no trace, not even when they were open
        if (Privacy.app(this, pkg) == null) lastUsed[pkg] = System.currentTimeMillis()
        Learner.opened(this, pkg)
    }

    override fun onInterrupt() {}

    override fun onUnbind(intent: Intent?): Boolean {
        instance = null
        return super.onUnbind(intent)
    }

    override fun onDestroy() {
        instance = null
        super.onDestroy()
    }

    /** The text box with the cursor: in the window that has the keyboard first, then anywhere. */
    fun focusedInput(): AccessibilityNodeInfo? {
        val all = runCatching { windows }.getOrDefault(emptyList())
        val roots = buildList {
            all.firstOrNull { it.isFocused }?.root?.let { add(it) }
            rootInActiveWindow?.let { add(it) }
            all.forEach { w -> w.root?.let { add(it) } }
        }
        for (root in roots) {
            val node = runCatching { root.findFocus(AccessibilityNodeInfo.FOCUS_INPUT) }.getOrNull() ?: continue
            if (node.isEditable) return node
        }
        return null
    }
}
