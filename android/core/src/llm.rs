//! The optional on-device model, for requests the built-in commands don't understand.
//!
//! The model never acts on its own. It's asked to answer with the same steps the rules
//! produce (see assistant.rs), a grammar holds it to that shape while it writes, and
//! `steps()` checks and tidies the answer before the phone runs any of it.
//!
//! Everything it's told comes from this phone: what's on the screen now, what VoiceType
//! learned while you used the phone (if you let it), and requests that worked before.

use serde_json::{json, Map, Value};

use crate::assistant::{plain, via_of};

const SYSTEM: &str = "You are VoiceType, a voice assistant that works an Android phone for someone who can't easily use the screen. \
Turn the request into steps. Answer with a JSON list holding one step. Use two only when one tap opens a menu you then pick from, or to search inside an app you open. The steps:
{\"do\":\"press\",\"labels\":[\"end call\"]} taps a button. Use the names of buttons on the screen when one fits
{\"do\":\"call\",\"who\":\"sister\",\"via\":\"telegram\",\"video\":false} calls a person; via is the app named, or null
{\"do\":\"open\",\"app\":\"whatsapp\"} opens an app
{\"do\":\"search\",\"text\":\"cats\"} searches in the app on screen
{\"do\":\"note\",\"text\":\"buy bread\"} saves a note
{\"do\":\"nav\",\"to\":\"back\"} back, home, recents, notifications or quick_settings
{\"do\":\"scroll\",\"dir\":\"down\"} scrolls the screen up or down
{\"do\":\"swipe\",\"dir\":\"up\"} up is the next video or reel, down the previous, left the next story or photo
{\"do\":\"pick\",\"n\":1} opens the first item of the list on screen; -1 is the last
{\"do\":\"media\",\"key\":\"play_pause\"} play_pause, next or previous for music and videos
{\"do\":\"volume\",\"dir\":\"up\"} up is louder, down is quieter, or mute, unmute
{\"do\":\"keys\",\"keys\":\"1\"} presses digits on the keypad during a call
{\"do\":\"read_screen\"} reads out what's on the screen
{\"do\":\"time\"} says the time, {\"do\":\"date\"} today's date, {\"do\":\"battery\"} how much charge is left, {\"do\":\"read_notes\"} the saved notes
{\"do\":\"say\",\"text\":\"...\"} a short spoken answer, when nothing else fits
Never invent people, apps or buttons.";

/// Worked examples, the same on every request so the phone can keep them ready.
const EXAMPLES: &[(&str, &str)] = &[
    (
        "App on screen: Instagram. Buttons: Home, Reels, Like, Comment, Share, Save, Messenger, Profile\nRequest: give this post a heart",
        r#"[{"do":"press","labels":["like"]}]"#,
    ),
    (
        "App on screen: Phone. Buttons: Mute, Keypad, Speaker, Add call, End call\nRequest: i'm done, put the phone down",
        r#"[{"do":"press","labels":["end call"]}]"#,
    ),
    (
        "App on screen: Home screen.\nRequest: ring my sister on telegram",
        r#"[{"do":"call","who":"sister","via":"telegram","video":false}]"#,
    ),
    (
        "App on screen: Home screen.\nRequest: let me see what's new on tiktok",
        r#"[{"do":"open","app":"tiktok"}]"#,
    ),
    (
        "App on screen: TikTok. Buttons: Following, For You, Like video, Comments, Share video, Profile\nRequest: show me another one",
        r#"[{"do":"swipe","dir":"up"}]"#,
    ),
    (
        "App on screen: WhatsApp. Buttons: Back, Brian, Voice call, Video call, Attach, Camera, Emoji\nRequest: share a picture with him",
        r#"[{"do":"press","labels":["attach"]},{"do":"press","labels":["gallery","photos"]}]"#,
    ),
    (
        "App on screen: YouTube. Buttons: Pause video, Next video, Like this video, Share, Save to playlist\nRequest: it's too loud",
        r#"[{"do":"volume","dir":"down"}]"#,
    ),
    (
        "App on screen: Gmail. Buttons: Search in mail, Compose, Inbox\nRequest: what does it say",
        r#"[{"do":"read_screen"}]"#,
    ),
    (
        "App on screen: Home screen.\nRequest: is my phone about to die",
        r#"[{"do":"battery"}]"#,
    ),
    (
        "App on screen: Chrome.\nRequest: what's the weather like",
        r#"[{"do":"say","text":"I can't check the weather without the internet. Try opening a weather app."}]"#,
    ),
];

/// The shape every answer must have, in llama.cpp's grammar notation.
const GRAMMAR: &str = r#"root ::= "[" step "]" | "[" press "," press "]" | "[" open "," (search | press) "]"
step ::= call | press | hold | open | search | note | nav | scroll | swipe | pick | media | volume | keys | simple | say
call ::= "{\"do\":\"call\",\"who\":" str ",\"via\":" (str | "null") ",\"video\":" ("true" | "false") "}"
press ::= "{\"do\":\"press\",\"labels\":[" label ("," label)? "]}"
hold ::= "{\"do\":\"hold\",\"labels\":[" label "]}"
open ::= "{\"do\":\"open\",\"app\":" str "}"
search ::= "{\"do\":\"search\",\"text\":" str "}"
note ::= "{\"do\":\"note\",\"text\":" str "}"
nav ::= "{\"do\":\"nav\",\"to\":\"" ("back" | "home" | "recents" | "notifications" | "quick_settings") "\"}"
scroll ::= "{\"do\":\"scroll\",\"dir\":\"" ("up" | "down") "\"}"
swipe ::= "{\"do\":\"swipe\",\"dir\":\"" ("up" | "down" | "left" | "right") "\"}"
pick ::= "{\"do\":\"pick\",\"n\":" ("-1" | [1-9]) "}"
media ::= "{\"do\":\"media\",\"key\":\"" ("play_pause" | "next" | "previous") "\"}"
volume ::= "{\"do\":\"volume\",\"dir\":\"" ("up" | "down" | "mute" | "unmute") "\"}"
keys ::= "{\"do\":\"keys\",\"keys\":\"" [0-9*#]{1,20} "\"}"
simple ::= "{\"do\":\"" ("read_screen" | "time" | "date" | "battery" | "read_notes") "\"}"
say ::= "{\"do\":\"say\",\"text\":" long "}"
str ::= "\"" chr{1,60} "\""
long ::= "\"" chr{1,240} "\""
chr ::= [^"\\\x7F\x00-\x1F] | "\\" ["\\/nt]
"#;

/// The grammar for one request: the buttons on the screen (and ones they often use) are
/// offered whole, which small models pick far more reliably than they spell.
pub fn grammar(screen: &[String]) -> String {
    let mut seen = std::collections::HashSet::new();
    let names: Vec<String> = screen
        .iter()
        .map(|l| plain(l))
        .filter(|l| !l.is_empty() && l.len() <= 40 && seen.insert(l.clone()))
        .take(60)
        .map(|l| format!("\"\\\"{}\\\"\"", l.replace('\\', "").replace('"', "")))
        .collect();
    let label = if names.is_empty() { "label ::= str".to_string() } else { format!("label ::= {} | str", names.join(" | ")) };
    format!("{GRAMMAR}{label}\n")
}

fn num(v: &Value) -> f64 {
    v.as_f64().unwrap_or(0.0)
}

/// The keys of a {name: count} map, most counted first.
fn top(map: &Value, n: usize) -> Vec<String> {
    let mut items: Vec<(&String, f64)> = map.as_object().map(|m| m.iter().map(|(k, v)| (k, num(v))).collect()).unwrap_or_default();
    items.sort_by(|a, b| b.1.partial_cmp(&a.1).unwrap_or(std::cmp::Ordering::Equal).then(a.0.cmp(b.0)));
    items.into_iter().take(n).map(|(k, _)| k.clone()).collect()
}

fn list(names: &[String]) -> String {
    match names.len() {
        0 => String::new(),
        1 => names[0].clone(),
        n => format!("{} and {}", names[..n - 1].join(", "), names[n - 1]),
    }
}

fn app_name<'a>(learned: &'a Value, pkg: &'a str) -> &'a str {
    learned["apps"][pkg]["name"].as_str().unwrap_or(pkg)
}

fn when(hours: &Value) -> Option<&'static str> {
    let h: Vec<f64> = hours.as_array()?.iter().map(num).collect();
    if h.len() != 24 || h.iter().sum::<f64>() < 5.0 {
        return None;
    }
    let part = |a: usize, b: usize| h[a..b].iter().sum::<f64>();
    let parts = [
        ("mostly in the morning", part(5, 12)),
        ("mostly in the afternoon", part(12, 17)),
        ("mostly in the evening", part(17, 22)),
        ("mostly late at night", part(22, 24) + part(0, 5)),
    ];
    let total: f64 = h.iter().sum();
    let best = parts.iter().max_by(|a, b| a.1.partial_cmp(&b.1).unwrap())?;
    (best.1 / total > 0.5).then_some(best.0)
}

/// What VoiceType learned, in a few plain sentences. Shown on the home screen and given to the model.
pub fn profile(learned: &Value) -> Vec<String> {
    let mut lines = vec![];
    let opens: Map<String, Value> = learned["apps"]
        .as_object()
        .map(|m| m.iter().map(|(k, v)| (k.clone(), v["opens"].clone())).collect())
        .unwrap_or_default();
    let apps = top(&Value::Object(opens), 6);
    if !apps.is_empty() {
        let named: Vec<String> = apps
            .iter()
            .map(|p| {
                let name = app_name(learned, p).to_string();
                match when(&learned["apps"][p]["hours"]) {
                    Some(w) => format!("{name} ({w})"),
                    None => name,
                }
            })
            .collect();
        lines.push(format!("Apps they use most: {}.", list(&named)));
    }
    for pkg in &apps {
        let people = top(&learned["people"][pkg], 6);
        if !people.is_empty() {
            lines.push(format!("On {} they talk with {}.", app_name(learned, pkg), list(&people)));
        }
        let calls = top(&learned["calls"][pkg], 4);
        if !calls.is_empty() {
            lines.push(format!("They call {} on {}.", list(&calls), app_name(learned, pkg)));
        }
    }
    lines
}

/// What they usually tap in this app, and in what order: "Attach, then Gallery".
fn habits(learned: &Value, pkg: &str) -> Option<String> {
    let taps = top(&learned["taps"][pkg], 10);
    if taps.is_empty() {
        return None;
    }
    let mut s = format!("They often tap: {}.", taps.join(", "));
    let paths = top(&learned["paths"][pkg], 3);
    if !paths.is_empty() {
        let p: Vec<String> = paths.iter().map(|p| p.replace('>', " then ")).collect();
        s.push_str(&format!(" Usually {}.", p.join("; ")));
    }
    Some(s)
}

fn words(s: &str) -> Vec<String> {
    plain(s).split_whitespace().filter(|w| w.len() > 2).map(String::from).collect()
}

/// Past requests that worked, the most like this one first.
fn similar<'a>(phrase: &str, history: &'a [Value], n: usize) -> Vec<&'a Value> {
    let mine = words(phrase);
    let mut scored: Vec<(usize, usize, &Value)> = history
        .iter()
        .enumerate()
        .filter(|(_, h)| h["say"].is_string() && h["steps"].is_array())
        .map(|(i, h)| {
            let theirs = words(h["say"].as_str().unwrap_or(""));
            (mine.iter().filter(|w| theirs.contains(w)).count(), i, h)
        })
        .filter(|(s, _, _)| *s > 0)
        .collect();
    scored.sort_by(|a, b| b.0.cmp(&a.0).then(b.1.cmp(&a.1)));
    scored.into_iter().take(n).map(|(_, _, h)| h).collect()
}

fn context(app: &Value, screen: &[Value], learned: &Value) -> String {
    let name = app["name"].as_str().filter(|s| !s.is_empty()).unwrap_or("Home screen");
    let labels: Vec<&str> = screen.iter().filter_map(Value::as_str).filter(|l| !l.is_empty()).take(30).collect();
    let mut s = format!("App on screen: {name}.");
    if !labels.is_empty() {
        s.push_str(&format!(" Buttons: {}", labels.join(", ")));
    }
    if let Some(h) = app["pkg"].as_str().and_then(|p| habits(learned, p)) {
        s.push('\n');
        s.push_str(&h);
    }
    s
}

/// The conversation to give the model: instructions, worked examples, then this request.
pub fn prompt(input: &Value) -> Value {
    let phrase = input["phrase"].as_str().unwrap_or("").trim();
    let learned = &input["learned"];
    let mut system = SYSTEM.to_string();
    let about = profile(learned);
    if !about.is_empty() {
        system.push_str("\n\nWhat you know about this person:\n");
        system.push_str(&about.join("\n"));
    }
    let mut messages = vec![json!({"role": "system", "content": system})];
    for (user, steps) in EXAMPLES {
        messages.push(json!({"role": "user", "content": user}));
        messages.push(json!({"role": "assistant", "content": steps}));
    }
    let history = input["history"].as_array().map(Vec::as_slice).unwrap_or(&[]);
    for h in similar(phrase, history, 4).into_iter().rev() {
        messages.push(json!({"role": "user", "content": format!("Request: {}", h["say"].as_str().unwrap_or(""))}));
        messages.push(json!({"role": "assistant", "content": h["steps"].to_string()}));
    }
    let screen = input["screen"].as_array().map(Vec::as_slice).unwrap_or(&[]);
    messages.push(json!({
        "role": "user",
        "content": format!("{}\nRequest: {phrase}", context(&input["app"], screen, learned)),
    }));
    let mut labels: Vec<String> = screen.iter().filter_map(Value::as_str).map(String::from).collect();
    if let Some(pkg) = input["app"]["pkg"].as_str() {
        labels.extend(top(&learned["taps"][pkg], 20));
    }
    json!({"messages": messages, "grammar": grammar(&labels)})
}

fn text(v: &Value, max: usize) -> Option<String> {
    let s = v.as_str()?.trim();
    (!s.is_empty()).then(|| s.chars().take(max).collect())
}

const DELETING: &[&str] = &["delete", "remove", "unsend", "clear", "trash", "bin", "erase"];

/// Checks the model's answer and turns it into steps the phone can run. Anything unexpected is dropped.
pub fn steps(output: &str) -> Value {
    let parsed: Value = match serde_json::from_str(output.trim()) {
        Ok(v) => v,
        Err(_) => return json!({"ok": false, "error": "not json"}),
    };
    let Some(list) = parsed.as_array() else {
        return json!({"ok": false, "error": "not a list"});
    };
    let mut out = vec![];
    for s in list.iter().take(4) {
        let kind = s["do"].as_str().unwrap_or("");
        let step = match kind {
            "call" => {
                let Some(who) = text(&s["who"], 60) else { continue };
                let via = text(&s["via"], 40).map(|v| via_of(&v.to_lowercase())).filter(|v| v != "null");
                // a number goes through the rules, which know about digits
                let said = format!("voicetype call {who}");
                let mut st = crate::assistant::parse(&plain(&said).replacen("voicetype ", "", 1))
                    .into_iter()
                    .next()
                    .unwrap_or_else(|| json!({"do": "call", "who": who}));
                if st["do"] != "call" {
                    st = json!({"do": "call", "who": plain(&who)});
                }
                st["via"] = via.map_or(Value::Null, Value::from);
                st["video"] = json!(s["video"].as_bool().unwrap_or(false));
                st
            }
            "press" | "hold" => {
                let labels: Vec<String> = s["labels"]
                    .as_array()
                    .map(|a| a.iter().filter_map(|l| text(l, 60)).map(|l| l.to_lowercase()).take(4).collect())
                    .unwrap_or_default();
                if labels.is_empty() {
                    continue;
                }
                let what = {
                    let l = &labels[0];
                    l[..1].to_uppercase() + &l[1..]
                };
                let deleting = kind == "press" && labels.iter().any(|l| DELETING.iter().any(|d| l.contains(d)));
                out.push(json!({"do": kind, "labels": labels, "what": what, "fuzzy": true}));
                if deleting {
                    out.push(json!({"do": "choices"}));
                }
                continue;
            }
            "open" => {
                let Some(app) = text(&s["app"], 40) else { continue };
                let parsed = crate::assistant::parse(&format!("open {}", plain(&app)));
                match parsed.into_iter().next() {
                    Some(st) if st["do"] == "open" => st,
                    _ => json!({"do": "open", "app": plain(&app)}),
                }
            }
            "search" | "note" => {
                let Some(t) = text(&s["text"], 200) else { continue };
                json!({"do": kind, "text": t})
            }
            "say" => {
                let Some(t) = text(&s["text"], 240) else { continue };
                json!({"do": "say", "text": t})
            }
            "nav" => match s["to"].as_str() {
                Some(to @ ("back" | "home" | "recents" | "notifications" | "quick_settings")) => json!({"do": "nav", "to": to}),
                _ => continue,
            },
            "scroll" => match s["dir"].as_str() {
                Some(d @ ("up" | "down")) => json!({"do": "scroll", "dir": d}),
                _ => continue,
            },
            "swipe" => match s["dir"].as_str() {
                Some(d @ ("up" | "down" | "left" | "right")) => json!({"do": "swipe", "dir": d}),
                _ => continue,
            },
            "volume" => match s["dir"].as_str() {
                Some(d @ ("up" | "down" | "mute" | "unmute")) => json!({"do": "volume", "dir": d}),
                _ => continue,
            },
            "media" => match s["key"].as_str() {
                Some(k @ ("play_pause" | "next" | "previous")) => json!({"do": "media", "key": k}),
                _ => continue,
            },
            "pick" => match s["n"].as_i64() {
                Some(n) if n == -1 || (1..=9).contains(&n) => json!({"do": "pick", "n": n}),
                _ => continue,
            },
            "keys" => match s["keys"].as_str() {
                Some(k) if !k.is_empty() && k.len() <= 20 && k.chars().all(|c| c.is_ascii_digit() || c == '*' || c == '#') => {
                    json!({"do": "keys", "keys": k})
                }
                _ => continue,
            },
            "read_screen" | "time" | "date" | "battery" | "read_notes" => json!({"do": kind}),
            _ => continue,
        };
        out.push(step);
    }
    if out.is_empty() {
        return json!({"ok": false, "error": "no steps"});
    }
    let said = describe(&out);
    json!({"ok": true, "steps": out, "describe": said})
}

/// The model's guess in words, to check before doing it: "tap Attach, then Gallery".
pub fn describe(steps: &[Value]) -> String {
    let s = |v: &Value, k: &str| v[k].as_str().unwrap_or("").to_string();
    let parts: Vec<String> = steps
        .iter()
        .filter_map(|st| {
            Some(match st["do"].as_str()? {
                "call" => {
                    let who = s(st, "who");
                    let who = if who.is_empty() { s(st, "number") } else { who };
                    let how = if st["video"].as_bool() == Some(true) { "video call" } else { "call" };
                    match st["via"].as_str() {
                        Some(v) if v != "phone" => format!("{how} {who} on {}", cap(v)),
                        _ => format!("{how} {who}"),
                    }
                }
                "press" => format!("tap {}", s(st, "what")),
                "hold" => format!("press and hold {}", s(st, "what")),
                "open" => format!("open {}", if s(st, "name").is_empty() { cap(&s(st, "app")) } else { s(st, "name") }),
                "search" => format!("search for {}", s(st, "text")),
                "note" => format!("save a note saying {}", s(st, "text")),
                "nav" => match s(st, "to").as_str() {
                    "back" => "go back".into(),
                    "home" => "go to the home screen".into(),
                    "recents" => "show your recent apps".into(),
                    "notifications" => "open your notifications".into(),
                    _ => "open quick settings".into(),
                },
                "scroll" => format!("scroll {}", s(st, "dir")),
                "swipe" => format!("swipe {}", s(st, "dir")),
                "volume" => match s(st, "dir").as_str() {
                    "up" => "turn the volume up".into(),
                    "down" => "turn the volume down".into(),
                    "mute" => "mute the sound".into(),
                    _ => "turn the sound back on".into(),
                },
                "media" => match s(st, "key").as_str() {
                    "next" => "skip to the next one".into(),
                    "previous" => "go back to the last one".into(),
                    _ => "play or pause".into(),
                },
                "pick" => match st["n"].as_i64() {
                    Some(-1) => "open the last one".into(),
                    Some(n) => format!("open number {n} on the list"),
                    None => return None,
                },
                "keys" => format!("press {}", s(st, "keys").chars().map(String::from).collect::<Vec<_>>().join(" ")),
                "read_screen" => "read the screen".into(),
                "read_notes" => "read your notes".into(),
                "time" => "tell you the time".into(),
                "date" => "tell you the date".into(),
                "battery" => "tell you the battery level".into(),
                _ => return None,
            })
        })
        .collect();
    parts.join(", then ")
}

fn cap(s: &str) -> String {
    let mut c = s.chars();
    c.next().map(|f| f.to_uppercase().collect::<String>() + c.as_str()).unwrap_or_default()
}

#[cfg(test)]
mod tests {
    use super::*;

    fn learned() -> Value {
        let mut hours = vec![0; 24];
        hours[19] = 9;
        hours[20] = 6;
        hours[8] = 2;
        json!({
            "apps": {
                "com.whatsapp": {"name": "WhatsApp", "opens": 40, "hours": hours},
                "com.instagram.android": {"name": "Instagram", "opens": 12, "hours": vec![0; 24]},
            },
            "people": {"com.whatsapp": {"Mom": 12, "John": 3}},
            "calls": {"com.whatsapp": {"Mom": 4}},
            "taps": {"com.whatsapp": {"Attach": 5, "Gallery": 4, "Voice call": 2}},
            "paths": {"com.whatsapp": {"Attach>Gallery": 4}},
        })
    }

    #[test]
    fn profile_reads_like_sentences() {
        let p = profile(&learned());
        assert_eq!(p[0], "Apps they use most: WhatsApp (mostly in the evening) and Instagram.");
        assert_eq!(p[1], "On WhatsApp they talk with Mom and John.");
        assert_eq!(p[2], "They call Mom on WhatsApp.");
        assert!(profile(&json!({})).is_empty());
    }

    #[test]
    fn prompt_has_examples_history_and_the_screen() {
        let p = prompt(&json!({
            "phrase": "send her a photo",
            "app": {"pkg": "com.whatsapp", "name": "WhatsApp"},
            "screen": ["Voice call", "Attach", "Camera"],
            "learned": learned(),
            "history": [
                {"say": "send a photo to john", "steps": [{"do": "press", "labels": ["attach"]}]},
                {"say": "what time is it", "steps": [{"do": "time"}]},
            ],
        }));
        let m = p["messages"].as_array().unwrap();
        assert!(m[0]["content"].as_str().unwrap().contains("They call Mom on WhatsApp."));
        let last = m.last().unwrap()["content"].as_str().unwrap();
        assert!(last.starts_with("App on screen: WhatsApp. Buttons: Voice call, Attach, Camera"));
        assert!(last.contains("Usually Attach then Gallery."));
        assert!(last.ends_with("Request: send her a photo"));
        // the similar past request is there, the unrelated one isn't
        let all = p["messages"].to_string();
        assert!(all.contains("send a photo to john"));
        assert!(!all.contains("what time is it"));
        assert_eq!(m.len(), 1 + EXAMPLES.len() * 2 + 2 + 1);
    }

    #[test]
    fn guesses_in_words() {
        let r = steps(r#"[{"do":"press","labels":["Attach"]},{"do":"press","labels":["Gallery"]}]"#);
        assert_eq!(r["describe"], "tap Attach, then tap Gallery");
        let r = steps(r#"[{"do":"call","who":"mom","via":"telegram","video":true}]"#);
        assert_eq!(r["describe"], "video call mom on Telegram");
        let r = steps(r#"[{"do":"open","app":"tiktok"},{"do":"search","text":"cats"}]"#);
        assert_eq!(r["describe"], "open TikTok, then search for cats");
        let r = steps(r#"[{"do":"volume","dir":"down"}]"#);
        assert_eq!(r["describe"], "turn the volume down");
    }

    #[test]
    fn answers_are_checked() {
        let s = steps(r#"[{"do":"press","labels":["Like","Heart"]}]"#);
        assert_eq!(s["steps"][0]["labels"], json!(["like", "heart"]));
        assert_eq!(s["steps"][0]["what"], "Like");
        let s = steps(r#"[{"do":"call","who":"Mom ❤️","via":"Telegram","video":false}]"#);
        assert_eq!((s["steps"][0]["who"].as_str(), s["steps"][0]["via"].as_str()), (Some("mom"), Some("telegram")));
        let s = steps(r#"[{"do":"call","who":"0712 345 678","via":null,"video":false}]"#);
        assert_eq!(s["steps"][0]["number"], "0712345678");
        let s = steps(r#"[{"do":"open","app":"Insta"}]"#);
        assert_eq!(s["steps"][0]["name"], "Instagram");
        let s = steps(r#"[{"do":"press","labels":["delete for everyone"]}]"#);
        assert_eq!(s["steps"][1]["do"], "choices");
        let s = steps(r#"[{"do":"format_phone"},{"do":"nav","to":"sideways"},{"do":"time"}]"#);
        assert_eq!(s["steps"].as_array().unwrap().len(), 1);
        assert_eq!(steps("sure! here you go")["ok"], false);
        assert_eq!(steps("[]")["ok"], false);
    }
}
