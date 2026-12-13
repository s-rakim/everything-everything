//! "VoiceType, call mom": things you ask the phone to do, as opposed to words you dictate.
//!
//! A phrase is only an instruction when it starts with the app's name ("VoiceType, …",
//! "Hey VoiceType, …"), so "call mom later" said into a chat stays words in the chat.
//! The one exception is a question VoiceType has just asked ("Say stop to cancel",
//! "Which one?"): the answer to that needs no name in front.
//!
//! This module only works out what was asked. The app does it (Assistant.kt).

use regex::Regex;
use serde_json::{json, Value};
use std::sync::OnceLock;

use crate::commands::app;

macro_rules! rx {
    ($p:expr) => {{
        static R: OnceLock<Regex> = OnceLock::new();
        R.get_or_init(|| Regex::new(concat!("^(?:", $p, ")$")).unwrap())
    }};
}

/// Lowercase words only: punctuation, emoji and symbols become spaces.
pub fn plain(s: &str) -> String {
    let mut out = String::with_capacity(s.len());
    for c in s.chars().flat_map(char::to_lowercase) {
        if c.is_alphanumeric() || c == '\'' {
            out.push(c);
        } else {
            out.push(' ');
        }
    }
    out.split_whitespace().collect::<Vec<_>>().join(" ").replace('\'', "")
}

/// The rest of the phrase if it starts with VoiceType's name, else None.
pub fn addressed(phrase: &str) -> Option<String> {
    let p = plain(phrase);
    let m = rx!(r"(?:(?:hey|hi|ok|okay|yo) )?(?:voice ?type|voice types|voice tight|voicetype)(?: (.*))?").captures(&p)?;
    Some(m.get(1).map(|g| g.as_str().trim().to_string()).unwrap_or_default())
}

fn step(kind: &str) -> serde_json::Map<String, Value> {
    let mut m = serde_json::Map::new();
    m.insert("do".into(), json!(kind));
    m
}

const DIGIT_WORDS: &[(&str, &str)] = &[
    ("zero", "0"), ("oh", "0"), ("one", "1"), ("two", "2"), ("to", "2"), ("too", "2"), ("three", "3"),
    ("four", "4"), ("for", "4"), ("five", "5"), ("six", "6"), ("seven", "7"), ("eight", "8"), ("nine", "9"),
    ("star", "*"), ("hash", "#"), ("pound", "#"), ("hashtag", "#"),
];

/// "1 2 3", "one two three", "star 4", "0712 345 678" -> "123", "*4", "0712345678". None if any word isn't a key.
fn keys(words: &str) -> Option<String> {
    let mut out = String::new();
    for w in words.split_whitespace() {
        if w.chars().all(|c| c.is_ascii_digit()) {
            out.push_str(w);
        } else if let Some((_, d)) = DIGIT_WORDS.iter().find(|(k, _)| *k == w) {
            out.push_str(d);
        } else {
            return None;
        }
    }
    (!out.is_empty()).then_some(out)
}

/// The app a call goes through, as said: "whatsapp", "telegram", "phone". Any app name is kept as
/// said; the phone works out which installed app it means.
pub(crate) fn via_of(words: &str) -> String {
    let w = words.trim().trim_start_matches("the ").trim_start_matches("my ").trim();
    match w {
        "whatsapp" | "whats app" | "what's app" | "whatsup" | "whats up" | "watsapp" => "whatsapp".into(),
        "whatsapp business" | "whats app business" => "whatsapp business".into(),
        "phone" | "a normal call" | "normal" | "dialer" | "dialler" | "sim" | "line" | "phone book" | "phonebook"
        | "contacts" | "simu" | "laini" => "phone".into(),
        "insta" => "instagram".into(),
        "tik tok" => "tiktok".into(),
        "facebook messenger" => "messenger".into(),
        "google meet" | "duo" | "google duo" => "meet".into(),
        other => other.to_string(),
    }
}

/// Tap the first of these that's on the screen. `what` is how VoiceType says it.
fn press(labels: &[&str], what: &str) -> Value {
    json!({"do": "press", "labels": labels, "what": what})
}

fn seq(steps: Vec<Value>) -> Value {
    json!({"do": "seq", "steps": steps})
}

/// After something that makes the app ask a question (delete, unsend): read the choices, wait for one.
fn choices() -> Value {
    json!({"do": "choices"})
}

const ATTACH: &[&str] = &["attach", "attachment", "attach file", "add attachment", "attachments", "attach a file", "add media", "add photo", "plus", "more"];
const DELETE: &[&str] = &["delete", "delete message", "delete chat", "delete conversation", "unsend", "remove", "delete for me", "bin", "trash", "move to trash"];

fn ordinal(w: &str) -> Option<i64> {
    Some(match w {
        "first" | "1st" | "one" | "top" => 1,
        "second" | "2nd" | "two" => 2,
        "third" | "3rd" | "three" => 3,
        "fourth" | "4th" | "four" => 4,
        "fifth" | "5th" | "five" => 5,
        "sixth" | "6th" | "six" => 6,
        "last" | "latest" | "newest" | "bottom" => -1,
        _ => return None,
    })
}

