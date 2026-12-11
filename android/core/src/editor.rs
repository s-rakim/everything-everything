//! Applies one phrase to the text box that has focus.
//!
//! On a phone VoiceType can read the box, so spacing and capitals come from the
//! real text around the cursor, and every edit is worked out against it. The
//! session (what was dictated where, the undo history) travels with each call as
//! plain JSON, so the Kotlin side only has to hold on to it per text box.

use crate::commands::{self, Cmd};
use crate::dictionary::Dictionary;
use crate::punct::{self, Token};
use serde::{Deserialize, Serialize};

/// Byte offsets into the text as it was when the change was made.
#[derive(Deserialize, Serialize, Clone, Debug, PartialEq, Default)]
pub struct Change {
    pub at: usize,
    pub removed: String,
    pub inserted: String,
}

#[derive(Deserialize, Serialize, Clone, Debug, Default, PartialEq)]
pub struct Session {
    /// The box's text as VoiceType left it; anything different next time was typed by hand.
    #[serde(default)]
    pub text: String,
    /// What was dictated where, oldest first.
    #[serde(default)]
    pub chunks: Vec<(usize, String)>,
    #[serde(default)]
    pub undo: Vec<Change>,
    #[serde(default)]
    pub redo: Vec<Change>,
    #[serde(default)]
    pub scratched: Vec<(usize, String)>,
    /// The span the last case command changed, so "lowercase that" can follow "uppercase that".
    #[serde(default)]
    pub recent: Option<(usize, usize)>,
}

fn yes() -> bool {
    true
}
fn end() -> i64 {
    -1
}

#[derive(Deserialize, Clone, Debug)]
pub struct Settings {
    #[serde(default = "yes")]
    pub spoken_punctuation: bool,
    #[serde(default = "yes")]
    pub commands: bool,
}

impl Default for Settings {
    fn default() -> Self {
        Settings { spoken_punctuation: true, commands: true }
    }
}

#[derive(Deserialize, Debug)]
pub struct Request {
    #[serde(default)]
    pub phrase: String,
    /// The box's text ("" when it only shows its hint).
    #[serde(default)]
    pub text: String,
    /// UTF-16 offsets, as Android counts them. -1 means the end.
    #[serde(default = "end")]
    pub sel_start: i64,
    #[serde(default = "end")]
    pub sel_end: i64,
    /// false when the app doesn't expose its text (some web views and canvases).
    #[serde(default = "yes")]
    pub readable: bool,
    /// Just tidy up a half-heard phrase for display; change nothing.
    #[serde(default)]
    pub preview: bool,
    #[serde(default)]
    pub mode: Option<String>,
    #[serde(default)]
    pub settings: Settings,
    #[serde(default)]
    pub dictionary: Dictionary,
    #[serde(default)]
    pub session: Session,
}

#[derive(Serialize, Debug, PartialEq)]
pub struct Feedback {
    pub kind: &'static str,
    pub text: String,
}

impl Feedback {
    fn cmd(text: impl Into<String>) -> Option<Feedback> {
        Some(Feedback { kind: "cmd", text: text.into() })
    }
    fn warn(text: impl Into<String>) -> Option<Feedback> {
        Some(Feedback { kind: "warn", text: text.into() })
    }
}

/// The change as one replacement of the old text, for apps that only take a paste.
#[derive(Serialize, Debug, PartialEq)]
pub struct EditOut {
    pub start: i64,
    pub end: i64,
    pub insert: String,
    /// true when start..end is exactly the old selection, so pasting `insert` does it
    pub paste: bool,
}

#[derive(Serialize, Debug)]
pub struct Response {
    /// none | edit | select | key | control
    pub action: &'static str,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub text: Option<String>,
    pub sel_start: i64,
    pub sel_end: i64,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub edit: Option<EditOut>,
    /// enter | send | copy | cut | paste
    #[serde(skip_serializing_if = "Option::is_none")]
    pub key: Option<&'static str>,
    /// stop | pause | help | settings | dictionary | open_url:… | launch:Name|pkg|pkg | dict_add:word
    #[serde(skip_serializing_if = "Option::is_none")]
    pub control: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub feedback: Option<Feedback>,
    pub mode: Option<String>,
    pub session: Session,
}

// ---- offsets --------------------------------------------------------------------------------

pub fn byte_at_utf16(s: &str, u: i64) -> usize {
    if u < 0 {
        return s.len();
    }
    let mut count = 0i64;
    for (i, c) in s.char_indices() {
        if count >= u {
            return i;
        }
        count += c.len_utf16() as i64;
    }
    s.len()
}

