package io.github.srakim.voicetype

import android.accessibilityservice.AccessibilityService
import android.accessibilityservice.GestureDescription
import android.graphics.Path
import android.graphics.Rect
import android.view.accessibility.AccessibilityNodeInfo

/**
 * Finding things on another app's screen by the names it gives them (the same names a screen
 * reader would read out), and touching them: tap, press and hold, swipe. Nothing here is
 * logged: labels can hold people's names and messages.
 */
object Screen {

    fun label(n: AccessibilityNodeInfo): String =
        (n.contentDescription?.takeIf { it.isNotBlank() } ?: n.text)?.toString()?.trim().orEmpty()

    fun norm(s: String): String = Contacts.sayable(s).lowercase()

    fun bounds(n: AccessibilityNodeInfo) = Rect().also(n::getBoundsInScreen)

    /** Every visible node, top of the tree first. */
    fun all(root: AccessibilityNodeInfo, limit: Int = 1500): List<AccessibilityNodeInfo> {
        val out = ArrayList<AccessibilityNodeInfo>()
        val stack = ArrayDeque<Pair<AccessibilityNodeInfo, Int>>()
        stack.add(root to 0)
        while (stack.isNotEmpty() && out.size < limit) {
            val (n, depth) = stack.removeFirst()
            if (!n.isVisibleToUser) continue
            out += n
            if (depth < 60) for (i in 0 until n.childCount) n.getChild(i)?.let { stack.add(it to depth + 1) }
        }
        return out
    }

    fun clickable(n: AccessibilityNodeInfo?): AccessibilityNodeInfo? {
        var t = n
        while (t != null && !t.isClickable) t = t.parent
        return t
    }

    private fun longClickable(n: AccessibilityNodeInfo?): AccessibilityNodeInfo? {
        var t = n
        while (t != null && !t.isLongClickable) t = t.parent
        return t
    }

    /**
     * The best match for any of these names: exact first, then a label that starts with the
     * name ("Like, 1.2K likes"), then a resource id that says it (like_button), then, when
     * fuzzy, a label containing it. Several posts on screen: the one nearest the middle.
     */
    fun find(root: AccessibilityNodeInfo, labels: List<String>, fuzzy: Boolean, screenH: Int): AccessibilityNodeInfo? {
        // never the text box: after a search it holds the very words being looked for
        val nodes = all(root).filter { !it.isEditable }.map { it to norm(label(it)) }
        val mid = screenH / 2
        fun best(hits: List<AccessibilityNodeInfo>) = hits.minByOrNull { Math.abs(bounds(it).centerY() - mid) }
        val wants = labels.map { norm(it).ifEmpty { it.lowercase() } }.filter { it.isNotEmpty() }
        for (w in wants) best(nodes.filter { it.second == w }.map { it.first })?.let { return it }
        for (w in wants) {
            best(nodes.filter { (_, l) -> l.startsWith("$w ") || l.startsWith("$w,") }.map { it.first })?.let { return it }
        }
        for (w in wants) {
            val id = w.replace(' ', '_')
            best(nodes.map { it.first }.filter { n ->
                val rid = n.viewIdResourceName?.substringAfter(":id/")?.lowercase() ?: return@filter false
                rid == id || rid.split('_').containsAll(id.split('_'))
            })?.let { return it }
        }
        if (fuzzy || wants.any { it.contains(' ') }) {
            for (w in wants) {
                val rx = Regex("(^| )${Regex.escape(w)}( |$)")
                best(nodes.filter { (_, l) -> l.length <= 200 && rx.containsMatchIn(l) }.map { it.first })?.let { return it }
            }
        }
        return null
    }

    fun tap(svc: AccessibilityService, n: AccessibilityNodeInfo): Boolean {
        clickable(n)?.let { if (it.performAction(AccessibilityNodeInfo.ACTION_CLICK)) return true }
        val r = bounds(n)
        return gesture(svc, r.exactCenterX(), r.exactCenterY(), r.exactCenterX(), r.exactCenterY(), 60)
    }