/// Things done inside an app: like, repost, comments, attach a photo, delete a message, swipe.
/// Labels are tried in order against what the app shows (and tells screen readers).
fn in_app(s: &str) -> Option<Value> {
    const THING: &str = r"(?: (?:this|it|that|the|this one|the post|this post|the video|this video|the photo|this photo|the reel|this reel|the tweet|this tweet|the comment|this comment|the story))?";
    if rx!(r"(?:double tap to )?(?:like|heart|love)(?: (?:this|it|that|the|this one|the post|this post|the video|this video|the photo|this photo|the reel|this reel|the tweet|this tweet|the comment|this comment|the story))?").is_match(s) {
        return Some(press(&["like", "heart", "love", "like post", "like video", "like this post", "react", "favorite"], "Like"));
    }
    if rx!(r"(?:unlike|remove (?:the |my )?like|take back (?:the |my )?like)(?: (?:this|it|that|the post|this post|the video))?").is_match(s) {
        return Some(press(&["unlike", "liked", "remove like", "like"], "Unlike"));
    }
    let _ = THING;
    if rx!(r"(?:repost|retweet|reshare|share|forward)(?: (?:this|it|that|the post|this post|the video|this video|the message|this message|the tweet|this tweet))?").is_match(s) {
        return Some(press(&["repost", "retweet", "reshare", "share", "forward", "share via", "send"], "Share"));
    }
    if rx!(r"(?:(?:open|show|read|see|view|go to|check) )?(?:the )?comments|comment(?: on (?:this|it|that|the post|this post))?|add a comment").is_match(s) {
        return Some(press(&["comment", "comments", "view comments", "view all comments", "add a comment", "reply"], "Comments"));
    }
    if rx!(r"reply(?: to (?:this|it|that|the message|this message|them|him|her|the comment|this comment|the post))?").is_match(s) {
        return Some(press(&["reply", "reply to", "replies", "respond"], "Reply"));
    }
    if let Some(m) = rx!(r"(follow|unfollow|subscribe|unsubscribe|save|bookmark|mute|block|report|pin|unpin|archive|star|favourite|favorite)(?: (?:this|it|them|him|her|the post|this post|this account|this chat|the chat|this message|the message|the video|this video|the channel|this channel|the page|this page))?").captures(s) {
        let w = &m[1];
        let what = w[..1].to_uppercase() + &w[1..];
        let labels: Vec<&str> = match w {
            "save" | "bookmark" => vec!["save", "bookmark", "add bookmark", "saved", "save to collection"],
            "favourite" | "favorite" | "star" => vec!["star", "favourite", "favorite", "add to favourites"],
            other => vec![other],
        };
        return Some(press(&labels, &what));
    }
    // tabs and lists
    if let Some(m) = rx!(r"(?:(?:open|show|go to|switch to|check)(?: my| the)? )?(chats|my chats|messages|inbox|dms|direct messages|calls|call log|status|updates|communities|channels|groups|profile|my profile|reels|shorts|stories|explore|discover|for you|following|feed|search|home tab|subscriptions|library|archived(?: chats)?)").captures(s) {
        let w = m[1].trim_start_matches("my ");
        let labels: Vec<&str> = match w {
            "chats" => vec!["chats", "chat", "messages"],
            "messages" | "inbox" | "dms" | "direct messages" => vec!["messages", "inbox", "direct messages", "direct", "messenger", "chats", "dms"],
            "calls" | "call log" => vec!["calls", "recents", "call history"],
            "status" | "updates" => vec!["updates", "status"],
            "profile" => vec!["profile", "your profile", "me", "you", "account"],
            "reels" | "shorts" => vec!["reels", "shorts", "videos"],
            "explore" | "discover" => vec!["explore", "discover", "search and explore", "search"],
            "home tab" | "feed" => vec!["home", "feed"],
            "search" => vec!["search", "search or type", "search here"],
            other => vec![other],
        };
        let what = w[..1].to_uppercase() + &w[1..];
        let mut p = press(&labels, &what);
        // "open messages" on the home screen means the Messages app
        if let Some(crate::commands::Cmd::Launch(..)) = app(w) {
            p["or_open"] = json!(w);
        }
        return Some(p);
    }
    if let Some(m) = rx!(r"(?:open|go to|show|start)(?: the| my)? (?:chat|conversation|messages|dm|dms) with (.+)|(?:open|go to) (.+?)(?:'s| s) (?:chat|messages|conversation|dms|profile)|(?:message|text|dm) (.+)").captures(s) {
        let who = (1..=3).find_map(|i| m.get(i)).map(|g| g.as_str().trim()).unwrap_or("");
        return Some(json!({"do": "press", "labels": [who], "what": who, "fuzzy": true}));
    }
    // attachments
    if rx!(r"(?:send|share|attach|add|upload|post) (?:an? |the |some )?(?:image|images|photo|photos|picture|pictures|pic|pics|video|videos|media)(?: from (?:the |my )?(?:gallery|photos))?|(?:select|choose|pick|open|get) (?:an? |the )?(?:image|photo|picture|video|pic)s? from (?:the |my )?(?:gallery|photos)|open (?:the )?gallery(?: here)?").is_match(s) {
        return Some(seq(vec![
            press(ATTACH, "Attach"),
            press(&["gallery", "photos", "photos & videos", "photo & video library", "images", "image", "media", "photos and videos", "choose from library", "upload photo"], "Gallery"),
        ]));
    }
    if rx!(r"(?:send|share|attach|add|upload) (?:an? |the )?(?:document|documents|doc|file|files|pdf)").is_match(s) {
        return Some(seq(vec![
            press(ATTACH, "Attach"),
            press(&["document", "documents", "file", "files", "browse documents", "browse files"], "Document"),
        ]));
    }
    if rx!(r"(?:send|share|attach) (?:my |the |a )?(?:location|live location)").is_match(s) {
        return Some(seq(vec![press(ATTACH, "Attach"), press(&["location"], "Location")]));
    }
    if rx!(r"(?:send|share|attach) (?:a |the )?contact").is_match(s) {
        return Some(seq(vec![press(ATTACH, "Attach"), press(&["contact"], "Contact")]));
    }
    if rx!(r"(?:take|send|snap) (?:a |an )?(?:photo|picture|pic|selfie)(?: with (?:the )?camera)?|(?:open )?(?:the )?camera here").is_match(s) {
        return Some(press(&["camera", "take photo", "open camera", "capture", "shutter"], "Camera"));
    }
    if rx!(r"(?:record|send) (?:a )?voice (?:note|message)").is_match(s) {
        return Some(json!({"do": "hold", "labels": ["voice message", "record voice message", "hold to record", "voice note", "record"], "what": "Voice message", "ms": 0}));
    }
    // the nth thing in a list or grid
    if let Some(m) = rx!(r"(?:select|choose|pick|open|tap|play|click)(?: on)? (?:the )?(first|second|third|fourth|fifth|sixth|last|latest|newest|top|bottom|1st|2nd|3rd|4th|5th|6th)(?: one)?(?: (?:image|photo|picture|pic|video|item|file|document|chat|message|result|post|song|contact|email|link|option))?").captures(s) {
        return Some(json!({"do": "pick", "n": ordinal(&m[1])}));
    }
    if let Some(m) = rx!(r"(?:select|choose|pick|open|tap|play)(?: on)? (?:number|item|photo|image|result) (\w+)").captures(s) {
        if let Some(n) = ordinal(&m[1]).or_else(|| m[1].parse().ok()) {
            return Some(json!({"do": "pick", "n": n}));
        }
    }
    // files
    if rx!(r"(?:download|save)(?: (?:this|it|that|the file|this file|the document|this document|the image|this image|the photo|this photo|the video|this video|the attachment|this attachment|the pdf))?(?: to (?:my |the )?phone)?").is_match(s) {
        return Some(press(&["download", "save", "save to device", "save to phone", "download file", "save to gallery", "save image", "save video"], "Download"));
    }
    if rx!(r"(?:open |show |go to )?(?:my |the )?downloads(?: folder)?|(?:open |show )(?:my )?downloaded files").is_match(s) {
        return Some(json!({"do": "downloads"}));
    }
    if rx!(r"open (?:the |this |that )?(?:document|file|attachment|pdf|download)").is_match(s) {
        return Some(json!({"do": "open_file"}));
    }
    // deleting
    if let Some(m) = rx!(r"(?:delete|remove|unsend)(?: the| this| that| my)?(?: last| latest)? message(?: that says (.+)| saying (.+))?|unsend(?: it| that| this)?").captures(s) {
        let target = m.get(1).or(m.get(2)).map(|g| g.as_str().trim());
        let hold = match target {
            Some(t) => json!({"do": "hold", "labels": [t], "what": "the message", "fuzzy": true}),
            None => json!({"do": "hold", "last": true, "what": "the last message"}),
        };
        return Some(seq(vec![hold, press(DELETE, "Delete"), choices()]));
    }
    if let Some(m) = rx!(r"(?:delete|remove|clear)(?: the| this| my)? (?:chat|conversation|messages)(?: with (.+))?|(?:delete|remove) (.+?)(?:'s| s) chat").captures(s) {
        let who = m.get(1).or(m.get(2)).map(|g| g.as_str().trim());
        return Some(match who {
            Some(w) => seq(vec![
                json!({"do": "hold", "labels": [w], "what": w, "fuzzy": true}),
                press(DELETE, "Delete"),
                choices(),
            ]),
            None => seq(vec![
                press(&["more options", "more", "menu", "options", "settings"], "Menu"),
                press(&["delete chat", "clear chat", "delete conversation", "delete", "more"], "Delete chat"),
                choices(),
            ]),
        });
    }
    if let Some(m) = rx!(r"(?:delete|remove|trash|bin) (?:the |this |that )(.+)").captures(s) {
        let t = m[1].trim();
        if !matches!(t, "note" | "last note" | "latest note") {
            return Some(seq(vec![
                json!({"do": "hold", "labels": [t], "what": t, "fuzzy": true}),
                press(DELETE, "Delete"),
                choices(),
            ]));
        }
    }
    if let Some(m) = rx!(r"(?:long press|press and hold|hold down|hold)(?: on)?(?: the)? (.+)").captures(s) {
        let t = m[1].trim();
        return Some(match t {
            "last message" | "last one" | "latest message" => json!({"do": "hold", "last": true, "what": "the last message"}),
            _ => json!({"do": "hold", "labels": [t], "what": t, "fuzzy": true}),
        });
    }
    if rx!(r"(?:select|copy) (?:the |this )?(?:last |latest )?message").is_match(s) {
        return Some(json!({"do": "hold", "last": true, "what": "the last message"}));
    }
    // moving through feeds
    if let Some(m) = rx!(r"swipe (up|down|left|right)|(next|previous|last) (video|reel|post|short|tiktok|story|photo|picture|image)|(skip)(?: this)?(?: video| reel| story)?").captures(s) {
        let dir = if let Some(d) = m.get(1) {
            d.as_str().to_string()
        } else if m.get(4).is_some() {
            "up".into()
        } else {
            let next = &m[2] == "next";
            match &m[3] {
                "story" | "photo" | "picture" | "image" => if next { "left" } else { "right" },
                _ => if next { "up" } else { "down" },
            }
            .into()
        };
        return Some(json!({"do": "swipe", "dir": dir}));
    }
    if rx!(r"(?:play|pause|resume|stop)(?: (?:it|this|the video|this video|the music|the song|music|video|playback))?|(?:play|pause) music").is_match(s) && s != "stop" {
        return Some(json!({"do": "media", "key": "play_pause"}));
    }
    if rx!(r"(?:next|skip)(?: the)? (?:song|track)|skip").is_match(s) {
        return Some(json!({"do": "media", "key": "next"}));
    }
    if rx!(r"(?:previous|last|go back a) (?:song|track)").is_match(s) {
        return Some(json!({"do": "media", "key": "previous"}));
    }
    if let Some(m) = rx!(r"(?:turn )?(?:the )?volume (up|down)|turn (?:it )?(up|down)|(louder)|(quieter|softer)|(mute|unmute)(?: (?:it|the phone|the sound|the video))?").captures(s) {
        let dir = (1..=5).find_map(|i| m.get(i)).map(|g| g.as_str()).unwrap_or("up");
        let dir = match dir { "louder" => "up", "quieter" | "softer" => "down", d => d };
        return Some(json!({"do": "volume", "dir": dir}));
    }
    if let Some(m) = rx!(r"(?:search|look up|find)(?: for)? (.+?)(?: on (whatsapp|instagram|insta|tiktok|tik tok|twitter|x|youtube|facebook|spotify|chrome|google|maps|google maps|telegram|reddit|linkedin|play store|netflix|gmail|contacts))?").captures(s) {
        let text = m[1].trim();
        let mut steps = vec![];
        if let Some(a) = m.get(2) {
            steps.push(one(&format!("open {}", a.as_str()), None));
        }
        steps.push(json!({"do": "search", "text": text}));
        return Some(if steps.len() == 1 { steps.pop().unwrap() } else { seq(steps) });
    }
    if rx!(r"(?:select all|copy|paste|cut)(?: (?:it|this|that|the text))?").is_match(s) {
        return None; // the typing commands handle these
    }
    None
}