pub fn utf16_at_byte(s: &str, b: usize) -> i64 {
    s[..floor(s, b)].encode_utf16().count() as i64
}

fn floor(s: &str, mut b: usize) -> usize {
    b = b.min(s.len());
    while !s.is_char_boundary(b) {
        b -= 1;
    }
    b
}

fn prev_char(s: &str, b: usize) -> usize {
    s[..b].chars().last().map_or(b, |c| b - c.len_utf8())
}

fn next_char(s: &str, b: usize) -> usize {
    s[b..].chars().next().map_or(b, |c| b + c.len_utf8())
}

/// Where two versions of a text differ: (start, end in a, end in b).
pub fn diff(a: &str, b: &str) -> (usize, usize, usize) {
    let mut p = 0;
    for ((i, ca), cb) in a.char_indices().zip(b.chars()) {
        if ca != cb {
            break;
        }
        p = i + ca.len_utf8();
    }
    let mut tail = 0;
    for (ca, cb) in a[p..].chars().rev().zip(b[p..].chars().rev()) {
        if ca != cb {
            break;
        }
        tail += ca.len_utf8();
    }
    (p, a.len() - tail, b.len() - tail)
}

fn is_word(c: char) -> bool {
    c.is_alphanumeric() || c == '_' || c == '\''
}

fn collapse(s: &str) -> String {
    s.split_whitespace().collect::<Vec<_>>().join(" ")
}

fn quote(s: &str) -> String {
    let s = collapse(s);
    if s.chars().count() > 60 {
        format!("“{}…”", s.chars().take(60).collect::<String>())
    } else {
        format!("“{s}”")
    }
}

/// Words a recogniser capitalises at the start of every phrase but which are almost
/// never names. Mid-sentence they go back to lowercase.
const COMMON: &[&str] = &[
    "the", "a", "an", "and", "but", "or", "so", "then", "because", "if", "when", "while", "it", "its", "it's",
    "this", "that", "these", "those", "there", "their", "they", "they're", "we", "we're", "you", "you're",
    "he", "she", "his", "her", "my", "our", "your", "me", "him", "us", "them", "what", "which", "who", "how",
    "why", "where", "is", "are", "was", "were", "be", "been", "have", "has", "had", "do", "does", "did",
    "can", "could", "would", "should", "might", "must", "not", "no", "yes", "just", "also", "very",
    "really", "all", "some", "any", "more", "most", "other", "such", "only", "same", "than", "too", "well",
    "now", "here", "up", "down", "out", "on", "in", "at", "to", "for", "from", "with", "about", "as", "by",
    "of", "into", "over", "after", "before", "again", "ok", "okay", "hello", "hi", "hey", "thanks", "thank",
    "please", "sorry", "let", "let's", "maybe", "still", "even", "since", "until", "though", "although",
    "both", "each", "every", "few", "many", "much", "one", "two", "three", "get", "got", "go", "going",
    "see", "know", "think", "want", "need", "like", "make", "take", "come", "give", "tell", "say", "said",
];

fn transform(text: &str, how: &str) -> String {
    match how {
        "upper" => text.to_uppercase(),
        "lower" => text.to_lowercase(),
        "capitalize" => punct::capitalise(text),
        _ => punct::apply_mode(text, Some("title")),
    }
}

enum Outcome {
    Done(Option<Feedback>),
    /// not a command after all: type the phrase
    Type,
}
use Outcome::{Done, Type};

struct Ed<'a> {
    text: String,
    sel: (usize, usize),
    s: Session,
    settings: &'a Settings,
    mode: Option<String>,
    key: Option<&'static str>,
    control: Option<String>,
    edits: usize,
    first_edit: Option<(usize, usize, String)>,
}

