package io.github.srakim.voicetype

import android.content.Context
import org.json.JSONArray
import org.json.JSONObject

/** Settings, the personal dictionary and where the bubble sits, kept on the phone. */
class Prefs(context: Context) {
    private val sp = context.applicationContext.getSharedPreferences("voicetype", Context.MODE_PRIVATE)

    var language: String
        get() = sp.getString("language", "") ?: ""
        set(v) = sp.edit().putString("language", v).apply()

    var spokenPunctuation: Boolean
        get() = sp.getBoolean("spoken_punctuation", true)
        set(v) = sp.edit().putBoolean("spoken_punctuation", v).apply()

    var commands: Boolean
        get() = sp.getBoolean("commands", true)
        set(v) = sp.edit().putBoolean("commands", v).apply()

    var haptics: Boolean
        get() = sp.getBoolean("haptics", true)
        set(v) = sp.edit().putBoolean("haptics", v).apply()

    var dictionary: String
        get() = sp.getString("dictionary", null) ?: """{"words":[],"swaps":[]}"""
        set(v) = sp.edit().putString("dictionary", v).apply()

    /** Read VoiceType's replies aloud. */
    var speak: Boolean
        get() = sp.getBoolean("speak", true)
        set(v) = sp.edit().putBoolean("speak", v).apply()

    /** Notes taken by voice, oldest first: [{"text", "at"}]. */
    fun notes(): JSONArray = runCatching { JSONArray(sp.getString("notes", "[]")) }.getOrElse { JSONArray() }

    fun addNote(text: String) {
        val n = notes().put(JSONObject().put("text", text.take(2000)).put("at", System.currentTimeMillis()))
        sp.edit().putString("notes", n.toString()).apply()
    }

    /** Removes one note (the newest if no index is given) and returns its text. */
    fun deleteNote(index: Int = -1): String? {
        val n = notes()
        val i = if (index < 0) n.length() - 1 else index
        if (i !in 0 until n.length()) return null
        val text = n.getJSONObject(i).optString("text")
        n.remove(i)
        sp.edit().putString("notes", n.toString()).apply()
        return text
    }

    fun deleteLastNote(): String? = deleteNote()

    /**
     * Help with requests VoiceType's own rules don't understand: "" (none), "assistant" (the
     * phone's assistant, like Breeno) or "model" (the downloaded model).
     */
    var helper: String
        get() = sp.getString("helper", "") ?: ""
        set(v) = sp.edit().putString("helper", v).apply()

    /** Which of the phone's assistants to hand requests to. */
    var assistantApp: String
        get() = sp.getString("assistant_app", "") ?: ""
        set(v) = sp.edit().putString("assistant_app", v).apply()

    /** Which downloaded model is in place ("" for none): Llm.CHOICES. */
    var modelId: String
        get() = sp.getString("model_id", "") ?: ""
        set(v) = sp.edit().putString("model_id", v).apply()

    /** Learning how you use the phone until this time (ms); 0 when it isn't. */
    var learnUntil: Long
        get() = sp.getLong("learn_until", 0)
        set(v) = sp.edit().putLong("learn_until", v).apply()

    /** Your own words: "when I say the boss, I mean Jane Wanjiru" -> [{"say", "mean"}]. */
    fun aliases(): JSONArray = runCatching { JSONArray(sp.getString("aliases", "[]")) }.getOrElse { JSONArray() }

    fun teach(say: String, mean: String) {
        val a = aliases()
        val kept = JSONArray()
        for (i in 0 until a.length()) a.optJSONObject(i)?.let { if (!it.optString("say").equals(say, true)) kept.put(it) }
        kept.put(JSONObject().put("say", say.take(60)).put("mean", mean.take(120)))
        sp.edit().putString("aliases", kept.toString()).apply()
    }