/// One instruction ("call mom on whatsapp", "go back", "take a note buy milk").
fn one(s: &str, context: Option<&str>) -> Value {
    let s = s.trim();
    // "call", "call them", "video call" with no name: the call button in the chat on the screen
    if let Some(m) = rx!(r"(?:(video) )?call(?: (?:them|him|her|this person|this chat|this contact|back))?|(?:start|make) (?:a |an )?(video|voice|audio)? ?call(?: here)?").captures(s) {
        let video = m.get(1).is_some() || m.get(2).is_some_and(|g| g.as_str() == "video");
        return if video {
            press(&["video call", "start video call", "video chat", "video"], "Video call")
        } else {
            press(&["voice call", "audio call", "call", "start call", "start voice call", "start audio call", "phone", "dial"], "Call")
        };
    }
    // calls: "call mom", "video call mom on whatsapp", "call mom on telegram video", "piga simu mama kwa whatsapp"
    if let Some(m) = rx!(r"(video )?(?:call|phone|ring|piga simu(?: kwa)?|mpigie)(?: to)? (.+?)(?: (?:on|through|via|kwa|with|using|in) (.+?))?( video| on video| video call)?").captures(s) {
        let who = m[2].trim().trim_start_matches("my ").to_string();
        let video = m.get(1).is_some() || m.get(4).is_some();
        // no app said: the phone decides (the app you're in if it can call, otherwise the phone book)
        let via = m.get(3).map(|g| via_of(g.as_str())).or(context.map(String::from));
        let mut st = step("call");
        if let Some(number) = keys(&who) {
            st.insert("number".into(), json!(number));
        } else {
            st.insert("who".into(), json!(who));
        }
        st.insert("via".into(), via.map_or(Value::Null, |v| json!(v)));
        st.insert("video".into(), json!(video));
        return Value::Object(st);
    }
    // keys during a call: "press 1", "dial 1 2 3", "bonyeza 1"
    if let Some(m) = rx!(r"(?:press|dial|type|enter|bonyeza|hit) (.+)").captures(s) {
        if let Some(k) = keys(&m[1]) {
            let mut st = step("keys");
            st.insert("keys".into(), json!(k));
            return Value::Object(st);
        }
    }
    // "VoiceType, keep out of this app": the app on screen joins the private list
    if rx!(r"(?:never|don't|dont|do not) (?:touch|use|open|read|go into|look at) this app(?: again)?|(?:keep|stay) out of this app|(?:make|keep) this app private|this app is private|block this app|(?:add this app to|put this app on) (?:the |my )?private (?:apps|list)").is_match(s) {
        return json!({"do": "private_app", "on": true});
    }
    if rx!(r"you can (?:use|touch|open|read) this app(?: again)?|unblock this app|this app (?:is not|isn't|isnt) private|(?:take|remove) this app (?:off|from) (?:the |my )?private (?:apps|list)").is_match(s) {
        return json!({"do": "private_app", "on": false});
    }
    // teaching VoiceType your words: "when I say the boss, I mean Jane Wanjiru"
    if let Some(m) = rx!(r"when i say (.+?),? (?:i mean|i am talking about|i'm talking about|im talking about|that means|it means|you should|do) (.+)").captures(s) {
        return json!({"do": "teach", "say": m[1].trim(), "mean": m[2].trim()});
    }
    if let Some(m) = rx!(r"forget what (.+?) means|stop (?:using|calling) (.+?) for .+").captures(s) {
        let say = m.get(1).or(m.get(2)).map(|g| g.as_str().trim()).unwrap_or("");
        return json!({"do": "untaught", "say": say});
    }
    // learning how you use the phone (needs the optional model)
    if let Some(m) = rx!(r"(?:start|begin|keep) (?:learning|watching|studying)(?: (?:how i use|my) (?:the |my )?phone)?(?: for)?(?: (?:a|one|1) (day|week)| (two|three|four|five|six|seven|2|3|4|5|6|7) days| (?:a )?couple of days)?|learn (?:how i use (?:the |my )?phone|my habits)(?: for)?(?: (?:a|one|1) (day|week)| (two|three|four|five|six|seven|2|3|4|5|6|7) days)?").captures(s) {
        let n = |w: &str| match w {
            "day" | "one" | "1" => 1, "two" | "2" => 2, "three" | "3" => 3, "four" | "4" => 4,
            "five" | "5" => 5, "six" | "6" => 6, _ => 7,
        };
        let days = [1, 2, 3, 4].iter().find_map(|&i| m.get(i)).map(|g| n(g.as_str())).unwrap_or(if s.contains("couple") { 2 } else { 3 });
        return json!({"do": "learn", "days": days});
    }
    if rx!(r"stop (?:learning|watching|studying)(?: how i use (?:the |my )?phone)?").is_match(s) {
        return json!({"do": "learn", "days": 0});
    }
    // notes before the app rules: "take a note delete the chat" is a note
    if let Some(m) = rx!(r"(?:take|make|write|add|save)(?: a| me a)? note(?: that| saying| to say)? (.+)|note(?: that)? (.+)|(?:remember|write down)(?: that)? (.+)|andika (.+)").captures(s) {
        let text = (1..=4).find_map(|i| m.get(i)).map(|g| g.as_str().trim().to_string()).unwrap_or_default();
        let mut st = step("note");
        st.insert("text".into(), json!(text));
        return Value::Object(st);
    }
    if !rx!(r"(?:open|launch|start|fungua) (?:my |the )?(?:notes|note)").is_match(s) {
        if let Some(v) = in_app(s) {
            return v;
        }
    }
    if let Some(m) = rx!(r"(?:open|launch|start|fungua) (.+)").captures(s) {
        let words = m[1].trim();
        let mut st = step("open");
        st.insert("app".into(), json!(words));
        if let Some(crate::commands::Cmd::Launch(name, pkgs)) = app(words) {
            st.insert("name".into(), json!(name));
            let (urls, apps): (Vec<&str>, Vec<&str>) = pkgs.split('|').partition(|p| p.starts_with("https://"));
            st.insert("packages".into(), json!(apps));
            if let Some(url) = urls.first() {
                st.insert("url".into(), json!(url));
            }
        }
        return Value::Object(st);
    }
    // notes
    if rx!(r"(?:read|show|what are|what's in|tell me)(?: me)? (?:my |the )?notes?").is_match(s) {
        return Value::Object(step("read_notes"));
    }
    if rx!(r"(?:delete|remove|erase) (?:my |the )?(?:last|latest) note").is_match(s) {
        return Value::Object(step("delete_note"));
    }
    if let Some(m) = rx!(r"(?:take|make|write|add|save)(?: a| me a)? note(?: that| saying| to say)? (.+)|note(?: that)? (.+)|(?:remember|write down)(?: that)? (.+)|andika (.+)").captures(s) {
        let text = (1..=4).find_map(|i| m.get(i)).map(|g| g.as_str().trim().to_string()).unwrap_or_default();
        let mut st = step("note");
        st.insert("text".into(), json!(text));
        return Value::Object(st);
    }
    // getting around
    let nav = |to: &str| {
        let mut st = step("nav");
        st.insert("to".into(), json!(to));
        Value::Object(st)
    };
    if rx!(r"(?:go )?back|go back a page|rudi(?: nyuma)?").is_match(s) {
        return nav("back");
    }
    if rx!(r"(?:go )?home|(?:go to )?(?:the )?home screen").is_match(s) {
        return nav("home");
    }
    if rx!(r"(?:show |open )?(?:the )?(?:recent apps|recents|app switcher|recent)").is_match(s) {
        return nav("recents");
    }
    if rx!(r"(?:show |open |pull down )?(?:the |my )?notifications").is_match(s) {
        return nav("notifications");
    }
    if rx!(r"(?:show |open )?(?:the )?quick settings").is_match(s) {
        return nav("quick_settings");
    }
    if let Some(m) = rx!(r"scroll (down|up|forward|back|backward)|(next|previous) page|page (down|up)").captures(s) {
        let w = (1..=3).find_map(|i| m.get(i)).map(|g| g.as_str()).unwrap_or("down");
        let mut st = step("scroll");
        st.insert("dir".into(), json!(if matches!(w, "down" | "forward" | "next") { "down" } else { "up" }));
        return Value::Object(st);
    }
    if rx!(r"(?:read|what's on|what is on|whats on|describe)(?: the| this| my)? screen|read (?:this|it|that)(?: to me)?|what am i looking at").is_match(s) {
        return Value::Object(step("read_screen"));
    }
    if let Some(m) = rx!(r"(?:tap|click|press|touch|select|bonyeza)(?: on)?(?: the)? (.+?)(?: button)?").captures(s) {
        let mut st = step("tap");
        st.insert("label".into(), json!(m[1].trim()));
        return Value::Object(st);
    }
    // answers
    if rx!(r"(?:what time is it|what's the time|whats the time|the time|time|saa ngapi)(?: now)?").is_match(s) {
        return Value::Object(step("time"));
    }
    if rx!(r"(?:what's the |whats the |what is the |what's today's |today's )?date(?: today)?|what day is it(?: today)?").is_match(s) {
        return Value::Object(step("date"));
    }
    if rx!(r"(?:how much |what's my |whats my |check (?:my |the )?)?battery(?: level| left)?|how's my battery|how is my battery").is_match(s) {
        return Value::Object(step("battery"));
    }
    if rx!(r"(?:talk to me|speak|read (?:aloud|out loud)|turn on (?:speech|talking|voice))(?: on)?").is_match(s) {
        let mut st = step("speech");
        st.insert("on".into(), json!(true));
        return Value::Object(st);
    }
    if rx!(r"(?:be quiet|quiet|stop talking|silent|silence|turn off (?:speech|talking|voice)|nyamaza)").is_match(s) {
        let mut st = step("speech");
        st.insert("on".into(), json!(false));
        return Value::Object(st);
    }
    if rx!(r"stop listening|stop|acha kusikiliza|go to sleep").is_match(s) {
        return Value::Object(step("stop_listening"));
    }
    if rx!(r"help|what can you do|what can i say|commands").is_match(s) {
        return Value::Object(step("help"));
    }
    let mut st = step("unknown");
    st.insert("heard".into(), json!(s));
    Value::Object(st)
}