impl Ed<'_> {
    // ---- bookkeeping ----------------------------------------------------------------------

    /// Keep remembered offsets pointing at the same text after [start, end) became new_len bytes.
    fn shift(&mut self, start: usize, end: usize, new_len: usize) {
        let delta = new_len as isize - (end - start) as isize;
        let mv = |p: usize| if p >= end { (p as isize + delta) as usize } else { p };
        self.s.chunks.retain_mut(|(cs, t)| {
            let ce = *cs + t.len();
            if ce <= start {
                true
            } else if *cs >= end {
                *cs = mv(*cs);
                true
            } else if *cs < start && ce <= end && t.is_char_boundary(start - *cs) {
                t.truncate(start - *cs); // its tail went
                true
            } else {
                false
            }
        });
        for c in self.s.undo.iter_mut().chain(self.s.redo.iter_mut()) {
            c.at = mv(c.at);
        }
        for (at, _) in self.s.scratched.iter_mut() {
            *at = mv(*at);
        }
        self.s.recent = None;
    }

    fn splice(&mut self, start: usize, end: usize, new: &str) -> String {
        let (start, end) = (floor(&self.text, start), floor(&self.text, end.max(start)));
        let old = self.text[start..end].to_string();
        self.shift(start, end, new.len());
        self.text.replace_range(start..end, new);
        let cur = start + new.len();
        self.sel = (cur, cur);
        self.edits += 1;
        if self.edits == 1 {
            self.first_edit = Some((start, end, new.to_string()));
        }
        old
    }

    fn push_undo(&mut self, change: Change) {
        self.s.undo.push(change);
        self.s.redo.clear();
    }

    fn has_selection(&self) -> bool {
        self.sel.0 < self.sel.1
    }

    fn valid(&self, at: usize, t: &str) -> bool {
        !t.is_empty() && self.text.get(at..at + t.len()) == Some(t)
    }

    fn last_chunk(&self) -> Option<(usize, usize)> {
        self.s.chunks.iter().rev().find(|(at, t)| self.valid(*at, t)).map(|(at, t)| (*at, at + t.len()))
    }

    fn trim(&self, mut s: usize, mut e: usize) -> (usize, usize) {
        while s < e && self.text[s..].starts_with(char::is_whitespace) {
            s = next_char(&self.text, s);
        }
        while e > s && self.text[..e].ends_with(char::is_whitespace) {
            e = prev_char(&self.text, e);
        }
        (s, e)
    }

    /// (wants a space before the next word, next word starts a sentence, character before the cursor)
    fn context(&self) -> (bool, bool, Option<char>) {
        let before = &self.text[..self.sel.0];
        let Some(ch) = before.chars().last() else { return (false, true, None) };
        let after = if ch.is_whitespace() || "([{<'/\\-_@^~$#—".contains(ch) {
            false
        } else if ch == '"' {
            before.matches('"').count().is_multiple_of(2) // a closing quote wants a space, an opening one doesn't
        } else {
            true
        };
        let stripped = before.trim_end_matches([' ', '\t']);
        let cap = stripped.is_empty()
            || stripped.ends_with(['.', '!', '?', '\n'])
            || [".\"", "!\"", "?\""].iter().any(|q| stripped.ends_with(q));
        (after, cap, Some(ch))
    }

    fn select(&mut self, s: usize, e: usize) -> Option<Feedback> {
        self.sel = (s, e);
        Feedback::cmd(format!("Selected {}", quote(&self.text[s..e])))
    }

    // ---- typing ---------------------------------------------------------------------------

    fn dictate(&mut self, raw: &str, tokens: Option<Vec<Token>>) -> Option<Feedback> {
        let mut tokens = tokens
            .unwrap_or_else(|| punct::tokenize(raw, self.settings.commands, self.settings.spoken_punctuation));
        let (after, cap, prev) = self.context();
        if self.has_selection() {
            tokens = self.match_replaced(tokens);
        } else {
            tokens = self.fit_in(tokens, cap);
        }
        let r = punct::render(&tokens, after, cap, self.mode.as_deref(), prev);
        let (mut start, end) = self.sel;
        if !self.has_selection() {
            for _ in 0..r.backspaces {
                start = prev_char(&self.text, start);
            }
        }
        let mut insert = r.text.clone();
        // don't glue the new words onto the word after the cursor
        if self.text[end..].starts_with(char::is_alphanumeric)
            && insert.chars().last().is_some_and(|c| c.is_alphanumeric() || ".,;:!?)]}%".contains(c))
        {
            insert.push(' ');
        }
        if insert.is_empty() && start == end {
            return None;
        }
        let removed = self.splice(start, end, &insert);
        if !insert.trim().is_empty() {
            self.s.chunks.push((start, insert.clone()));
        }
        self.push_undo(Change { at: start, removed, inserted: insert });
        let shown = r.text.trim();
        if shown.is_empty() {
            let para = tokens.contains(&Token::Break("\n\n"));
            return Feedback::cmd(if para { "New paragraph" } else if r.text.contains('\n') { "New line" } else { "Added a space" });
        }
        Some(Feedback { kind: "text", text: shown.to_string() })
    }

    /// Saying a word over a selection: keep the selected text's case and punctuation.
    fn match_replaced(&self, mut tokens: Vec<Token>) -> Vec<Token> {
        let old = &self.text[self.sel.0..self.sel.1];
        if let Some(Token::Text(t)) = tokens.last_mut() {
            if t.ends_with(['.', '!', '?']) && !t.ends_with("..") && !old.ends_with(['.', '!', '?']) {
                t.pop();
            }
        }
        if let Some(Token::Text(t)) = tokens.first_mut() {
            let mut cs = t.chars();
            let (a, b) = (cs.next(), cs.next());
            if old.starts_with(char::is_lowercase)
                && a.is_some_and(char::is_uppercase)
                && b.is_some_and(char::is_lowercase)
            {
                *t = format!("{}{}", a.unwrap().to_lowercase(), &t[a.unwrap().len_utf8()..]);
            }
        }
        tokens.retain(|t| !matches!(t, Token::Text(s) if s.is_empty()));
        tokens
    }

    /// Dropping a phrase into the middle of a sentence: "Hello." becomes "hello"
    /// when the sentence carries on after the cursor.
    fn fit_in(&self, mut tokens: Vec<Token>, cap: bool) -> Vec<Token> {
        let rest = self.text[self.sel.1..].trim_start_matches([' ', '\t']);
        if rest.starts_with(char::is_lowercase) {
            if let Some(Token::Text(t)) = tokens.last_mut() {
                if t.ends_with('.') && !t.ends_with("..") {
                    t.pop();
                }
            }
        }
        if !cap && self.mode.is_none() {
            if let Some(Token::Text(t)) = tokens.first_mut() {
                let first: String = t.chars().take_while(|c| is_word(*c)).collect();
                let lower = first.to_lowercase();
                let titled = first.chars().skip(1).all(|c| !c.is_uppercase()) && first.starts_with(char::is_uppercase);
                if titled && COMMON.contains(&lower.as_str()) {
                    *t = format!("{lower}{}", &t[first.len()..]);
                }
            }
        }
        tokens.retain(|t| !matches!(t, Token::Text(s) if s.is_empty()));
        tokens
    }

    fn insert_raw(&mut self, text: &str, said: &str) -> Option<Feedback> {
        let (s, e) = self.sel;
        let removed = self.splice(s, e, text);
        self.s.chunks.push((s, text.to_string()));
        self.push_undo(Change { at: s, removed, inserted: text.to_string() });
        Feedback::cmd(said)
    }

    // ---- commands -------------------------------------------------------------------------

    fn run(&mut self, cmd: Cmd) -> Outcome {
        Done(match cmd {
            Cmd::Scratch(n) => self.scratch(n),
            Cmd::Restore => self.restore(),
            Cmd::Undo => self.undo(),
            Cmd::Redo => self.redo(),
            Cmd::SelectLast => match self.last_chunk() {
                Some((s, e)) => {
                    let (s, e) = self.trim(s, e);
                    self.select(s, e)
                }
                None => Feedback::warn("Nothing to select yet. This works on what you said since you last tapped the text box."),
            },
            Cmd::SelectUnit { paragraph, previous } => self.select_unit(paragraph, previous),
            Cmd::Line { delete } => self.line(delete),
            Cmd::SelectAll => {
                if self.text.is_empty() {
                    Feedback::warn("There's no text here to select yet.")
                } else {
                    self.sel = (0, self.text.len());
                    Feedback::cmd("Selected everything")
                }
            }
            Cmd::Transform(how) => self.transform(how),
            Cmd::Mode { which, state } => {
                let on = if state == "toggle" { self.mode.as_deref() != Some(which) } else { state == "on" };
                if on {
                    self.mode = Some(which.to_string());
                } else if self.mode.as_deref() == Some(which) {
                    self.mode = None;
                }
                let name = if which == "caps" { "Caps lock" } else { "Title lock" };
                Feedback::cmd(format!("{name} {}", if on { "on" } else { "off" }))
            }
            Cmd::DeleteWords(n) => self.delete_words(n),
            Cmd::Backspace(n) => self.backspace(n, false),
            Cmd::DeleteForward(n) => self.backspace(n, true),
            Cmd::Space(n) => self.insert_raw(&" ".repeat(n), if n > 1 { "Added spaces" } else { "Added a space" }),
            Cmd::Raw(text) => self.insert_raw(&text, "Pressed Tab"),
            Cmd::Ui(name) => {
                self.control = Some(name.to_string());
                Feedback::cmd(match name {
                    "settings" => "Opening settings",
                    "help" => "Showing voice commands",
                    "dictionary" => "Opening your dictionary",
                    "stop" => "Stopped listening",
                    "pause" => "Paused",
                    other => other,
                })
            }
            Cmd::DictAdd(word) => self.dict_add(word),
            Cmd::Text(text) => {
                if text.trim().is_empty() {
                    return Type;
                }
                self.dictate(&text, Some(vec![Token::Text(text.clone())])).or(Feedback::cmd("Typed it"))
            }
            Cmd::Phrase(words) => match self.find(&words) {
                Some((s, e)) => self.select(s, e),
                None => return Type, // not in the box: "select the best one" is just words
            },
            Cmd::Key(key) => self.key(key),
            Cmd::Move(to, n) => self.move_cursor(to, n),
            Cmd::OpenUrl(url) => {
                let shown = url.split("//").last().unwrap_or(&url).trim_start_matches("www.").to_string();
                self.control = Some(format!("open_url:{url}"));
                Feedback::cmd(format!("Opening {shown}"))
            }
            Cmd::Launch(name, pkgs) => {
                self.control = Some(format!("launch:{name}|{pkgs}"));
                Feedback::cmd(format!("Opening {name}"))
            }
            Cmd::NotHere(msg) => Feedback::warn(msg),
        })
    }

    fn scratch(&mut self, n: usize) -> Option<Feedback> {
        let mut removed = vec![];
        for _ in 0..n {
            let (s, e) = if self.has_selection() {
                let sel = self.sel;
                // a whole phrase is selected: take the space before it too
                self.s
                    .chunks
                    .iter()
                    .find(|(at, t)| self.valid(*at, t) && self.trim(*at, at + t.len()) == sel)
                    .map_or(sel, |(at, t)| (*at, at + t.len()))
            } else if let Some(span) = self.last_chunk() {
                span
            } else {
                break;
            };
            let text = self.splice(s, e, "");
            self.push_undo(Change { at: s, removed: text.clone(), inserted: String::new() });
            self.s.scratched.push((s, text.clone()));
            removed.push(text);
        }
        if removed.is_empty() {
            return Feedback::warn("Nothing to scratch yet.");
        }
        let gone: Vec<String> = removed.iter().rev().map(|t| t.trim().to_string()).collect();
        Feedback::cmd(format!("Removed {}", quote(&gone.join(" "))))
    }

    fn restore(&mut self) -> Option<Feedback> {
        let Some((at, text)) = self.s.scratched.pop() else { return Feedback::warn("Nothing to restore.") };
        let at = floor(&self.text, at);
        self.splice(at, at, &text);
        self.s.chunks.push((at, text.clone()));
        self.push_undo(Change { at, removed: String::new(), inserted: text.clone() });
        Feedback::cmd(format!("Restored {}", quote(&text)))
    }

    fn undo(&mut self) -> Option<Feedback> {
        while let Some(c) = self.s.undo.pop() {
            if self.text.get(c.at..c.at + c.inserted.len()) != Some(c.inserted.as_str()) {
                continue; // that text has since been changed by hand
            }
            let idx = self.s.chunks.iter().position(|(at, t)| *at == c.at && *t == c.inserted);
            self.splice(c.at, c.at + c.inserted.len(), &c.removed);
            if !c.removed.trim().is_empty() {
                let i = idx.unwrap_or(self.s.chunks.len()).min(self.s.chunks.len());
                self.s.chunks.insert(i, (c.at, c.removed.clone()));
            }
            if c.inserted.is_empty() && self.s.scratched.last() == Some(&(c.at, c.removed.clone())) {
                self.s.scratched.pop();
            }
            self.s.redo.push(c);
            return Feedback::cmd("Undid the last change");
        }
        Feedback::warn("Nothing to undo.")
    }

    fn redo(&mut self) -> Option<Feedback> {
        while let Some(c) = self.s.redo.pop() {
            if self.text.get(c.at..c.at + c.removed.len()) != Some(c.removed.as_str()) {
                continue;
            }
            self.splice(c.at, c.at + c.removed.len(), &c.inserted);
            if !c.inserted.trim().is_empty() {
                self.s.chunks.push((c.at, c.inserted.clone()));
            }
            self.s.undo.push(c);
            return Feedback::cmd("Redid it");
        }
        Feedback::warn("Nothing to redo.")
    }

    fn units(&self, paragraph: bool) -> Vec<(usize, usize)> {
        let mut out = vec![];
        if paragraph {
            let mut at = 0;
            for line in self.text.split('\n') {
                if !line.trim().is_empty() {
                    out.push((at, at + line.len()));
                }
                at += line.len() + 1;
            }
            return out;
        }
        // a sentence: up to and including its .!? (and a closing quote or bracket), or a line break
        static SENTENCE: std::sync::OnceLock<regex::Regex> = std::sync::OnceLock::new();
        let rx = SENTENCE.get_or_init(|| regex::Regex::new(r#"[^.!?\n]+(?:[.!?]+["')\]]*)?"#).unwrap());
        for m in rx.find_iter(&self.text) {
            let (a, b) = self.trim(m.start(), m.end());
            if b > a {
                out.push((a, b));
            }
        }
        out
    }

    fn select_unit(&mut self, paragraph: bool, previous: bool) -> Option<Feedback> {
        let unit = if paragraph { "paragraph" } else { "sentence" };
        let units = self.units(paragraph);
        if units.is_empty() {
            return Feedback::warn(format!("There's no {unit} here to select yet."));
        }
        let mut idx: isize;
        if self.has_selection() {
            let r = self.sel.0;
            idx = units.iter().rposition(|(s, _)| *s <= r).unwrap_or(0) as isize;
            if previous {
                idx -= 1;
            }
        } else {
            let r = self.sel.0;
            idx = units.iter().rposition(|(s, _)| *s < r).unwrap_or(0) as isize;
            if previous && units[idx as usize].1 > r {
                idx -= 1; // the cursor is inside this one, so "previous" is the one before
            }
        }
        if idx < 0 {
            return Feedback::warn(format!("There's no earlier {unit}."));
        }
        let (s, e) = units[idx as usize];
        self.select(s, e)
    }

    fn line(&mut self, delete: bool) -> Option<Feedback> {
        if self.text.is_empty() {
            return Feedback::warn("There's no text here yet.");
        }
        let pos = self.sel.0;
        let ls = self.text[..pos].rfind('\n').map_or(0, |i| i + 1);
        let le = self.text[pos..].find('\n').map_or(self.text.len(), |i| pos + i);
        if !delete {
            self.sel = (ls, le);
            return Feedback::cmd("Selected the line");
        }
        let (s, e) = if le < self.text.len() { (ls, le + 1) } else { (ls.saturating_sub(1), le) };
        let removed = self.splice(s, e, "");
        self.push_undo(Change { at: s, removed, inserted: String::new() });
        Feedback::cmd("Deleted the line")
    }

    fn target(&self) -> Option<(usize, usize)> {
        if self.has_selection() {
            return Some(self.sel);
        }
        if let Some((s, e)) = self.s.recent {
            if self.text.get(s..e).is_some_and(|t| !t.is_empty()) {
                return Some((s, e));
            }
        }
        self.last_chunk().map(|(s, e)| self.trim(s, e))
    }

    fn transform(&mut self, how: &str) -> Option<Feedback> {
        let Some((s, e)) = self.target() else {
            return Feedback::warn("Select some text first, then say it again.");
        };
        let old = self.text[s..e].to_string();
        let new = transform(&old, how);
        if new == old {
            self.s.recent = Some((s, e));
            return Feedback::cmd("Already like that");
        }
        // keep the phrase this came from whole, so "scratch that" still removes all of it
        let chunk = self
            .s
            .chunks
            .iter()
            .position(|(at, t)| self.valid(*at, t) && *at <= s && e <= at + t.len());
        let whole = chunk.map(|i| {
            let (at, t) = &self.s.chunks[i];
            (*at, format!("{}{new}{}", &t[..s - at], &t[e - at..]))
        });
        self.splice(s, e, &new);
        if let (Some(i), Some(w)) = (chunk, whole) {
            self.s.chunks.insert(i.min(self.s.chunks.len()), w);
        }
        self.push_undo(Change { at: s, removed: old, inserted: new.clone() });
        self.s.recent = Some((s, s + new.len()));
        Feedback::cmd(format!("Changed to {}", quote(&new)))
    }

    fn delete_words(&mut self, n: usize) -> Option<Feedback> {
        let cursor = self.sel.0;
        let before = &self.text[..cursor];
        let mut i = before.len();
        for _ in 0..n {
            while i > 0 && before[..i].ends_with(char::is_whitespace) {
                i = prev_char(before, i);
            }
            while i > 0 && !before[..i].ends_with(char::is_whitespace) {
                i = prev_char(before, i);
            }
        }
        if i >= cursor {
            return Feedback::warn("There's nothing before the cursor to delete.");
        }
        let removed = self.splice(i, cursor, "");
        self.push_undo(Change { at: i, removed: removed.clone(), inserted: String::new() });
        Feedback::cmd(format!("Removed {}", quote(&removed)))
    }

    fn backspace(&mut self, n: usize, forward: bool) -> Option<Feedback> {
        let (mut s, mut e) = self.sel;
        let mut presses = n;
        if s < e {
            presses -= 1; // the first press takes the selection
        }
        for _ in 0..presses {
            if forward {
                e = next_char(&self.text, e);
            } else {
                s = prev_char(&self.text, s);
            }
        }
        if s == e {
            return Feedback::warn("Nothing to delete there.");
        }
        let removed = self.splice(s, e, "");
        self.push_undo(Change { at: s, removed, inserted: String::new() });
        let name = if forward { "Delete" } else { "Backspace" };
        Feedback::cmd(if n > 1 { format!("Pressed {name} ×{n}") } else { format!("Pressed {name}") })
    }

    fn dict_add(&mut self, word: Option<String>) -> Option<Feedback> {
        let word = match word {
            Some(w) => w,
            None => match if self.has_selection() {
                Some(self.sel)
            } else {
                self.s.recent.filter(|(s, e)| self.text.get(*s..*e).is_some_and(|t| !t.trim().is_empty()))
            } {
                Some((s, e)) => self.text[s..e].to_string(),
                None => return Feedback::warn("Select the word or name first, then say “add that to my dictionary”."),
            },
        };
        let word = collapse(&word);
        let word = word.trim_matches([' ', '.', ',', '!', '?', ';', ':', '"', '\'', '“', '”']).to_string();
        if word.is_empty() {
            return Feedback::warn("Select the word or name first, then say “add that to my dictionary”.");
        }
        if word.split(' ').count() > 4 || word.chars().count() > 60 {
            return Feedback::warn("That's a lot for one entry. Select just the word or name, then say it again.");
        }
        self.control = Some(format!("dict_add:{word}"));
        Feedback::cmd(format!("Added {} to your dictionary", quote(&word)))
    }

    fn key(&mut self, key: &'static str) -> Option<Feedback> {
        self.key = Some(key);
        match key {
            "enter" => {
                // what Enter would do in a plain text box, in case the app has no Enter action
                let (s, e) = self.sel;
                let removed = self.splice(s, e, "\n");
                self.push_undo(Change { at: s, removed, inserted: "\n".into() });
                Feedback::cmd("Pressed Enter")
            }
            "send" => Feedback::cmd("Sending"),
            "copy" | "cut" if !self.has_selection() => {
                self.key = None;
                Feedback::warn("Select some text first, then say it again.")
            }
            "copy" => Feedback::cmd("Copied"),
            "cut" => Feedback::cmd("Cut"),
            _ => Feedback::cmd("Pasted"),
        }
    }

    fn move_cursor(&mut self, to: &str, n: usize) -> Option<Feedback> {
        let t = &self.text;
        let (s, e) = self.sel;
        let pos = match to {
            "end" => t.len(),
            "start" => 0,
            "line_start" => t[..s].rfind('\n').map_or(0, |i| i + 1),
            "line_end" => t[e..].find('\n').map_or(t.len(), |i| e + i),
            "left" if s < e => s,
            "right" if s < e => e,
            "left" => (0..n).fold(s, |p, _| prev_char(t, p)),
            _ => (0..n).fold(e, |p, _| next_char(t, p)),
        };
        self.sel = (pos, pos);
        Feedback::cmd(match to {
            "end" => "Moved to the end",
            "start" => "Moved to the start",
            "line_start" => "Pressed Home",
            "line_end" => "Pressed End",
            "left" => "Pressed Left",
            _ => "Pressed Right",
        })
    }

    /// Where those words are, nearest before the cursor first.
    fn find(&self, phrase: &str) -> Option<(usize, usize)> {
        let words: Vec<String> = phrase
            .split(|c: char| !is_word(c))
            .filter(|w| !w.is_empty())
            .map(regex::escape)
            .collect();
        if words.is_empty() {
            return None;
        }
        let rx = regex::Regex::new(&format!("(?i){}", words.join(r"[\W_]+"))).ok()?;
        let t = &self.text;
        let mut found = vec![];
        let mut at = 0;
        while let Some(m) = rx.find_at(t, at) {
            let ok_before = t[..m.start()].chars().last().is_none_or(|c| !is_word(c));
            let ok_after = t[m.end()..].chars().next().is_none_or(|c| !is_word(c));
            if ok_before && ok_after {
                found.push((m.start(), m.end()));
            }
            at = next_char(t, m.start());
            if at >= t.len() {
                break;
            }
        }
        let cursor = self.sel.0;
        found.iter().rev().find(|(_, e)| *e <= cursor).or(found.last()).copied()
    }
}

const KEEP: usize = 100;

fn tail<T>(v: &mut Vec<T>) {
    if v.len() > KEEP {
        v.drain(..v.len() - KEEP);
    }
}

pub fn process(req: Request) -> Response {
    let mode = req.mode.filter(|m| m == "caps" || m == "title");
    let phrase = req.dictionary.apply(req.phrase.trim());
    let mut session = req.session;
    if req.preview {
        let text = phrase.trim().to_string();
        return Response {
            action: "none",
            text: None,
            sel_start: req.sel_start,
            sel_end: req.sel_end,
            edit: None,
            key: None,
            control: None,
            feedback: (!text.is_empty()).then_some(Feedback { kind: "partial", text }),
            mode,
            session,
        };
    }

    let (text, sel) = if req.readable {
        let mut a = byte_at_utf16(&req.text, req.sel_start);
        let mut b = byte_at_utf16(&req.text, req.sel_end);
        if a > b {
            std::mem::swap(&mut a, &mut b);
        }
        (req.text, (a, b))
    } else {
        // can't see the box: carry on from what was typed into it so far
        let t = std::mem::take(&mut session.text);
        let n = t.len();
        (t, (n, n))
    };

    let mut ed = Ed {
        text: text.clone(),
        sel,
        s: session,
        settings: &req.settings,
        mode,
        key: None,
        control: None,
        edits: 0,
        first_edit: None,
    };
    if req.readable && ed.s.text != text {
        // typed or tapped by hand since last time: move the bookmarks along
        let old = std::mem::take(&mut ed.s.text);
        let (p, old_end, new_end) = diff(&old, &text);
        ed.shift(p, old_end, new_end - p);
    }

    let feedback = if phrase.is_empty() {
        None
    } else {
        let outcome = match req.settings.commands.then(|| commands::parse(&phrase)).flatten() {
            Some(cmd) => ed.run(cmd),
            None => Type,
        };
        match outcome {
            Done(fb) => fb,
            Type => ed.dictate(&phrase, None),
        }
    };

    let changed = ed.text != text;
    if changed && !req.readable {
        let at_end = matches!(&ed.first_edit, Some((s, e, _)) if (*s, *e) == sel) && ed.edits == 1;
        if !at_end {
            let mut s = ed.s;
            s.text = text.clone();
            let n = utf16_at_byte(&text, text.len());
            return Response {
                action: "none",
                text: None,
                sel_start: n,
                sel_end: n,
                edit: None,
                key: None,
                control: None,
                feedback: Feedback::warn("This app only lets VoiceType add text, not change what's there."),
                mode: ed.mode,
                session: s,
            };
        }
    }

    let edit = changed.then(|| {
        let (s, e, insert) = match (ed.edits, ed.first_edit.take()) {
            (1, Some(one)) => one,
            _ => {
                let (p, oe, ne) = diff(&text, &ed.text);
                (p, oe, ed.text[p..ne].to_string())
            }
        };
        EditOut { start: utf16_at_byte(&text, s), end: utf16_at_byte(&text, e), insert, paste: (s, e) == sel }
    });
    let action = if ed.control.is_some() {
        "control"
    } else if ed.key.is_some() {
        "key"
    } else if changed {
        "edit"
    } else if ed.sel != sel {
        "select"
    } else {
        "none"
    };
    let mut session = ed.s;
    session.text = ed.text.clone();
    tail(&mut session.chunks);
    tail(&mut session.undo);
    tail(&mut session.redo);
    tail(&mut session.scratched);
    Response {
        action,
        sel_start: utf16_at_byte(&ed.text, ed.sel.0),
        sel_end: utf16_at_byte(&ed.text, ed.sel.1),
        text: changed.then_some(ed.text),
        edit,
        key: ed.key,
        control: ed.control,
        feedback,
        mode: ed.mode,
        session,
    }
}
