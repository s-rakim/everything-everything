package io.github.srakim.voicetype

import android.app.ActivityManager
import android.content.Context
import android.net.Uri
import android.os.Build
import android.os.Handler
import android.os.HandlerThread
import android.os.Looper
import android.provider.OpenableColumns
import android.util.Log
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.security.MessageDigest

/**
 * The optional model that runs on the phone (llama.cpp, android/llm). VoiceType has no internet
 * permission, so the browser downloads the model and you choose the file; it's copied into
 * VoiceType and checked against the known models before it's ever loaded.
 *
 * One request at a time, on its own thread. The model stays loaded while it's in use and is
 * let go after a few minutes of quiet, to give the memory back.
 */
object Llm {
    data class Choice(val id: String, val name: String, val label: String, val repo: String, val file: String, val bytes: Long, val sha256: String, val ram: Int) {
        val url get() = "https://huggingface.co/Qwen/$repo/resolve/main/$file?download=true"
        val size get() = "%.1f GB".format(bytes / 1e9)
    }

    /** Qwen2.5 Instruct, Apache 2.0, from Qwen's own page on Hugging Face. */
    val CHOICES = listOf(
        Choice("small", "Smaller", "Qwen2.5 1.5B", "Qwen2.5-1.5B-Instruct-GGUF", "qwen2.5-1.5b-instruct-q4_k_m.gguf", 1_117_320_736,
            "6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e", 4),
        Choice("better", "Better", "Qwen2.5 3B", "Qwen2.5-3B-Instruct-GGUF", "qwen2.5-3b-instruct-q4_k_m.gguf", 2_104_932_768,
            "626b4a6678b86442240e33df819e00132d3ba7dddfe1cdc4fbb18e0a9615c62d", 6),
    )

    @JvmStatic private external fun nativeLoad(path: String, threads: Int, nCtx: Int): String
    @JvmStatic private external fun nativeUnload()
    @JvmStatic private external fun nativeGenerate(roles: Array<String>, contents: Array<String>, grammar: String, maxTokens: Int, timeoutMs: Int): String

    /** The runner is in this build and this CPU can use it. */
    val native: Boolean by lazy {
        val abi = Build.SUPPORTED_ABIS.firstOrNull().orEmpty()
        val fast = abi == "arm64-v8a" && runCatching { File("/proc/cpuinfo").readText().contains("asimddp") }.getOrDefault(false)
        val names = if (fast) listOf("vtllm_fast", "vtllm") else listOf("vtllm")
        names.any { name -> runCatching { System.loadLibrary(name) }.isSuccess }
    }

    private val thread = HandlerThread("model").apply { start() }
    private val work = Handler(thread.looper)
    private val main = Handler(Looper.getMainLooper())
    private var loaded: String? = null
    private val idle = Runnable { unload() }

    private fun dir(ctx: Context) = File(ctx.noBackupFilesDir, "model").apply { mkdirs() }
    private fun file(ctx: Context) = File(dir(ctx), "model.gguf")

    fun installed(ctx: Context): Choice? {
        val id = Prefs(ctx).modelId
        val f = file(ctx)
        return CHOICES.firstOrNull { it.id == id }?.takeIf { f.exists() && f.length() == it.bytes }
    }

    fun ready(ctx: Context): Boolean = native && installed(ctx) != null

    fun ramGb(ctx: Context): Int {
        val mi = ActivityManager.MemoryInfo()
        ctx.getSystemService(ActivityManager::class.java)?.getMemoryInfo(mi)
        // phones sold as 6 GB report a little under
        return Math.round(mi.totalMem / 1e9).toInt()
    }

    // ---- importing -----------------------------------------------------------------------------------

    @Volatile var progress = -1f
        private set
    @Volatile var error: String? = null
        private set