/// "open whatsapp and call mom" -> [open whatsapp, call mom via whatsapp].
pub fn parse(rest: &str) -> Vec<Value> {
    if rest.is_empty() {
        return vec![Value::Object(step("listening"))];
    }
    // a note can contain "and": "take a note buy milk and eggs" stays one note
    let first = one(rest, None);
    if first["do"] == "note" || first["do"] == "teach" {
        return vec![first];
    }
    // "search for cats and dogs": keep a search whole too
    if first["do"] == "search" || (first["do"] == "seq" && first["steps"].as_array().is_some_and(|v| v.iter().any(|s| s["do"] == "search"))) {
        return flatten(vec![first]);
    }
    let parts: Vec<&str> = Regex::new(r" (?:and then|and|then|kisha|halafu|alafu|na) ").unwrap().split(rest).collect();
    let mut steps = vec![];
    let mut context: Option<String> = None;
    for part in parts {
        let st = one(part, context.as_deref());
        if st["do"] == "open" {
            // "open telegram and call mom": the call goes through Telegram
            context = st["app"].as_str().map(via_of);
        }
        steps.push(st);
    }
    // "call mom and dad" isn't two steps the second of which is unknown: keep it whole
    if steps.iter().any(|s| s["do"] == "unknown") && steps.len() > 1 {
        return flatten(vec![first]);
    }
    flatten(steps)
}

