//! Phrases said on their own that do something instead of being typed. Mostly the
//! same list as the desktop app, minus the things a phone can't do (key combos)
//! and plus a few it can (send, go to the end).

use regex::{Captures, Regex};
use std::sync::OnceLock;

macro_rules! rx {
    ($p:expr) => {{
        static RX: OnceLock<Regex> = OnceLock::new();
        RX.get_or_init(|| Regex::new(concat!("^(?:", $p, ")$")).unwrap())
    }};
}

#[derive(Clone, Debug, PartialEq)]
pub enum Cmd {
    Scratch(usize),
    Restore,
    Undo,
    Redo,
    SelectLast,
    SelectUnit { paragraph: bool, previous: bool },
    Line { delete: bool },
    SelectAll,
    Transform(&'static str),
    Mode { which: &'static str, state: &'static str },
    DeleteWords(usize),
    Backspace(usize),
    DeleteForward(usize),
    Space(usize),
    Ui(&'static str),
    DictAdd(Option<String>),
    Text(String),
    Raw(String),
    Phrase(String),
    Key(&'static str),
    Move(&'static str, usize),
    OpenUrl(String),
    Launch(&'static str, &'static str),
    NotHere(&'static str),
}

const NATO: &[(&str, &str)] = &[
    ("alpha", "a"), ("alfa", "a"), ("bravo", "b"), ("charlie", "c"), ("delta", "d"), ("echo", "e"),
    ("foxtrot", "f"), ("golf", "g"), ("hotel", "h"), ("india", "i"), ("juliet", "j"), ("juliett", "j"),
    ("kilo", "k"), ("lima", "l"), ("mike", "m"), ("november", "n"), ("oscar", "o"), ("papa", "p"),
    ("quebec", "q"), ("romeo", "r"), ("sierra", "s"), ("tango", "t"), ("uniform", "u"), ("victor", "v"),
    ("whiskey", "w"), ("whisky", "w"), ("xray", "x"), ("yankee", "y"), ("zulu", "z"),
];

// how recognisers tend to write single spoken letters
const SOUNDALIKE: &[(&str, &str)] = &[
    ("ay", "a"), ("bee", "b"), ("be", "b"), ("see", "c"), ("sea", "c"), ("dee", "d"), ("ee", "e"), ("ef", "f"),
    ("eff", "f"), ("gee", "g"), ("aitch", "h"), ("eye", "i"), ("jay", "j"), ("kay", "k"), ("el", "l"),
    ("ell", "l"), ("em", "m"), ("en", "n"), ("oh", "o"), ("pee", "p"), ("queue", "q"), ("cue", "q"),
    ("are", "r"), ("ar", "r"), ("es", "s"), ("ess", "s"), ("tea", "t"), ("tee", "t"), ("you", "u"),
    ("vee", "v"), ("ex", "x"), ("why", "y"), ("zee", "z"), ("zed", "z"),
];

const NUMBERS: &[(&str, usize)] = &[
    ("a", 1), ("one", 1), ("once", 1), ("two", 2), ("twice", 2), ("to", 2), ("too", 2), ("three", 3),
    ("thrice", 3), ("four", 4), ("for", 4), ("five", 5), ("six", 6), ("seven", 7), ("eight", 8),
    ("nine", 9), ("ten", 10),
];

const SITES: &[(&str, &str)] = &[
    ("google", "https://www.google.com"), ("youtube", "https://www.youtube.com"),
    ("gmail", "https://mail.google.com"), ("google docs", "https://docs.google.com"),
    ("new doc", "https://docs.new"), ("new google doc", "https://docs.new"),
    ("google drive", "https://drive.google.com"), ("google maps", "https://maps.google.com"),
    ("maps", "https://maps.google.com"), ("google calendar", "https://calendar.google.com"),
    ("calendar", "https://calendar.google.com"), ("amazon", "https://www.amazon.com"),
    ("wikipedia", "https://www.wikipedia.org"), ("whatsapp web", "https://web.whatsapp.com"),
    ("chatgpt", "https://chatgpt.com"), ("chat gpt", "https://chatgpt.com"),
    ("linkedin", "https://www.linkedin.com"), ("facebook", "https://www.facebook.com"),
    ("instagram", "https://www.instagram.com"), ("netflix", "https://www.netflix.com"),
    ("twitter", "https://x.com"), ("reddit", "https://www.reddit.com"),
    ("outlook web", "https://outlook.live.com"), ("google translate", "https://translate.google.com"),
];

// spoken name -> (shown name, package names to try)
const APPS: &[(&str, &str, &str)] = &[
    ("whatsapp", "WhatsApp", "com.whatsapp|com.whatsapp.w4b"),
    ("word", "Word", "com.microsoft.office.word|com.microsoft.office.officehubrow"),
    ("microsoft word", "Word", "com.microsoft.office.word|com.microsoft.office.officehubrow"),
    ("excel", "Excel", "com.microsoft.office.excel|com.microsoft.office.officehubrow"),
    ("powerpoint", "PowerPoint", "com.microsoft.office.powerpoint|com.microsoft.office.officehubrow"),
    ("power point", "PowerPoint", "com.microsoft.office.powerpoint|com.microsoft.office.officehubrow"),
    ("outlook", "Outlook", "com.microsoft.office.outlook"),
    ("teams", "Teams", "com.microsoft.teams"),
    ("microsoft teams", "Teams", "com.microsoft.teams"),
    ("notes", "Notes", "com.google.android.keep|com.samsung.android.app.notes"),
    ("keep", "Keep", "com.google.android.keep"),
    ("google keep", "Keep", "com.google.android.keep"),
    ("notepad", "Notes", "com.google.android.keep|com.samsung.android.app.notes"),
    ("calculator", "Calculator", "com.google.android.calculator|com.sec.android.app.popupcalculator"),
    ("messages", "Messages", "com.google.android.apps.messaging|com.samsung.android.messaging"),
    ("telegram", "Telegram", "org.telegram.messenger"),
    ("chrome", "Chrome", "com.android.chrome"),
    ("docs", "Docs", "com.google.android.apps.docs.editors.docs"),
    ("google docs app", "Docs", "com.google.android.apps.docs.editors.docs"),
    // social and everyday apps; a web address at the end is the fallback when the app isn't installed
    ("instagram", "Instagram", "com.instagram.android|https://www.instagram.com"),
    ("insta", "Instagram", "com.instagram.android|https://www.instagram.com"),
    ("tiktok", "TikTok", "com.zhiliaoapp.musically|com.ss.android.ugc.trill|com.zhiliaoapp.musically.go|https://www.tiktok.com"),
    ("tik tok", "TikTok", "com.zhiliaoapp.musically|com.ss.android.ugc.trill|com.zhiliaoapp.musically.go|https://www.tiktok.com"),
    ("twitter", "X", "com.twitter.android|https://x.com"),
    ("x", "X", "com.twitter.android|https://x.com"),
    ("facebook", "Facebook", "com.facebook.katana|com.facebook.lite|https://www.facebook.com"),
    ("messenger", "Messenger", "com.facebook.orca|com.facebook.mlite"),
    ("youtube", "YouTube", "com.google.android.youtube|https://www.youtube.com"),
    ("snapchat", "Snapchat", "com.snapchat.android"),
    ("threads", "Threads", "com.instagram.barcelona|https://www.threads.net"),
    ("linkedin", "LinkedIn", "com.linkedin.android|https://www.linkedin.com"),
    ("reddit", "Reddit", "com.reddit.frontpage|https://www.reddit.com"),
    ("netflix", "Netflix", "com.netflix.mediaclient|https://www.netflix.com"),
    ("spotify", "Spotify", "com.spotify.music"),
    ("signal", "Signal", "org.thoughtcrime.securesms"),
    ("gmail", "Gmail", "com.google.android.gm|https://mail.google.com"),
    ("maps", "Maps", "com.google.android.apps.maps|https://maps.google.com"),
    ("google maps", "Maps", "com.google.android.apps.maps|https://maps.google.com"),
    ("photos", "Photos", "com.google.android.apps.photos|com.sec.android.gallery3d|com.miui.gallery"),
    ("gallery", "Gallery", "com.sec.android.gallery3d|com.miui.gallery|com.google.android.apps.photos"),
    ("files", "Files", "com.google.android.apps.nbu.files|com.sec.android.app.myfiles|com.android.documentsui"),
    ("my files", "Files", "com.sec.android.app.myfiles|com.google.android.apps.nbu.files"),
    ("play store", "Play Store", "com.android.vending"),
    ("contacts", "Contacts", "com.google.android.contacts|com.samsung.android.app.contacts|com.android.contacts"),
    ("phone", "Phone", "com.google.android.dialer|com.samsung.android.dialer|com.android.dialer"),
    ("dialer", "Phone", "com.google.android.dialer|com.samsung.android.dialer|com.android.dialer"),
    ("clock", "Clock", "com.google.android.deskclock|com.sec.android.app.clockpackage"),
    ("calendar", "Calendar", "com.google.android.calendar|com.samsung.android.calendar"),
    ("camera", "Camera", "com.google.android.GoogleCamera|com.sec.android.app.camera|com.android.camera2|com.android.camera"),
    // calling apps, for "call Mom on Viber"
    ("whatsapp business", "WhatsApp Business", "com.whatsapp.w4b"),
    ("viber", "Viber", "com.viber.voip"),
    ("skype", "Skype", "com.skype.raider|com.skype.m2"),
    ("discord", "Discord", "com.discord"),
    ("meet", "Meet", "com.google.android.apps.tachyon|com.google.android.apps.meetings"),
    ("google meet", "Meet", "com.google.android.apps.tachyon|com.google.android.apps.meetings"),
    ("duo", "Meet", "com.google.android.apps.tachyon"),
    ("line", "LINE", "jp.naver.line.android"),
    ("wechat", "WeChat", "com.tencent.mm"),
    ("imo", "imo", "com.imo.android.imoim"),
    ("botim", "BOTIM", "im.thebot.messenger"),
    ("zoom", "Zoom", "us.zoom.videomeetings"),
    ("threema", "Threema", "ch.threema.app"),
];

const TLDS: &str = r"com|org|net|io|ai|app|dev|edu|gov|co dot uk|co|uk|ca|de|fr|us|me|tv|info|ng|za|in|au";

pub fn normalize(raw: &str) -> String {
    let s: String = raw
        .to_lowercase()
        .replace(['+', '-'], " ")
        .replace('\u{2019}', "'")
        .chars()
        .map(|c| if c.is_alphanumeric() || c == '_' || c == '\'' || c.is_whitespace() { c } else { ' ' })
        .collect();
    s.split_whitespace().collect::<Vec<_>>().join(" ")
}

fn lookup<'a, T: Copy>(table: &'a [(&'a str, T)], key: &str) -> Option<T> {
    table.iter().find(|(k, _)| *k == key).map(|(_, v)| *v)
}

/// "three", "3", "twice" -> 3. None for anything that isn't a count.
fn count_of(word: Option<&str>) -> Option<usize> {
    let Some(w) = word.map(str::trim) else { return Some(1) };
    if !w.is_empty() && w.chars().all(|c| c.is_ascii_digit()) {
        return Some(w.parse::<usize>().unwrap_or(100).clamp(1, 100));
    }
    lookup(NUMBERS, w)
}

fn group<'a>(m: &'a Captures, i: usize) -> Option<&'a str> {
    m.get(i).map(|g| g.as_str())
}

pub fn spell(words: &str) -> String {
    let mut out = String::new();
    let mut upper = false;
    for tok in words.replace("x ray", "xray").split_whitespace() {
        match tok {
            "capital" | "cap" | "uppercase" | "upper" | "big" => {
                upper = true;
                continue;
            }
            "space" => out.push(' '),
            "dash" | "hyphen" => out.push('-'),
            "dot" | "period" | "point" => out.push('.'),
            "underscore" => out.push('_'),
            _ => {
                let one = tok.chars().count() == 1 || tok.chars().all(|c| c.is_ascii_digit());
                let ch = if one { tok } else { lookup(NATO, tok).or_else(|| lookup(SOUNDALIKE, tok)).unwrap_or(tok) };
                if upper {
                    out.push_str(&ch.to_uppercase());
                } else {
                    out.push_str(ch);
                }
            }
        }
        upper = false;
    }
    out
}

fn caps_words(style: &str, words: &str) -> String {
    match style {
        "all caps" => words.to_uppercase(),
        "lowercase" | "lower case" => words.to_lowercase(),
        _ => words.split_whitespace().map(crate::punct::capitalise).collect::<Vec<_>>().join(" "),
    }
}

fn site_url(words: &str) -> Option<String> {
    if let Some(url) = lookup(SITES, words) {
        return Some(url.to_string());
    }
    static DOMAIN: OnceLock<Regex> = OnceLock::new();
    let rx = DOMAIN.get_or_init(|| Regex::new(&format!(r"^([a-z0-9 ]+?) dot ({TLDS})$")).unwrap());
    let m = rx.captures(words)?;
    let name = m[1].replace(" dot ", ".").replace(' ', "");
    Some(format!("https://{name}.{}", m[2].replace(" dot ", ".")))
}

pub(crate) fn app(words: &str) -> Option<Cmd> {
    APPS.iter().find(|(k, _, _)| *k == words).map(|(_, name, pkgs)| Cmd::Launch(name, pkgs))
}

const NO_COMBOS: &str = "Key combinations need a keyboard. On the phone, try “press copy”, “press paste” or “select all”.";

fn press(words: &str) -> Option<Cmd> {
    let mut words = words;
    let mut n = 1;
    if let Some(m) = rx!(r"(.+?) (?:(\w+) times?|(twice|thrice))").captures(words) {
        if let Some(c) = count_of(group(&m, 2).or(group(&m, 3))) {
            words = m.get(1).unwrap().as_str();
            n = c;
        }
    }
    Some(match words {
        "emoji" | "emojis" | "emoji picker" | "emoji panel" => Cmd::NotHere("Use the emoji key on your keyboard for that one."),
        "settings" | "preferences" => Cmd::Ui("settings"),
        "help" | "learn" | "commands" => Cmd::Ui("help"),
        "enter" | "return" => Cmd::Key("enter"),
        "send" => Cmd::Key("send"),
        "copy" => Cmd::Key("copy"),
        "cut" => Cmd::Key("cut"),
        "paste" => Cmd::Key("paste"),
        "select all" => Cmd::SelectAll,
        "undo" => Cmd::Undo,
        "redo" => Cmd::Redo,
        "tab" => Cmd::Raw("\t".repeat(n)),
        "space" | "space bar" | "spacebar" => Cmd::Space(n),
        "backspace" | "back space" => Cmd::Backspace(n),
        "delete" => Cmd::DeleteForward(n),
        "left" | "left arrow" | "arrow left" => Cmd::Move("left", n),
        "right" | "right arrow" | "arrow right" => Cmd::Move("right", n),
        "home" => Cmd::Move("line_start", 1),
        "end" => Cmd::Move("line_end", 1),
        "print" | "new tab" | "close tab" | "save" | "find" | "new window" | "bold" | "italic" | "underline" | "escape"
        | "esc" | "up" | "down" | "page up" | "page down" => Cmd::NotHere(NO_COMBOS),
        _ => {
            if let Some(cmd) = app(words) {
                return Some(cmd);
            }
            if let Some(url) = site_url(words) {
                return Some(Cmd::OpenUrl(url));
            }
            let mut tokens = words.split(' ');
            let first = tokens.next().unwrap_or("");
            if matches!(first, "control" | "ctrl" | "shift" | "alt" | "option" | "command" | "cmd" | "windows" | "win" | "super" | "meta")
                || rx!(r"f ?\d{1,2}").is_match(words)
            {
                return Some(Cmd::NotHere(NO_COMBOS));
            }
            return None;
        }
    })
}

const TRANSFORM: &[(&str, &str)] = &[
    ("uppercase", "upper"), ("upper case", "upper"), ("all caps", "upper"), ("lowercase", "lower"),
    ("lower case", "lower"), ("capitalize", "capitalize"), ("capitalise", "capitalize"), ("cap", "capitalize"),
    ("title case", "title"),
];

const NO_FORMAT: &str = "Bold, italic and underline need the app's own buttons. Plain text boxes don't have them.";

/// The command a whole phrase stands for, if it is one.
pub fn parse(raw: &str) -> Option<Cmd> {
    let s = normalize(raw);
    if s.is_empty() || s.split(' ').count() > 9 {
        return None;
    }
    let s = s.as_str();
    if let Some(m) = rx!(r"(?:s?cratch|scrap|scratched|delete|remove) (?:that|this)(?: (\w+)(?: times?)?)?").captures(s) {
        return count_of(group(&m, 1)).map(Cmd::Scratch);
    }
    if rx!(r"restore (?:that|this)").is_match(s) {
        return Some(Cmd::Restore);
    }
    // Kiswahili and Sheng
    if rx!(r"futa (?:hiyo|hio|hii|hizo|hiyo yote)").is_match(s) {
        return Some(Cmd::Scratch(1));
    }
    if rx!(r"(?:acha|wacha|simamisha) kusikiliza").is_match(s) {
        return Some(Cmd::Ui("stop"));
    }
    if rx!(r"undo (?:that|this|dictation)").is_match(s) {
        return Some(Cmd::Undo);
    }
    if rx!(r"redo (?:that|this)").is_match(s) {
        return Some(Cmd::Redo);
    }
    if rx!(r"select (?:that|this)").is_match(s) {
        return Some(Cmd::SelectLast);
    }
    if let Some(m) = rx!(r"select (?:the )?(?:(previous|last) )?(sentence|paragraph)").captures(s) {
        return Some(Cmd::SelectUnit { paragraph: &m[2] == "paragraph", previous: m.get(1).is_some() });
    }
    if let Some(m) = rx!(r"(select|delete) (?:the |this )?line").captures(s) {
        return Some(Cmd::Line { delete: &m[1] == "delete" });
    }
    if rx!(r"select all|select everything").is_match(s) {
        return Some(Cmd::SelectAll);
    }
    if let Some(m) = rx!(r"(uppercase|upper case|lowercase|lower case|capitali[sz]e|all caps|title case|cap) (?:that|this)").captures(s) {
        return lookup(TRANSFORM, &m[1]).map(Cmd::Transform);
    }
    if rx!(r"(?:bold|un ?bold|italici[sz]e|italic|unitalici[sz]e|underline|un ?underline) (?:that|this)").is_match(s) {
        return Some(Cmd::NotHere(NO_FORMAT));
    }
    if let Some(m) = rx!(r"(?:(press|enable|disable|turn on|turn off|toggle) )?(caps|title) lock(?: (on|off))?").captures(s) {
        let state = match (group(&m, 3), group(&m, 1)) {
            (Some("on"), _) | (None, Some("enable" | "turn on")) => "on",
            (Some("off"), _) | (None, Some("disable" | "turn off")) => "off",
            _ => "toggle",
        };
        let which = if &m[2] == "caps" { "caps" } else { "title" };
        return Some(Cmd::Mode { which, state });
    }
    if let Some(m) = rx!(r"delete (?:the )?(?:last|previous) (?:(\w+) )?words?").captures(s) {
        return count_of(group(&m, 1)).map(Cmd::DeleteWords);
    }
    if let Some(m) = rx!(r"(?:press )?backspace(?: (\w+)(?: times?)?)?").captures(s) {
        return count_of(group(&m, 1)).map(Cmd::Backspace);
    }
    if let Some(m) = rx!(r"(?:press|add|insert) (?:a )?space(?: (\w+)(?: times?)?)?").captures(s) {
        return count_of(group(&m, 1)).map(Cmd::Space);
    }
    if rx!(r"stop (?:listening|dictation|dictating|recording)").is_match(s) {
        return Some(Cmd::Ui("stop"));
    }
    if rx!(r"pause (?:listening|dictation|dictating|recording)").is_match(s) {
        return Some(Cmd::Ui("pause"));
    }
    if rx!(r"(?:press |open |show )(?:help|learn|the commands|commands|voice commands)|what can i say").is_match(s) {
        return Some(Cmd::Ui("help"));
    }
    if rx!(r"(?:press |open |show )settings").is_match(s) {
        return Some(Cmd::Ui("settings"));
    }
    if rx!(r"(?:open|show|edit) (?:my |the )?(?:personal )?(?:dictionary|vocabulary|word list)").is_match(s) {
        return Some(Cmd::Ui("dictionary"));
    }
    if let Some(m) = rx!(r"add (.+?) to (?:my |the )?(?:personal )?(?:dictionary|vocabulary|word list)").captures(s) {
        if matches!(&m[1], "that" | "this" | "it" | "the selection" | "selection") {
            return Some(Cmd::DictAdd(None));
        }
        // keep the spelling and capitals the recogniser heard ("add McAllister to my dictionary")
        static ORIG: OnceLock<Regex> = OnceLock::new();
        let orig = ORIG.get_or_init(|| {
            Regex::new(r"(?i)\badd\s+(.+?)\s+to\s+(?:my\s+|the\s+)?(?:personal\s+)?(?:dictionary|vocabulary|word\s+list)").unwrap()
        });
        let word = match orig.captures(raw) {
            Some(o) => o[1].trim_matches([' ', ',', '.', '"', '\'', '“', '”']).to_string(),
            None => m[1].to_string(),
        };
        return Some(Cmd::DictAdd(Some(word)));
    }
    if rx!(r"(?:press |hit )?(?:enter|return)|new message line").is_match(s) {
        return Some(Cmd::Key("enter"));
    }
    if rx!(r"(?:press |hit )?send(?: it| that| this| message| the message)?|(?:tuma|sendi|send)(?: tu)?(?: hiyo| hio| hii| ujumbe| message| msg| sasa| basi)?|ipeleke|peleka hiyo").is_match(s) {
        return Some(Cmd::Key("send"));
    }
    if let Some(m) = rx!(r"(?:go|jump|move) to (?:the )?(end|bottom|start|beginning|top)(?: of (?:the )?(?:text|message|document|page))?").captures(s) {
        return Some(Cmd::Move(if matches!(&m[1], "end" | "bottom") { "end" } else { "start" }, 1));
    }
    if let Some(m) = rx!(r"spell(?: out)? (.+)").captures(s) {
        return Some(Cmd::Text(spell(&m[1])));
    }
    if let Some(m) = rx!(r"(uppercase|upper case|capitali[sz]e|lowercase|lower case|all caps) ((?:[\w']+ ?){1,4})").captures(s) {
        return Some(Cmd::Text(caps_words(&m[1], m[2].trim())));
    }
    if let Some(m) = rx!(r"select (.+)").captures(s) {
        return Some(Cmd::Phrase(m[1].to_string()));
    }
    if rx!(r"(?:bold|italici[sz]e|underline) (.+)").is_match(s) {
        return Some(Cmd::NotHere(NO_FORMAT));
    }
    if let Some(m) = rx!(r"(?:press|hit) (.+)").captures(s) {
        return press(&m[1]);
    }
    if let Some(m) = rx!(r"(?:open|launch|go to) (.+)").captures(s) {
        let words = &m[1];
        return app(words).or_else(|| site_url(words).map(Cmd::OpenUrl));
    }
    None
}

/// What the app's "Voice commands" screen lists: (section, [(say, does)]).
pub fn help() -> Vec<(&'static str, Vec<(&'static str, &'static str)>)> {
    vec![
        ("Writing", vec![
            ("new line  ·  new paragraph", "line break / blank line"),
            ("send  ·  send it", "taps the app's Send button (WhatsApp, Messages…)"),
            ("press enter", "the keyboard's Enter key"),
            ("spell b o b  ·  spell bravo oscar bravo", "types letters exactly. Say “capital” before a letter for A–Z"),
            ("uppercase john  ·  all caps nasa", "one word in that case"),
            ("caps lock on / off  ·  title lock on / off", "WRITES IN CAPITALS / Capitalises Every Word until you turn it off"),
            ("add space", "one space"),
        ]),
        ("Punctuation and symbols", vec![
            ("comma  ·  period  ·  full stop  ·  colon  ·  dash", ", . . : -"),
            ("question mark  ·  exclamation mark  ·  semicolon", "?  !  ;"),
            ("open quote … close quote", "\" \""),
            ("open paren … close paren", "( )  also bracket [ ] and brace { }"),
            ("at sign  ·  hash symbol  ·  dollar sign  ·  percent sign", "@  #  $  %"),
            ("ampersand  ·  plus sign  ·  equals sign  ·  em dash", "&  +  =  —"),
            ("2 plus 2 equals 4  ·  6 times 7", "maths between numbers"),
            ("smiley face", ":)"),
        ]),
        ("Ask VoiceType (start with “VoiceType…”)", vec![
            ("VoiceType, call Mom", "finds Mom in your contacts and calls, after a few seconds to say “stop”"),
            ("VoiceType, call Mom on WhatsApp  ·  on Telegram  ·  on any app", "calls through that app; with no app said, the app you're in if it can call, else the phone"),
            ("VoiceType, open Telegram and call Mom", "the same, through Telegram"),
            ("VoiceType, video call Mom", "through an app Mom is on, the one you used last"),
            ("VoiceType, call  ·  video call", "presses the call button in the chat you're in"),
            ("VoiceType, call 0712 345 678", "calls a number"),
            ("VoiceType, press 1  ·  dial 1 2 3 hash", "taps the keypad during a call"),
            ("VoiceType, take a note buy milk", "saves a note; “read my notes”, “delete the last note”"),
            ("VoiceType, go back  ·  go home  ·  recent apps  ·  notifications", "moves around the phone"),
            ("VoiceType, scroll down  ·  scroll up", ""),
            ("VoiceType, tap Settings", "taps the button with that name"),
            ("VoiceType, read the screen", "reads out what's on the screen"),
            ("VoiceType, what time is it  ·  what's the date  ·  battery", ""),
            ("VoiceType, be quiet  ·  talk to me", "turns spoken replies off and on"),
            ("VoiceType, open Instagram  ·  open TikTok  ·  open X", "opens the app, or its website if it isn't installed"),
            ("VoiceType, like  ·  repost  ·  open comments  ·  reply  ·  follow  ·  save", "taps that button in the app you're using"),
            ("VoiceType, next video  ·  swipe up  ·  next story", "moves through TikTok, Reels and Stories"),
            ("VoiceType, open chats  ·  open the chat with John", ""),
            ("VoiceType, send an image  ·  send a document  ·  send my location", "opens attach and picks the kind"),
            ("VoiceType, pick the second photo  ·  open the last one", "the nth thing in a list or grid"),
            ("VoiceType, delete the last message  ·  delete the chat with John", "then reads out the app's question for you to answer"),
            ("VoiceType, long press …", "presses and holds something"),
            ("VoiceType, download this  ·  open downloads  ·  open the document", ""),
            ("VoiceType, search for cats on YouTube", ""),
            ("VoiceType, pause  ·  next song  ·  volume up  ·  mute", ""),
            ("VoiceType, <any button's name>", "taps it: “VoiceType, Follow back”, “VoiceType, Not now”"),
            ("VoiceType, keep out of this app  ·  you can use this app again", "adds the app you're in to your private apps, or takes it off"),
            ("VoiceType, when I say the boss, I mean Jane", "your own words, for any request; “forget what the boss means”"),
            ("VoiceType, learn my habits for a week  ·  stop learning", "with the downloaded model: learns how you use the phone"),
            ("VoiceType, piga simu Mama", "Kiswahili works too"),
            ("yes  ·  stop  ·  the second one", "answers VoiceType's question, no “VoiceType” needed"),
        ]),
        ("Kiswahili na Sheng", vec![
            ("tuma  ·  tuma hiyo  ·  sendi  ·  send hio", "taps Send, like “send it”"),
            ("futa hiyo  ·  futa hio", "removes what you just said, like “scratch that”"),
            ("mstari mpya  ·  aya mpya", "new line / new paragraph"),
            ("alama ya kuuliza  ·  alama ya mshangao", "?  !"),
            ("nukta  ·  koma", ". ,  when “say punctuation” is on"),
            ("acha kusikiliza", "stops listening"),
        ]),
        ("Fixing mistakes", vec![
            ("scratch that  ·  delete that", "removes what you just said, or the selected text"),
            ("scratch that twice", "removes the last two phrases"),
            ("restore that", "puts back what you last scratched"),
            ("undo that  ·  redo that", "steps back and forward through VoiceType's changes"),
            ("delete last word  ·  delete last 3 words", "removes words before the cursor"),
            ("backspace  ·  backspace 5 times", "removes letters before the cursor"),
            ("delete line", "the line the cursor is on"),
        ]),
        ("Selecting and moving", vec![
            ("select that", "selects what you just said"),
            ("select sentence  ·  select previous sentence", "say it again to keep going back"),
            ("select paragraph  ·  select line  ·  select all", ""),
            ("select quarterly report", "selects those words. Then just talk to replace them"),
            ("uppercase that  ·  lowercase that  ·  capitalize that", "changes case"),
            ("go to the end  ·  go to the start", "moves the cursor"),
            ("press copy  ·  press cut  ·  press paste", ""),
        ]),
        ("Apps, websites and VoiceType", vec![
            ("open youtube  ·  open gmail  ·  open google docs", "opens it"),
            ("open whatsapp  ·  open word  ·  open calculator", "opens the app if it's installed"),
            ("open bbc dot co dot uk", "opens any website"),
            ("add McAllister to my dictionary", "spells it your way from now on"),
            ("add that to my dictionary", "saves the word you've selected"),
            ("pause listening", "pauses; tap the bubble to carry on"),
            ("stop listening", "turns dictation off"),
        ]),
    ]
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parses_like_the_desktop() {
        assert_eq!(parse("Scratch that."), Some(Cmd::Scratch(1)));
        assert_eq!(parse("delete that twice"), Some(Cmd::Scratch(2)));
        assert_eq!(parse("delete that banana"), None);
        assert_eq!(parse("Select the previous sentence"), Some(Cmd::SelectUnit { paragraph: false, previous: true }));
        assert_eq!(parse("caps lock on"), Some(Cmd::Mode { which: "caps", state: "on" }));
        assert_eq!(parse("turn off title lock"), Some(Cmd::Mode { which: "title", state: "off" }));
        assert_eq!(parse("delete last 3 words"), Some(Cmd::DeleteWords(3)));
        assert_eq!(parse("spell capital bravo oscar bravo"), Some(Cmd::Text("Bob".into())));
        assert_eq!(parse("all caps nasa"), Some(Cmd::Text("NASA".into())));
        assert_eq!(parse("Add McAllister to my dictionary."), Some(Cmd::DictAdd(Some("McAllister".into()))));
        assert_eq!(parse("add that to my dictionary"), Some(Cmd::DictAdd(None)));
        assert_eq!(parse("open bbc dot co dot uk"), Some(Cmd::OpenUrl("https://bbc.co.uk".into())));
        assert_eq!(parse("Open WhatsApp."), Some(Cmd::Launch("WhatsApp", "com.whatsapp|com.whatsapp.w4b")));
        assert_eq!(parse("pause listening"), Some(Cmd::Ui("pause")));
        assert_eq!(parse("I want to open a shop"), None);
    }

    #[test]
    fn phone_extras() {
        assert_eq!(parse("Send it."), Some(Cmd::Key("send")));
        assert_eq!(parse("press enter"), Some(Cmd::Key("enter")));
        for p in ["tuma", "Tuma hiyo.", "sendi", "send hio", "tuma ujumbe"] {
            assert_eq!(parse(p), Some(Cmd::Key("send")), "{p}");
        }
        assert_eq!(parse("futa hio"), Some(Cmd::Scratch(1)));
        assert_eq!(parse("acha kusikiliza"), Some(Cmd::Ui("stop")));
        assert_eq!(parse("tuma pesa kwa mama"), None);
        assert_eq!(parse("go to the end"), Some(Cmd::Move("end", 1)));
        assert_eq!(parse("press control c"), Some(Cmd::NotHere(NO_COMBOS)));
        assert_eq!(parse("press backspace 3 times"), Some(Cmd::Backspace(3)));
        assert_eq!(parse("bold that"), Some(Cmd::NotHere(NO_FORMAT)));
        assert_eq!(parse("send the report to Sam"), None);
    }
}