    /** Copies the chosen file in, checking it as it goes. `changed` runs on the main thread. */
    fun import(ctx: Context, uri: Uri, changed: () -> Unit) {
        if (progress >= 0) return
        progress = 0f
        error = null
        main.post(changed)
        Thread {
            val app = ctx.applicationContext
            val part = File(dir(app), "model.part")
            var done: Choice? = null
            try {
                val (name, listed) = about(app, uri)
                val total = listed.takeIf { it > 0 }
                    ?: runCatching { app.contentResolver.openAssetFileDescriptor(uri, "r")?.use { it.length } }.getOrNull() ?: -1L
                // which model this is meant to be: by its name, else by its size
                val meant = CHOICES.firstOrNull { name.lowercase().contains(it.file.substringBefore("-q4")) }
                    ?: CHOICES.firstOrNull { it.bytes == total }
                Log.i(LOG_TAG, "model import: ${total / 1_000_000} MB, meant for ${meant?.id ?: "none"}")
                if (total > 0) wrongSize(name, total, meant)?.let { throw Bad(it) }
                val need = meant ?: CHOICES.last()
                if (app.noBackupFilesDir.usableSpace < need.bytes + 200_000_000) {
                    throw Bad("There isn't enough free space on the phone. The model needs ${need.size}, plus a little room.")
                }
                val sha = MessageDigest.getInstance("SHA-256")
                var copied = 0L
                var lastShown = 0L
                app.contentResolver.openInputStream(uri)?.use { input ->
                    part.outputStream().use { out ->
                        val buf = ByteArray(1 shl 20)
                        while (true) {
                            val n = input.read(buf)
                            if (n < 0) break
                            out.write(buf, 0, n)
                            sha.update(buf, 0, n)
                            copied += n
                            if (copied > 2_200_000_000) throw Bad("That file is bigger than any model listed here.")
                            if (total > 0 && copied - lastShown > 40_000_000) {
                                lastShown = copied
                                progress = copied.toFloat() / total
                                main.post(changed)
                            }
                        }
                    }
                } ?: throw Bad("VoiceType couldn't open that file.")
                val hex = sha.digest().joinToString("") { "%02x".format(it) }
                Log.i(LOG_TAG, "model import: read ${copied / 1_000_000} MB, ${if (CHOICES.any { it.sha256 == hex }) "checks out" else "doesn't match"}")
                done = CHOICES.firstOrNull { it.sha256 == hex && it.bytes == copied }
                    ?: throw Bad(wrongSize(name, copied, meant)
                        ?: "“$name” is the right size but got damaged while downloading. Delete it from Downloads, download it again, and choose it once your browser says it's complete.")
                unloadNow()
                if (!part.renameTo(file(app))) throw Bad("VoiceType couldn't save the model.")
                Prefs(app).modelId = done.id
                Log.i(LOG_TAG, "model imported: ${done.id}")
            } catch (e: Bad) {
                error = e.message
            } catch (e: Exception) {
                Log.w(LOG_TAG, "model import failed: ${e.javaClass.simpleName}")
                error = "Copying the file failed. Check there's free space and try again."
            } finally {
                part.delete()
                progress = -1f
                main.post {
                    if (done != null) Learner.start(app, 3)
                    changed()
                }
            }
        }.start()
    }

    private class Bad(msg: String) : Exception(msg)

    private fun mb(bytes: Long) = "%,d MB".format(bytes / 1_000_000)

    /** The file's name and size as the picker reports them. */
    private fun about(ctx: Context, uri: Uri): Pair<String, Long> = runCatching {
        ctx.contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE), null, null, null)?.use { c ->
            if (!c.moveToFirst()) return@use null
            val name = c.getString(0).orEmpty()
            val size = if (c.isNull(1)) -1L else c.getLong(1)
            name to size
        }
    }.getOrNull() ?: ("that file" to -1L)

    /** What's wrong with a file of this size, or null if it's the right size for a model. */
    private fun wrongSize(name: String, bytes: Long, meant: Choice?): String? {
        if (CHOICES.any { it.bytes == bytes }) return null
        return when {
            meant != null && bytes < meant.bytes ->
                "“$name” is only ${mb(bytes)} of the ${mb(meant.bytes)} it should be, so it hadn't finished downloading. " +
                    "Wait until your browser says the download is complete, then choose it again."
            else ->
                "“$name” (${mb(bytes)}) isn't one of the models. In Downloads, choose ${CHOICES.joinToString(" or ") { it.file }}."
        }
    }

    fun delete(ctx: Context) {
        work.post {
            unloadNow()
            file(ctx).delete()
            Prefs(ctx).modelId = ""
        }
        if (Prefs(ctx).helper == "model") Prefs(ctx).helper = ""
    }

    /** For the home screen: {state, name, size, progress, error, ram, native, choices}. */
    fun status(ctx: Context): JSONObject {
        val o = JSONObject().put("ram", ramGb(ctx)).put("native", native)
        val have = installed(ctx)
        when {
            progress >= 0 -> o.put("state", "importing").put("progress", progress.toDouble())
            have != null -> o.put("state", "ready").put("name", have.label).put("size", have.size)
            error != null -> o.put("state", "bad").put("error", error)
            else -> o.put("state", "none")
        }
        o.put("choices", JSONArray(CHOICES.map {
            JSONObject().put("id", it.id).put("name", it.name).put("size", it.size).put("ram", it.ram).put("url", it.url)
        }))
        return o
    }

    // ---- asking --------------------------------------------------------------------------------------

    private fun threads(): Int {
        val n = Runtime.getRuntime().availableProcessors()
        return if (n >= 8) 4 else maxOf(2, n / 2)
    }

    private fun loadNow(ctx: Context): Boolean {
        val f = file(ctx)
        if (loaded == f.path) return true
        if (!native || installed(ctx) == null) return false
        val desc = nativeLoad(f.path, threads(), 2048)
        if (desc.startsWith("!")) {
            Log.w(LOG_TAG, "model didn't load")
            return false
        }
        loaded = f.path
        return true
    }

    private fun unloadNow() {
        if (loaded == null) return
        nativeUnload()
        loaded = null
    }

    fun unload() = work.post { unloadNow() }

    /**
     * Runs one request ({messages, grammar} from the core) and hands back the model's raw answer,
     * or null, on the main thread.
     */
    fun ask(ctx: Context, request: JSONObject, maxTokens: Int = 96, timeoutMs: Int = 25_000, then: (String?) -> Unit) {
        val app = ctx.applicationContext
        work.removeCallbacks(idle)
        work.post {
            val answer = runCatching {
                if (!loadNow(app)) return@runCatching null
                val msgs = request.optJSONArray("messages") ?: JSONArray()
                val roles = Array(msgs.length()) { msgs.getJSONObject(it).optString("role") }
                val contents = Array(msgs.length()) { msgs.getJSONObject(it).optString("content") }
                nativeGenerate(roles, contents, request.optString("grammar"), maxTokens, timeoutMs).takeUnless { it.startsWith("!") }
            }.getOrNull()
            work.postDelayed(idle, 4 * 60_000L)
            main.post { then(answer) }
        }
    }

    /** For the emulator test: loads any small model file and has it write a few words. */
    fun selfTest(path: String) = work.post {
        val ok = native && runCatching {
            unloadNow()
            val desc = nativeLoad(path, 2, 512)
            val out = if (desc.startsWith("!")) "!" else nativeGenerate(arrayOf("user"), arrayOf("Once upon a time"), "", 8, 60_000)
            nativeUnload()
            !desc.startsWith("!") && !out.startsWith("!") && out.isNotBlank()
        }.getOrDefault(false)
        Log.i(LOG_TAG, if (ok) "model runner ok" else "model runner failed")
    }

    /** Reads the fixed start of the request ahead of time, so the first real one is quick. */
    fun warm(ctx: Context, request: JSONObject) {
        if (!ready(ctx)) return
        ask(ctx, request, maxTokens = 1, timeoutMs = 120_000) {}
    }
}
