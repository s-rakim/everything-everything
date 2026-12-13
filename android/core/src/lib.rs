//! VoiceType's text engine for Android. The app hands it what the recogniser heard
//! plus the text box's contents, and gets back exactly what to change.

pub mod assistant;
pub mod llm;
pub mod privacy;
pub mod commands;
pub mod dictionary;
pub mod editor;
pub mod punct;

use serde::Serialize;

pub fn process_json(input: &str) -> String {
    let out = match serde_json::from_str::<editor::Request>(input) {
        Ok(req) => serde_json::to_string(&editor::process(req)),
        Err(e) => return failed(&format!("VoiceType got a request it couldn't read ({e}).")),
    };
    out.unwrap_or_else(|_| failed("Something went wrong there. Try again."))
}

fn failed(msg: &str) -> String {
    serde_json::json!({"action": "none", "sel_start": -1, "sel_end": -1,
                       "feedback": {"kind": "warn", "text": msg}})
    .to_string()
}

/// "VoiceType, call mom" and friends: see assistant.rs.
pub fn assistant_json(input: &str) -> String {
    match serde_json::from_str::<serde_json::Value>(input) {
        Ok(v) => assistant::handle(&v).to_string(),
        Err(_) => r#"{"error":"bad request"}"#.into(),
    }
}

#[derive(Serialize)]
struct Section {
    title: &'static str,
    rows: Vec<[&'static str; 2]>,
}

/// The voice command list the app shows, as JSON.
pub fn commands_json() -> String {
    let sections: Vec<Section> = commands::help()
        .into_iter()
        .map(|(title, rows)| Section { title, rows: rows.into_iter().map(|(a, b)| [a, b]).collect() })
        .collect();
    serde_json::to_string(&sections).unwrap_or_else(|_| "[]".into())
}

#[cfg(target_os = "android")]
mod jni_glue {
    use jni::objects::{JClass, JString};
    use jni::sys::jstring;
    use jni::JNIEnv;
    use std::panic::{catch_unwind, AssertUnwindSafe};

    fn answer(env: &mut JNIEnv, out: String) -> jstring {
        env.new_string(out).map(|s| s.into_raw()).unwrap_or(std::ptr::null_mut())
    }

    #[no_mangle]
    pub extern "system" fn Java_io_github_srakim_voicetype_Core_process<'l>(
        mut env: JNIEnv<'l>,
        _class: JClass<'l>,
        request: JString<'l>,
    ) -> jstring {
        let input: String = match env.get_string(&request) {
            Ok(s) => s.into(),
            Err(_) => return answer(&mut env, super::failed("VoiceType couldn't read that request.")),
        };
        let out = catch_unwind(AssertUnwindSafe(|| super::process_json(&input)))
            .unwrap_or_else(|_| super::failed("Something went wrong there. Try again."));
        answer(&mut env, out)
    }

