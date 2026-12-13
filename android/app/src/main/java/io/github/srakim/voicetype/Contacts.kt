package io.github.srakim.voicetype

import android.content.Context
import android.content.Intent
import android.net.Uri
import android.provider.ContactsContract.CommonDataKinds.Nickname
import android.provider.ContactsContract.CommonDataKinds.Phone
import android.provider.ContactsContract.Contacts as C
import android.provider.ContactsContract.Data
import android.provider.ContactsContract.RawContacts
import org.json.JSONArray
import org.json.JSONObject

/** Reading the phone's contacts for "call mom". Names never leave the phone or go in the log. */
object Contacts {

    /** Everyone with a phone number: [{"id", "name", "nicknames"}], for the Rust matcher. */
    fun all(context: Context): JSONArray {
        val cr = context.contentResolver
        val people = LinkedHashMap<Long, JSONObject>()
        cr.query(
            C.CONTENT_URI,
            arrayOf(C._ID, C.DISPLAY_NAME_PRIMARY),
            "${C.HAS_PHONE_NUMBER} = 1",
            null,
            null,
        )?.use { c ->
            while (c.moveToNext()) {
                val id = c.getLong(0)
                people[id] = JSONObject().put("id", id).put("name", c.getString(1).orEmpty()).put("nicknames", JSONArray())
            }
        }
        cr.query(
            Data.CONTENT_URI,
            arrayOf(Data.CONTACT_ID, Nickname.NAME),
            "${Data.MIMETYPE} = ?",
            arrayOf(Nickname.CONTENT_ITEM_TYPE),
            null,
        )?.use { c ->
            while (c.moveToNext()) {
                val nick = c.getString(1) ?: continue
                people[c.getLong(0)]?.optJSONArray("nicknames")?.put(nick)
            }
        }
        return JSONArray(people.values)
    }

    /** The number to ring: the one marked default, else a mobile, else any. */
    fun bestNumber(context: Context, contactId: Long): String? {
        var best: String? = null
        var bestRank = -1
        context.contentResolver.query(
            Phone.CONTENT_URI,
            arrayOf(Phone.NUMBER, Phone.TYPE, Phone.IS_SUPER_PRIMARY, Phone.IS_PRIMARY),
            "${Phone.CONTACT_ID} = ?",
            arrayOf(contactId.toString()),
            null,
        )?.use { c ->
            while (c.moveToNext()) {
                val number = c.getString(0) ?: continue
                val rank = when {
                    c.getInt(2) != 0 -> 3
                    c.getInt(3) != 0 -> 2
                    c.getInt(1) == Phone.TYPE_MOBILE -> 1
                    else -> 0
                }
                if (rank > bestRank) {
                    best = number
                    bestRank = rank
                }
            }
        }
        return best
    }

    /** One way to call a contact through an app: WhatsApp voice, Telegram video, Signal… */
    data class CallRow(val id: Long, val mime: String, val pkg: String, val video: Boolean)

    /**
     * The call entries apps have added to this contact, the ones the Contacts app shows as
     * "Voice call +254…" or "Video call". Found by what they are, not by which app made them,
     * so any calling app that adds them works.
     */
    fun callRows(context: Context, contactId: Long): List<CallRow> {
        val out = mutableListOf<CallRow>()
        val pm = context.packageManager
        context.contentResolver.query(
            Data.CONTENT_URI,
            arrayOf(Data._ID, Data.MIMETYPE, Data.DATA3, RawContacts.ACCOUNT_TYPE),
            "${Data.CONTACT_ID} = ?",
            arrayOf(contactId.toString()),
            null,
        )?.use { c ->
            while (c.moveToNext()) {
                val id = c.getLong(0)
                val mime = c.getString(1) ?: continue
                // Android's own kinds (phone_v2, email_v2, name…) have no dot after "item/"; apps' do
                if (!mime.substringAfter("item/", "").contains('.')) continue
                val text = (mime + " " + (c.getString(2) ?: "")).lowercase()
                val video = "video" in text || mime.endsWith("tachyon.phone")
                val voice = !video && ("call" in text || "voip" in text || "audio" in text)
                if (!video && !voice) continue
                val view = Intent(Intent.ACTION_VIEW).setDataAndType(Uri.parse("content://com.android.contacts/data/$id"), mime)
                val pkg = runCatching { pm.queryIntentActivities(view, 0).firstOrNull()?.activityInfo?.packageName }.getOrNull()
                    ?: c.getString(3)
                    ?: continue
                out += CallRow(id, mime, pkg, video)
            }
        }
        return out
    }

    private val adds = HashMap<String, Boolean>()

    /** Does this app put people into the contacts list (as WhatsApp, Telegram and Signal do)? */
    fun addsCalls(context: Context, pkg: String): Boolean = adds.getOrPut(pkg) {
        runCatching {
            context.contentResolver.query(
                RawContacts.CONTENT_URI,
                arrayOf(RawContacts._ID),
                "${RawContacts.ACCOUNT_TYPE} = ?",
                arrayOf(pkg),
                null,
            )?.use { it.count > 0 } ?: false
        }.getOrDefault(false)
    }

    /** A name as it should be read aloud: no emoji or symbols. */
    fun sayable(name: String): String =
        name.replace(Regex("[^\\p{L}\\p{N}\\s'.-]"), " ").replace(Regex("\\s+"), " ").trim()
}