/// Expands sequences, and turns anything not understood into "tap whatever has that name":
/// "VoiceType, follow back" taps a Follow back button, in any app.
fn flatten(steps: Vec<Value>) -> Vec<Value> {
    let mut out = vec![];
    for st in steps {
        if st["do"] == "seq" {
            out.extend(st["steps"].as_array().cloned().unwrap_or_default());
        } else if st["do"] == "unknown" {
            let heard = st["heard"].as_str().unwrap_or("").to_string();
            let label = heard.trim_start_matches("tap ").trim_start_matches("the ").to_string();
            out.push(json!({"do": "press", "labels": [label], "what": label, "fuzzy": true, "guess": true}));
        } else {
            out.push(st);
        }
    }
    out
}

/// The answer to a question VoiceType asked: "stop", "yes", "the second one", "mom work".
pub fn answer(phrase: &str) -> Value {
    let p = plain(phrase);
    let p = addressed(&p).unwrap_or(p);
    if rx!(r"(?:no|nope|stop|cancel|don't|dont|wait|hang up|never mind|nevermind|acha|wacha|hapana|simama)(?: it| that| please| call)?.*").is_match(&p) {
        return json!({"answer": "cancel"});
    }
    if rx!(r"(?:yes|yeah|yep|ok|okay|sure|go|go ahead|do it|call|call now|now|ndio|sawa|yes please)").is_match(&p) {
        return json!({"answer": "yes"});
    }
    let n = match p.trim_start_matches("the ").trim_start_matches("number ").trim_end_matches(" one") {
        "one" | "1" | "first" | "moja" => Some(1),
        "two" | "2" | "second" | "to" | "too" | "mbili" => Some(2),
        "three" | "3" | "third" | "tatu" => Some(3),
        "four" | "4" | "fourth" | "for" | "nne" => Some(4),
        "five" | "5" | "fifth" | "tano" => Some(5),
        _ => None,
    };
    match n {
        Some(n) => json!({"answer": "pick", "n": n}),
        None => json!({"answer": "name", "text": p}),
    }
}