    fun hold(svc: AccessibilityService, n: AccessibilityNodeInfo, ms: Long = 900): Boolean {
        if (ms < 2000) longClickable(n)?.let { if (it.performAction(AccessibilityNodeInfo.ACTION_LONG_CLICK)) return true }
        val r = bounds(n)
        return gesture(svc, r.exactCenterX(), r.exactCenterY(), r.exactCenterX(), r.exactCenterY(), ms)
    }

    fun swipe(svc: AccessibilityService, dir: String): Boolean {
        val dm = svc.resources.displayMetrics
        val w = dm.widthPixels.toFloat()
        val h = dm.heightPixels.toFloat()
        return when (dir) {
            "up" -> gesture(svc, w / 2, h * 0.75f, w / 2, h * 0.25f, 250)
            "down" -> gesture(svc, w / 2, h * 0.3f, w / 2, h * 0.8f, 250)
            "left" -> gesture(svc, w * 0.85f, h / 2, w * 0.15f, h / 2, 200)
            else -> gesture(svc, w * 0.15f, h / 2, w * 0.85f, h / 2, 200)
        }
    }

    private fun gesture(svc: AccessibilityService, x1: Float, y1: Float, x2: Float, y2: Float, ms: Long): Boolean {
        val path = Path().apply {
            moveTo(x1, y1)
            lineTo(x2, y2)
        }
        val g = GestureDescription.Builder().addStroke(GestureDescription.StrokeDescription(path, 0, ms)).build()
        return runCatching { svc.dispatchGesture(g, null, null) }.getOrDefault(false)
    }

    /** The main list or grid on screen: the biggest thing that scrolls. */
    fun mainList(root: AccessibilityNodeInfo): AccessibilityNodeInfo? =
        all(root).filter { it.isScrollable }.maxByOrNull { bounds(it).let { r -> r.width() * r.height() } }

    /** The visible items of that list in reading order: rows top to bottom, left to right in a grid. */
    fun items(list: AccessibilityNodeInfo): List<AccessibilityNodeInfo> {
        val box = bounds(list)
        return (0 until list.childCount).mapNotNull { list.getChild(it) }
            .filter { it.isVisibleToUser && bounds(it).let { r -> r.height() > 8 && Rect.intersects(r, box) } }
            .sortedWith(compareBy({ bounds(it).top / 24 }, { bounds(it).left }))
    }

    /** Buttons in a pop-up the app just showed ("Delete for me", "Cancel"). Empty if it isn't one. */
    fun dialogButtons(root: AccessibilityNodeInfo, screenH: Int): List<AccessibilityNodeInfo> {
        val nodes = all(root, 400)
        val small = bounds(root).height() < screenH * 0.85
        val dialog = small || nodes.any { it.viewIdResourceName?.matches(Regex(".*:id/button[123]")) == true }
        if (!dialog) return emptyList()
        return nodes.filter { n ->
            val l = label(n)
            n.isClickable && l.isNotEmpty() && l.length <= 40 && !n.isEditable
        }.distinctBy { norm(label(it)) }.take(8)
    }

    /** The newest file shown in a chat or a list: the last line that looks like a file name. */
    fun lastFile(root: AccessibilityNodeInfo): AccessibilityNodeInfo? {
        val rx = Regex("\\.(pdf|docx?|xlsx?|pptx?|txt|csv|zip|rar|apk|odt|rtf|epub|jpe?g|png|mp4|mp3|m4a|opus|ogg)\\b", RegexOption.IGNORE_CASE)
        return all(root).lastOrNull { rx.containsMatchIn(label(it)) }
    }

    fun firstEditable(root: AccessibilityNodeInfo): AccessibilityNodeInfo? = all(root).firstOrNull { it.isEditable }
}
