package io.github.srakim.voicetype.testpad

import android.app.Activity
import android.graphics.Color
import android.os.Bundle
import android.text.Editable
import android.text.InputType
import android.text.TextWatcher
import android.util.Log
import android.view.Gravity
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.TextView

/** A bare chat screen: messages on top, a text box and a Send button underneath. Everything that
 * happens to the text box goes to the log (tag VTPad), which is how the emulator test reads it. */
class PadActivity : Activity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val sent = TextView(this).apply {
            id = 0x7f0a0001
            textSize = 17f
            setPadding(32, 32, 32, 32)
            gravity = Gravity.BOTTOM
            contentDescription = "sent messages"
        }
        val box = EditText(this).apply {
            id = 0x7f0a0002
            hint = "Message"
            textSize = 18f
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_MULTI_LINE or
                InputType.TYPE_TEXT_FLAG_CAP_SENTENCES
            maxLines = 5
            // the emulator test's password box: VoiceType must leave it alone
            if (intent.getBooleanExtra("password", false)) {
                hint = "Password"
                inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_PASSWORD
            }
            addTextChangedListener(object : TextWatcher {
                override fun beforeTextChanged(s: CharSequence?, start: Int, count: Int, after: Int) {}
                override fun onTextChanged(s: CharSequence?, start: Int, before: Int, count: Int) {}
                override fun afterTextChanged(s: Editable?) {
                    Log.i(TAG, "box: ${s ?: ""}".replace("\n", "\\n"))
                }
            })
        }
        val send = Button(this).apply {
            text = "➤"
            contentDescription = "Send"
            setOnClickListener {
                val msg = box.text.toString().trim()
                if (msg.isNotEmpty()) {
                    Log.i(TAG, "sent: $msg".replace("\n", "\\n"))
                    sent.append(if (sent.text.isEmpty()) msg else "\n$msg")
                    box.setText("")
                }
            }
        }
        val row = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            setPadding(16, 8, 16, 24)
            addView(box, LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f))
            addView(send, LinearLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT))
        }
        val page = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(Color.parseColor("#EFEAE2"))
            fitsSystemWindows = true
            addView(sent, LinearLayout.LayoutParams(MATCH_PARENT, 0, 1f))
            addView(row, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT))
        }
        box.setOnFocusChangeListener { _, has -> Log.i(TAG, "focus: $has") }
        setContentView(page)
        box.requestFocus()
    }

    override fun onWindowFocusChanged(hasFocus: Boolean) {
        super.onWindowFocusChanged(hasFocus)
        Log.i(TAG, "window: $hasFocus")
    }
}

private const val TAG = "VTPad"