// ---- matching a spoken name to a contact ----------------------------------------------------------

const FAMILY: &[&[&str]] = &[
    &["mom", "mum", "mama", "mother", "mommy", "mummy", "mam", "ma", "mamaa", "mami", "mamii", "maman", "mutti"],
    &["dad", "daddy", "papa", "baba", "father", "pops", "pa", "dady", "papi", "fafa"],
    &["grandma", "granny", "grandmother", "nana", "shosho", "cucu", "nyanya", "gogo", "bibi"],
    &["grandpa", "grandfather", "granddad", "grandad", "guka", "babu", "kuka"],
    &["sister", "sis", "dada", "sista"],
    &["brother", "bro", "kaka", "bruh", "brathe"],
    &["wife", "wifey", "mke", "bibi yangu"],
    &["husband", "hubby", "mume"],
    &["auntie", "aunt", "aunty", "shangazi", "tata", "mamamdogo"],
    &["uncle", "mjomba", "babamdogo"],
];

fn family_of(word: &str) -> Option<usize> {
    FAMILY.iter().position(|g| g.contains(&word))
}

fn distance(a: &str, b: &str) -> usize {
    let a: Vec<char> = a.chars().collect();
    let b: Vec<char> = b.chars().collect();
    let mut prev: Vec<usize> = (0..=b.len()).collect();
    for i in 1..=a.len() {
        let mut cur = vec![i; b.len() + 1];
        for j in 1..=b.len() {
            let cost = usize::from(a[i - 1] != b[j - 1]);
            cur[j] = (prev[j] + 1).min(cur[j - 1] + 1).min(prev[j - 1] + cost);
        }
        prev = cur;
    }
    prev[b.len()]
}

fn similar(a: &str, b: &str) -> f64 {
    let longest = a.chars().count().max(b.chars().count());
    if longest == 0 {
        return 0.0;
    }
    1.0 - distance(a, b) as f64 / longest as f64
}

/// How well a spoken name fits one written name (0 = not at all, 100 = exactly).
fn score(spoken: &str, written: &str) -> u32 {
    let w = plain(written);
    if w.is_empty() {
        return 0; // an all-emoji name can't be said
    }
    if w == spoken {
        return 100;
    }
    let sw: Vec<&str> = spoken.split(' ').collect();
    let ww: Vec<&str> = w.split(' ').collect();
    if sw.iter().all(|s| ww.contains(s)) {
        return if ww[0] == sw[0] { 92 } else { 88 };
    }
    // "mom" for "Mama 🌹", "dad" for "Baba Kevo"
    if sw.len() == 1 {
        if let Some(f) = family_of(sw[0]) {
            if ww.iter().any(|x| family_of(x) == Some(f)) {
                return 85;
            }
        }
    }
    // mis-heard spellings: "shatsy" for "Schatzi", "jon" for "John"
    let whole = similar(spoken, &w);
    let best_word = ww.iter().map(|x| similar(&sw.join(""), x)).fold(0.0, f64::max);
    let sim = whole.max(best_word);
    if sim >= 0.6 {
        return (sim * 80.0) as u32;
    }
    0
}

/// Ranks contacts for a spoken name. Contacts: [{"id", "name", "nicknames": [...]}].
pub fn match_contacts(spoken: &str, contacts: &[Value]) -> Value {
    let spoken = plain(spoken);
    let spoken = spoken.trim_start_matches("my ").to_string();
    let mut scored: Vec<(u32, &Value)> = contacts
        .iter()
        .map(|c| {
            let mut best = score(&spoken, c["name"].as_str().unwrap_or(""));
            if let Some(nicks) = c["nicknames"].as_array() {
                for n in nicks {
                    best = best.max(score(&spoken, n.as_str().unwrap_or("")));
                }
            }
            (best, c)
        })
        .filter(|(s, _)| *s > 0)
        .collect();
    scored.sort_by(|a, b| b.0.cmp(&a.0));
    let top = scored.first().map(|s| s.0).unwrap_or(0);
    // everything as good as the best is a real choice; anything clearly worse isn't
    let picks: Vec<Value> = scored
        .iter()
        .filter(|(s, _)| *s + 5 >= top)
        .take(5)
        .map(|(s, c)| json!({"id": c["id"], "name": c["name"], "score": s}))
        .collect();
    let unsayable = contacts.iter().any(|c| plain(c["name"].as_str().unwrap_or("")).is_empty());
    json!({"matches": picks, "unsayable": unsayable && picks.is_empty()})
}

/// Your own words for things ("the boss" -> "jane wanjiru"), swapped in before the request is read.
/// A request that teaches or forgets a word is left alone.
pub fn with_aliases(rest: &str, aliases: &[Value]) -> String {
    if rx!(r"(?:when i say|forget what) .+").is_match(rest) {
        return rest.to_string();
    }
    let mut out = format!(" {rest} ");
    let mut pairs: Vec<(String, String)> = aliases
        .iter()
        .filter_map(|a| Some((plain(a["say"].as_str()?), plain(a["mean"].as_str()?))))
        .filter(|(s, m)| !s.is_empty() && !m.is_empty())
        .collect();
    // longest first, so "my big sister" wins over "sister"
    pairs.sort_by(|a, b| b.0.len().cmp(&a.0.len()));
    for (say, mean) in pairs {
        out = out.replace(&format!(" {say} "), &format!(" {mean} "));
    }
    out.trim().to_string()
}