    #[no_mangle]
    pub extern "system" fn Java_io_github_srakim_voicetype_Core_assistant<'l>(
        mut env: JNIEnv<'l>,
        _class: JClass<'l>,
        request: JString<'l>,
    ) -> jstring {
        let input: String = match env.get_string(&request) {
            Ok(s) => s.into(),
            Err(_) => return answer(&mut env, r#"{"error":"bad request"}"#.into()),
        };
        let out = catch_unwind(AssertUnwindSafe(|| super::assistant_json(&input)))
            .unwrap_or_else(|_| r#"{"error":"crashed"}"#.into());
        answer(&mut env, out)
    }

    #[no_mangle]
    pub extern "system" fn Java_io_github_srakim_voicetype_Core_commands<'l>(
        mut env: JNIEnv<'l>,
        _class: JClass<'l>,
    ) -> jstring {
        let out = catch_unwind(super::commands_json).unwrap_or_else(|_| "[]".into());
        answer(&mut env, out)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::{json, Value};

    /// Says `phrase` into a box holding `text` with the cursor at `|` (or a selection
    /// between `[` and `]`), applies the answer the way the phone would, and returns
    /// the box afterwards in the same notation plus the reply.
    struct Phone {
        text: String,
        sel: (usize, usize),
        session: Value,
        mode: Value,
        dictionary: Value,
        readable: bool,
    }

    impl Phone {
        fn new(marked: &str) -> Phone {
            let mut p = Phone { text: String::new(), sel: (0, 0), session: json!({}), mode: Value::Null, dictionary: json!({}), readable: true };
            p.set(marked);
            p
        }

        fn set(&mut self, marked: &str) {
            if let (Some(a), Some(b)) = (marked.find('['), marked.find(']')) {
                self.text = marked.replace(['[', ']'], "");
                self.sel = (a, b - 1);
            } else {
                let at = marked.find('|').unwrap_or(marked.len());
                self.text = marked.replace('|', "");
                self.sel = (at, at);
            }
        }

        fn show(&self) -> String {
            let (a, b) = self.sel;
            if a == b {
                format!("{}|{}", &self.text[..a], &self.text[a..])
            } else {
                format!("{}[{}]{}", &self.text[..a], &self.text[a..b], &self.text[b..])
            }
        }

        fn say(&mut self, phrase: &str) -> Value {
            let u = |b: usize| editor::utf16_at_byte(&self.text, b);
            let req = json!({
                "phrase": phrase,
                "text": if self.readable { self.text.clone() } else { String::new() },
                "sel_start": u(self.sel.0), "sel_end": u(self.sel.1),
                "readable": self.readable, "mode": self.mode, "dictionary": self.dictionary,
                "session": self.session,
            });
            let out: Value = serde_json::from_str(&process_json(&req.to_string())).unwrap();
            self.session = out["session"].clone();
            self.mode = out["mode"].clone();
            if self.readable {
                if let Some(t) = out["text"].as_str() {
                    self.text = t.to_string();
                }
                let b = |k: &str| editor::byte_at_utf16(&self.text, out[k].as_i64().unwrap());
                self.sel = (b("sel_start"), b("sel_end"));
            } else if let Some(e) = out.get("edit").filter(|e| e["paste"] == true) {
                // only pasting works here
                self.text.insert_str(self.sel.0, e["insert"].as_str().unwrap());
                self.sel.0 += e["insert"].as_str().unwrap().len();
                self.sel.1 = self.sel.0;
            }
            out
        }
    }

    fn fb(out: &Value) -> String {
        out["feedback"]["text"].as_str().unwrap_or("").to_string()
    }

    /// The phrases the emulator run in CI says, in the same order (android/ci/emulator_test.py).
    #[test]
    fn emulator_script() {
        let mut p = Phone::new("|");
        p.say("hello from the emulator");
        assert_eq!(p.show(), "Hello from the emulator|");
        p.say("scratch that");
        assert_eq!(p.show(), "|");
        p.say("is it working question mark");
        assert_eq!(p.show(), "Is it working?|");
        let out = p.say("send it");
        assert_eq!((out["action"].as_str(), out["key"].as_str()), (Some("key"), Some("send")));
    }

    #[test]
    fn dictation_fits_the_text_around_it() {
        let mut p = Phone::new("");
        p.say("hello there");
        assert_eq!(p.show(), "Hello there|");
        p.say("how are you question mark");
        assert_eq!(p.show(), "Hello there how are you?|");
        p.say("fine thanks");
        assert_eq!(p.show(), "Hello there how are you? Fine thanks|");
        p.set("Dear Sam,|");
        p.say("new paragraph thanks for coming");
        assert_eq!(p.show(), "Dear Sam,\n\nThanks for coming|");
    }

    #[test]
    fn mid_sentence_insertions() {
        let mut p = Phone::new("I think |is great");
        p.say("The plan.");
        assert_eq!(p.show(), "I think the plan |is great");
        let mut p = Phone::new("We met|today");
        p.say("Sam");
        assert_eq!(p.show(), "We met Sam |today");
    }

    #[test]
    fn replacing_a_selection_keeps_its_case() {
        let mut p = Phone::new("the [report] is late.");
        p.say("Summary.");
        assert_eq!(p.show(), "the summary| is late.");
    }

    #[test]
    fn scratch_restore_undo_redo() {
        let mut p = Phone::new("");
        p.say("first part.");
        p.say("second part.");
        let out = p.say("scratch that");
        assert_eq!(fb(&out), "Removed “Second part.”");
        assert_eq!(p.show(), "First part.|");
        p.say("restore that");
        assert_eq!(p.show(), "First part. Second part.|");
        p.say("undo that");
        assert_eq!(p.show(), "First part.|");
        p.say("redo that");
        assert_eq!(p.show(), "First part. Second part.|");
        p.say("delete that twice");
        assert_eq!(p.show(), "|");
    }

    #[test]
    fn typing_by_hand_in_between_keeps_bookmarks_right() {
        let mut p = Phone::new("");
        p.say("hello world.");
        // the user types at the start of the box
        p.text = format!("Note: {}", p.text);
        p.sel = (p.text.len(), p.text.len());
        p.say("scratch that");
        assert_eq!(p.show(), "Note: |");
    }

    #[test]
    fn selecting_and_case() {
        let mut p = Phone::new("");
        p.say("one fish period two fish period red fish period");
        p.say("select previous sentence");
        assert_eq!(p.show(), "One fish. Two fish. [Red fish.]");
        p.say("select previous sentence");
        assert_eq!(p.show(), "One fish. [Two fish.] Red fish.");
        p.say("uppercase that");
        assert_eq!(p.show(), "One fish. TWO FISH.| Red fish.");
        p.say("lowercase that");
        assert_eq!(p.show(), "One fish. two fish.| Red fish.");
        p.say("select red fish");
        assert_eq!(p.show(), "One fish. two fish. [Red fish].");
        p.say("blue fish");
        assert_eq!(p.show(), "One fish. two fish. Blue fish|.");
        p.say("select all");
        assert_eq!(p.show(), "[One fish. two fish. Blue fish.]");
    }

    #[test]
    fn words_lines_keys() {
        let mut p = Phone::new("first line\nsecond line here|");
        p.say("delete last 2 words");
        assert_eq!(p.show(), "first line\nsecond |");
        p.say("delete line");
        assert_eq!(p.show(), "first line|");
        p.say("backspace 4 times");
        assert_eq!(p.show(), "first |");
        p.say("go to the start");
        assert_eq!(p.show(), "|first ");
        let out = p.say("press enter");
        assert_eq!(out["action"], "key");
        assert_eq!(out["key"], "enter");
        assert_eq!(p.show(), "\n|first ");
        let out = p.say("send it");
        assert_eq!((out["action"].as_str(), out["key"].as_str()), (Some("key"), Some("send")));
    }

    #[test]
    fn modes_and_controls() {
        let mut p = Phone::new("");
        p.say("caps lock on");
        p.say("shout this");
        assert_eq!(p.show(), "SHOUT THIS|");
        p.say("caps lock off");
        let out = p.say("pause listening");
        assert_eq!((out["action"].as_str(), out["control"].as_str()), (Some("control"), Some("pause")));
        let out = p.say("open youtube");
        assert_eq!(out["control"], "launch:YouTube|com.google.android.youtube|https://www.youtube.com");
        let out = p.say("add McAllister to my dictionary");
        assert_eq!(out["control"], "dict_add:McAllister");
        p.dictionary = json!({"words": ["McAllister"], "swaps": [["my email", "sam@example.com"]]});
        p.say("ask mcallister for my email");
        assert_eq!(p.show(), "SHOUT THIS ask McAllister for sam@example.com|");
    }

    #[test]
    fn unreadable_boxes_only_take_additions() {
        let mut p = Phone::new("");
        p.readable = false;
        p.say("hello there.");
        p.say("how are you");
        assert_eq!(p.show(), "Hello there. How are you|");
        let out = p.say("select all");
        assert_eq!(out["action"], "select");
        let out = p.say("scratch that");
        assert_eq!(out["action"], "none");
        assert_eq!(out["feedback"]["kind"], "warn");
    }

    #[test]
    fn utf16_offsets_for_emoji_and_accents() {
        let mut p = Phone::new("Café 😀 |");
        p.say("see you");
        assert_eq!(p.show(), "Café 😀 see you|");
        let req = json!({"phrase": "scratch that", "text": p.text, "sel_start": -1, "sel_end": -1, "session": p.session});
        let out: Value = serde_json::from_str(&process_json(&req.to_string())).unwrap();
        assert_eq!(out["text"], "Café 😀 ");
        assert_eq!(out["sel_start"], 8); // C a f é space 😀(2) space
        assert_eq!(out["edit"], json!({"start": 8, "end": 15, "insert": "", "paste": false}));
    }

    #[test]
    fn previews_and_bad_input() {
        let out: Value = serde_json::from_str(&process_json(
            r#"{"phrase":"voice type rocks","preview":true,"dictionary":{"swaps":[["voice type","VoiceType"]]}}"#,
        ))
        .unwrap();
        assert_eq!(out["feedback"], json!({"kind": "partial", "text": "VoiceType rocks"}));
        let out: Value = serde_json::from_str(&process_json("not json")).unwrap();
        assert_eq!(out["feedback"]["kind"], "warn");
        assert!(commands_json().contains("scratch that"));
    }
}