    fun unteach(say: String): Boolean {
        val a = aliases()
        val kept = JSONArray()
        var gone = false
        for (i in 0 until a.length()) a.optJSONObject(i)?.let { if (it.optString("say").equals(say, true)) gone = true else kept.put(it) }
        sp.edit().putString("aliases", kept.toString()).apply()
        return gone
    }

    /** Apps you've asked VoiceType to keep out of, on top of the built-in ones: [{"pkg", "name"}]. */
    fun privateList(): JSONArray = runCatching { JSONArray(sp.getString("private_apps", "[]")) }.getOrElse { JSONArray() }

    fun privateApps(): Set<String> {
        val a = privateList()
        return (0 until a.length()).mapNotNull { a.optJSONObject(it)?.optString("pkg") }.toSet()
    }

    fun setPrivate(pkg: String, name: String, on: Boolean) {
        val a = privateList()
        val kept = JSONArray()
        for (i in 0 until a.length()) a.optJSONObject(i)?.let { if (it.optString("pkg") != pkg) kept.put(it) }
        if (on) kept.put(JSONObject().put("pkg", pkg).put("name", name))
        sp.edit().putString("private_apps", kept.toString()).apply()
    }

    var bubbleY: Int
        get() = sp.getInt("bubble_y", -1)
        set(v) = sp.edit().putInt("bubble_y", v).apply()

    var bubbleSide: String
        get() = sp.getString("bubble_side", "right") ?: "right"
        set(v) = sp.edit().putString("bubble_side", v).apply()

    fun settingsJson(): String = JSONObject()
        .put("language", language)
        .put("spoken_punctuation", spokenPunctuation)
        .put("commands", commands)
        .put("haptics", haptics)
        .put("speak", speak)
        .put("helper", helper)
        .put("assistant_app", assistantApp)
        .toString()

    fun saveSettings(json: String) {
        val o = runCatching { JSONObject(json) }.getOrNull() ?: return
        language = o.optString("language", language)
        spokenPunctuation = o.optBoolean("spoken_punctuation", spokenPunctuation)
        commands = o.optBoolean("commands", commands)
        haptics = o.optBoolean("haptics", haptics)
        speak = o.optBoolean("speak", speak)
        helper = o.optString("helper", helper).takeIf { it in setOf("", "assistant", "model") } ?: helper
        assistantApp = o.optString("assistant_app", assistantApp)
    }

    /** Checks the shape before storing, so a bad save can't break dictation. */
    fun saveDictionary(json: String) {
        val o = runCatching { JSONObject(json) }.getOrNull() ?: return
        val words = JSONArray()
        val seen = HashSet<String>()
        o.optJSONArray("words")?.let { arr ->
            for (i in 0 until arr.length()) {
                val w = arr.optString(i).trim().replace(Regex("\\s+"), " ")
                if (w.isNotEmpty() && w.length <= 60 && seen.add(w.lowercase())) words.put(w)
            }
        }
        val swaps = JSONArray()
        o.optJSONArray("swaps")?.let { arr ->
            for (i in 0 until arr.length()) {
                val pair = arr.optJSONArray(i) ?: continue
                val heard = pair.optString(0).trim().replace(Regex("\\s+"), " ")
                val typed = pair.optString(1).trim()
                if (heard.isNotEmpty() && typed.isNotEmpty()) swaps.put(JSONArray().put(heard).put(typed))
            }
        }
        dictionary = JSONObject().put("words", words).put("swaps", swaps).toString()
    }

    /** "add McAllister to my dictionary". Returns false if it was already there. */
    fun addWord(word: String): Boolean {
        val o = runCatching { JSONObject(dictionary) }.getOrElse { JSONObject() }
        val words = o.optJSONArray("words") ?: JSONArray()
        for (i in 0 until words.length()) if (words.optString(i).equals(word, ignoreCase = true)) return false
        words.put(word)
        o.put("words", words)
        if (!o.has("swaps")) o.put("swaps", JSONArray())
        dictionary = o.toString()
        return true
    }
}