/// One call from the app: {"op": "parse" | "answer" | "match" | "llm_prompt" | "llm_steps" | "profile", ...}.
pub fn handle(input: &Value) -> Value {
    match input["op"].as_str() {
        Some("parse") => match addressed(input["phrase"].as_str().unwrap_or("")) {
            Some(rest) => {
                let rest = with_aliases(&rest, input["aliases"].as_array().map(Vec::as_slice).unwrap_or(&[]));
                json!({"addressed": true, "rest": rest, "steps": parse(&rest)})
            }
            None => json!({"addressed": false}),
        },
        Some("llm_prompt") => crate::llm::prompt(input),
        Some("llm_steps") => crate::llm::steps(input["output"].as_str().unwrap_or("")),
        Some("profile") => json!({"lines": crate::llm::profile(&input["learned"])}),
        Some("private") => crate::privacy::handle(input),
        Some("answer") => answer(input["phrase"].as_str().unwrap_or("")),
        Some("match") => match_contacts(
            input["name"].as_str().unwrap_or(""),
            input["contacts"].as_array().map(Vec::as_slice).unwrap_or(&[]),
        ),
        _ => json!({"error": "unknown op"}),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn steps(p: &str) -> Vec<Value> {
        parse(&addressed(p).expect("addressed"))
    }

    #[test]
    fn only_when_addressed() {
        assert_eq!(addressed("call mom later"), None);
        assert_eq!(addressed("I told VoiceType to call mom"), None);
        assert_eq!(addressed("VoiceType, call mom.").as_deref(), Some("call mom"));
        assert_eq!(addressed("Hey Voice Type call mom").as_deref(), Some("call mom"));
        assert_eq!(addressed("voicetype").as_deref(), Some(""));
    }

    #[test]
    fn calls() {
        let s = steps("VoiceType, call mom");
        assert_eq!(s[0]["do"], "call");
        assert_eq!(s[0]["who"], "mom");
        assert_eq!(s[0]["via"], Value::Null);
        let s = steps("VoiceType call my mom on WhatsApp");
        assert_eq!((s[0]["who"].as_str(), s[0]["via"].as_str()), (Some("mom"), Some("whatsapp")));
        let s = steps("voicetype video call Schatzi");
        assert_eq!((s[0]["video"].as_bool(), s[0]["via"].as_str()), (Some(true), None));
        let s = steps("voicetype call mom on telegram");
        assert_eq!((s[0]["who"].as_str(), s[0]["via"].as_str()), (Some("mom"), Some("telegram")));
        let s = steps("voicetype video call dad on signal");
        assert_eq!((s[0]["who"].as_str(), s[0]["via"].as_str(), s[0]["video"].as_bool()), (Some("dad"), Some("signal"), Some(true)));
        let s = steps("voicetype call mom on the phone");
        assert_eq!(s[0]["via"], "phone");
        let s = steps("voicetype open instagram and call john");
        assert_eq!((s[1]["who"].as_str(), s[1]["via"].as_str()), (Some("john"), Some("instagram")));
        assert_eq!(steps("voicetype call")[0]["labels"][0], "voice call");
        assert_eq!(steps("voicetype video call")[0]["labels"][0], "video call");
        assert_eq!(steps("voicetype call them")[0]["do"], "press");
        let s = steps("voicetype call 0712 345 678");
        assert_eq!(s[0]["number"], "0712345678");
        let s = steps("voicetype open whatsapp and call mom");
        assert_eq!(s.len(), 2);
        assert_eq!(s[0]["do"], "open");
        assert_eq!(s[0]["name"], "WhatsApp");
        assert_eq!((s[1]["do"].as_str(), s[1]["via"].as_str()), (Some("call"), Some("whatsapp")));
        let s = steps("voicetype piga simu mama kwa whatsapp");
        assert_eq!((s[0]["who"].as_str(), s[0]["via"].as_str()), (Some("mama"), Some("whatsapp")));
    }

    #[test]
    fn other_steps() {
        assert_eq!(steps("voicetype press 1")[0]["keys"], "1");
        assert_eq!(steps("voicetype dial one two three star")[0]["keys"], "123*");
        assert_eq!(steps("voicetype press settings")[0]["do"], "tap");
        assert_eq!(steps("voicetype tap the send button")[0]["label"], "send");
        let n = steps("voicetype take a note buy milk and eggs");
        assert_eq!((n.len(), n[0]["text"].as_str()), (1, Some("buy milk and eggs")));
        assert_eq!(steps("voicetype read my notes")[0]["do"], "read_notes");
        assert_eq!(steps("voicetype go back")[0]["to"], "back");
        assert_eq!(steps("voicetype scroll down")[0]["dir"], "down");
        assert_eq!(steps("voicetype what's on the screen")[0]["do"], "read_screen");
        assert_eq!(steps("voicetype what time is it")[0]["do"], "time");
        assert_eq!(steps("voicetype be quiet")[0]["on"], false);
        assert_eq!(steps("voicetype")[0]["do"], "listening");
        // anything else taps the button with that name
        let g = steps("voicetype follow back");
        assert_eq!((g[0]["do"].as_str(), g[0]["labels"][0].as_str()), (Some("press"), Some("follow back")));
    }

    #[test]
    fn private_apps_by_voice() {
        assert_eq!(steps("VoiceType, never touch this app"), vec![json!({"do": "private_app", "on": true})]);
        assert_eq!(steps("VoiceType keep out of this app"), vec![json!({"do": "private_app", "on": true})]);
        assert_eq!(steps("VoiceType, you can use this app again"), vec![json!({"do": "private_app", "on": false})]);
        assert_eq!(handle(&json!({"op": "private", "pkg": "com.x8bit.bitwarden", "label": "Bitwarden"}))["why"], "passwords");
    }

    #[test]
    fn teaching_words_and_learning() {
        let t = steps("voicetype when I say the boss, I mean Jane Wanjiru");
        assert_eq!((t[0]["do"].as_str(), t[0]["say"].as_str(), t[0]["mean"].as_str()), (Some("teach"), Some("the boss"), Some("jane wanjiru")));
        assert_eq!(steps("voicetype forget what the boss means")[0]["say"], "the boss");
        let aliases = vec![json!({"say": "the boss", "mean": "Jane Wanjiru"}), json!({"say": "babe", "mean": "Amina"})];
        let h = handle(&json!({"op": "parse", "phrase": "VoiceType, call the boss on WhatsApp", "aliases": aliases}));
        assert_eq!(h["steps"][0]["who"], "jane wanjiru");
        assert_eq!(with_aliases("open the bossa nova app", &aliases), "open the bossa nova app");
        assert_eq!(with_aliases("forget what babe means", &aliases), "forget what babe means");
        assert_eq!(steps("voicetype start learning for a week")[0]["days"], 7);
        assert_eq!(steps("voicetype learn how I use my phone for 3 days")[0]["days"], 3);
        assert_eq!(steps("voicetype start learning")[0]["days"], 3);
        assert_eq!(steps("voicetype stop learning")[0]["days"], 0);
    }

    #[test]
    fn in_apps() {
        let does = |p: &str| -> Vec<String> {
            steps(p).iter().map(|s| s["do"].as_str().unwrap().to_string()).collect()
        };
        let first_label = |p: &str| steps(p)[0]["labels"][0].as_str().unwrap().to_string();
        assert_eq!(first_label("VoiceType, like this post"), "like");
        assert_eq!(first_label("voicetype like"), "like");
        assert_eq!(first_label("voicetype repost"), "repost");
        assert_eq!(first_label("voicetype open comments"), "comment");
        assert_eq!(first_label("voicetype reply"), "reply");
        assert_eq!(first_label("voicetype open chats"), "chats");
        assert_eq!(first_label("voicetype follow"), "follow");
        assert_eq!(first_label("voicetype open the chat with john"), "john");
        assert_eq!(does("voicetype send an image"), ["press", "press"]);
        assert_eq!(steps("voicetype select an image from the gallery")[1]["what"], "Gallery");
        assert_eq!(steps("voicetype send a document")[1]["what"], "Document");
        assert_eq!(steps("voicetype pick the second photo")[0]["n"], 2);
        assert_eq!(steps("voicetype open the last one")[0]["n"], -1);
        assert_eq!(first_label("voicetype download this file"), "download");
        assert_eq!(does("voicetype open downloads"), ["downloads"]);
        assert_eq!(does("voicetype open the document"), ["open_file"]);
        assert_eq!(does("voicetype delete the last message"), ["hold", "press", "choices"]);
        assert_eq!(steps("voicetype delete the message that says see you")[0]["labels"][0], "see you");
        assert_eq!(steps("voicetype delete the chat with john")[0]["labels"][0], "john");
        assert_eq!(does("voicetype delete this chat"), ["press", "press", "choices"]);
        assert_eq!(does("voicetype read my notes"), ["read_notes"]);
        assert_eq!(does("voicetype delete the last note"), ["delete_note"]);
        assert_eq!(steps("voicetype next video")[0]["dir"], "up");
        assert_eq!(steps("voicetype next story")[0]["dir"], "left");
        assert_eq!(steps("voicetype swipe right")[0]["dir"], "right");
        assert_eq!(steps("voicetype pause")[0]["key"], "play_pause");
        assert_eq!(does("voicetype stop"), ["stop_listening"]);
        assert_eq!(steps("voicetype volume up")[0]["dir"], "up");
        assert_eq!(steps("voicetype quieter")[0]["dir"], "down");
        let s = steps("voicetype search for cats and dogs on youtube");
        assert_eq!((s[0]["name"].as_str(), s[1]["text"].as_str()), (Some("YouTube"), Some("cats and dogs")));
        assert_eq!(does("voicetype open instagram and like this post"), ["open", "press"]);
        assert_eq!(steps("voicetype open tiktok")[0]["url"], "https://www.tiktok.com");
        assert_eq!(steps("voicetype open my notes")[0]["do"], "open");
        assert_eq!(does("voicetype take a note delete the chat"), ["note"]);
        assert_eq!(does("voicetype scroll up"), ["scroll"]);
        assert_eq!(does("voicetype go back"), ["nav"]);
        assert_eq!(does("voicetype call mom"), ["call"]);
        assert_eq!(does("voicetype take a photo"), ["press"]);
    }

    #[test]
    fn answers() {
        assert_eq!(answer("Stop!")["answer"], "cancel");
        assert_eq!(answer("no, don't")["answer"], "cancel");
        assert_eq!(answer("acha")["answer"], "cancel");
        assert_eq!(answer("Yes")["answer"], "yes");
        assert_eq!(answer("the second one")["n"], 2);
        assert_eq!(answer("number 3")["n"], 3);
        assert_eq!(answer("mom work")["answer"], "name");
    }

    #[test]
    fn contacts_with_emoji_and_family_names() {
        let contacts = vec![
            json!({"id": 1, "name": "Schatzi🌹", "nicknames": []}),
            json!({"id": 2, "name": "Mama ❤️", "nicknames": []}),
            json!({"id": 3, "name": "John Kamau", "nicknames": []}),
            json!({"id": 4, "name": "💕💕", "nicknames": ["Babe"]}),
            json!({"id": 5, "name": "John Otieno", "nicknames": []}),
            json!({"id": 6, "name": "🔥", "nicknames": []}),
        ];
        let ids = |name: &str| -> Vec<i64> {
            match_contacts(name, &contacts)["matches"].as_array().unwrap().iter().map(|m| m["id"].as_i64().unwrap()).collect()
        };
        assert_eq!(ids("Schatzi"), vec![1]);
        assert_eq!(ids("shatsi"), vec![1]); // mis-heard
        assert_eq!(ids("mom"), vec![2]);
        assert_eq!(ids("my mom"), vec![2]);
        assert_eq!(ids("babe"), vec![4]); // all-emoji name, found by its nickname
        assert_eq!(ids("john kamau"), vec![3]);
        let both = ids("john");
        assert_eq!(both.len(), 2); // two Johns: ask which
        assert!(ids("zebra").is_empty());
        assert_eq!(match_contacts("zebra", &contacts)["unsayable"], true);
    }
}
