//! Spoken punctuation, symbols and line breaks inside a phrase, and how the pieces
//! join back together. A port of the desktop app's formatting rules.

use regex::{Captures, Regex};
use std::sync::OnceLock;

/// How a symbol sits next to its neighbours.
#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Spacing {
    Open,   // ( [ { “   space before, none after
    Close,  // . , ? !   none before, space after
    Join,   // well-known, john@mail
    Infix,  // 2 + 2
    Prefix, // $5, #launch
}

impl Spacing {
    fn around(self) -> (bool, bool) {
        match self {
            Spacing::Open => (true, false),
            Spacing::Close => (false, true),
            Spacing::Join => (false, false),
            Spacing::Infix => (true, true),
            Spacing::Prefix => (true, false),
        }
    }
}

#[derive(Clone, Debug, PartialEq)]
pub enum Token {
    Text(String),
    Sym(String, Spacing),
    Break(&'static str),
}

use Spacing::*;

// (what you say, what gets written, spacing, always on?, only between numbers?)
// "Always on" phrases are ones nobody says by accident; everyday words like "comma"
// need "say punctuation" switched on.
const SYMBOLS: &[(&str, &str, Spacing, bool, bool)] = &[
    ("open paren|open parenthesis|open parentheses|left paren|open round bracket", "(", Open, true, false),
    ("close paren|close parenthesis|close parentheses|right paren|close round bracket", ")", Close, true, false),
    ("open curly brace|open curly bracket|open brace", "{", Open, true, false),
    ("close curly brace|close curly bracket|close brace", "}", Close, true, false),
    ("open square bracket|open bracket|left bracket", "[", Open, true, false),
    ("close square bracket|close bracket|right bracket", "]", Close, true, false),
    ("open quotation marks|open quotation mark|open quotes|open quote|begin quote", "\"", Open, true, false),
    ("close quotation marks|close quotation mark|close quotes|close quote|end quote|unquote", "\"", Close, true, false),
    ("em dash|m dash", "—", Join, true, false),
    ("hyphen symbol|dash symbol|press hyphen|press dash", "-", Join, true, false),
    ("underscore", "_", Join, true, false),
    ("asterisk symbol|star symbol|press asterisk", "*", Join, true, false),
    ("plus sign|plus symbol", "+", Infix, true, false),
    ("equals sign|equal sign|equals symbol", "=", Infix, true, false),
    ("forward slash|slash symbol", "/", Join, true, false),
    ("back slash|backslash", "\\", Join, true, false),
    ("at sign|at symbol", "@", Join, true, false),
    ("hash symbol|hash sign|pound sign", "#", Prefix, true, false),
    ("dollar sign|dollar symbol", "$", Prefix, true, false),
    ("percent sign|percent symbol", "%", Close, true, false),
    ("ampersand|and sign", "&", Infix, true, false),
    ("apostrophe", "'", Join, true, false),
    ("question mark|alama ya kuuliza", "?", Close, true, false),
    ("exclamation mark|exclamation point|alama ya mshangao", "!", Close, true, false),
    ("semicolon|semi colon", ";", Close, true, false),
    ("ellipsis|dot dot dot", "...", Close, true, false),
    ("smiley face|smiley", ":)", Close, true, false),
    // everyday words: only with "say punctuation" on
    ("comma|koma|mkato", ",", Close, false, false),
    ("period|full stop|nukta", ".", Close, false, false),
    ("colon", ":", Close, false, false),
    ("hyphen|dash", "-", Join, false, false),
    ("hashtag|hash tag", "#", Prefix, false, false),
    ("dot", ".", Join, false, false),
    ("multiplied by|times", "*", Infix, false, true),
    ("divided by", "/", Infix, false, true),
    ("plus", "+", Infix, false, true),
    ("minus", "-", Infix, false, true),
    ("equals|is equal to", "=", Infix, false, true),
];

const BREAKS: &[(&str, &str)] = &[("new paragraph|aya mpya", "\n\n"), ("new line|newline|next line|mstari mpya", "\n")];

enum Kind {
    Sym(&'static str, Spacing),
    Break(&'static str),
}

struct Rule {
    rx: Regex,
    kind: Kind,
    always: bool,
    numeric: bool,
}

fn words(pattern: &str) -> String {
    pattern.replace(' ', r"[\s-]+")
}

fn rules() -> &'static [Rule] {
    static RULES: OnceLock<Vec<Rule>> = OnceLock::new();
    RULES.get_or_init(|| {
        let mut out = vec![];
        for (spoken, value) in BREAKS {
            let rx = Regex::new(&format!(r"(?i)[,;]?[ \t]*\b(?:{})\b(?P<trail>[,.;:!?]?)", words(spoken))).unwrap();
            out.push(Rule { rx, kind: Kind::Break(value), always: true, numeric: false });
        }
        for (spoken, value, spacing, always, numeric) in SYMBOLS {
            let rx = if *numeric {
                Regex::new(&format!(r"(?i)(?P<a>\d)\s*\b(?:{})\b\s*(?P<b>\d)", words(spoken))).unwrap()
            } else {
                Regex::new(&format!(r"(?i)[,;]?[ \t]*\b(?:{})\b(?P<trail>[,.;:!?]?)", words(spoken))).unwrap()
            };
            out.push(Rule { rx, kind: Kind::Sym(value, *spacing), always: *always, numeric: *numeric });
        }
        out
    })
}

const MARK: char = '\u{0}';

/// Phrase -> tokens. Markers (private-use characters between NULs) stand in for
/// each symbol found, so later rules don't see the earlier ones' output.
pub fn tokenize(raw: &str, commands: bool, spoken_punct: bool) -> Vec<Token> {
    if !commands {
        let t = raw.trim();
        return if t.is_empty() { vec![] } else { vec![Token::Text(t.to_string())] };
    }
    let mut found: Vec<Token> = vec![];
    let mut text = raw.to_string();
    for rule in rules() {
        if !(rule.always || spoken_punct) {
            continue;
        }
        loop {
            let mut changed = false;
            let next = rule
                .rx
                .replace_all(&text, |c: &Captures| {
                    changed = true;
                    let mut mark = |t: Token| {
                        found.push(t);
                        format!("{MARK}{}{MARK}", char::from_u32(0xE000 + found.len() as u32 - 1).unwrap())
                    };
                    match &rule.kind {
                        Kind::Break(v) => mark(Token::Break(v)),
                        Kind::Sym(v, sp) if rule.numeric => {
                            let m = mark(Token::Sym(v.to_string(), *sp));
                            format!("{}{m}{}", &c["a"], &c["b"])
                        }
                        Kind::Sym(v, sp) => {
                            let trail = c.name("trail").map(|m| m.as_str()).unwrap_or("");
                            let mut out = mark(Token::Sym(v.to_string(), *sp));
                            if ")]}\"'".contains(v.chars().next().unwrap()) && matches!(trail, "." | "!" | "?") {
                                out += &mark(Token::Sym(trail.to_string(), Close)); // keep the sentence's own full stop
                            }
                            out
                        }
                    }
                })
                .into_owned();
            text = next;
            // "2 plus 2 plus 2": the second operator needs the digit the first one used
            if !(rule.numeric && changed) {
                break;
            }
        }
    }
    let mut tokens = vec![];
    for (i, part) in text.split(MARK).enumerate() {
        if i % 2 == 1 {
            if let Some(c) = part.chars().next() {
                let idx = c as usize - 0xE000;
                if let Some(t) = found.get(idx) {
                    tokens.push(t.clone());
                }
            }
        } else if !part.trim().is_empty() {
            tokens.push(Token::Text(part.trim().to_string()));
        }
    }
    tokens
}

pub fn apply_mode(text: &str, mode: Option<&str>) -> String {
    match mode {
        Some("caps") => text.to_uppercase(),
        Some("title") => {
            let mut out = String::with_capacity(text.len());
            let mut prev: Option<char> = None;
            for c in text.chars() {
                let start = prev.is_none_or(|p| !(p.is_alphanumeric() || p == '\'' || p == '_'));
                if start && c.is_alphabetic() {
                    out.extend(c.to_uppercase());
                } else {
                    out.push(c);
                }
                prev = Some(c);
            }
            out
        }
        _ => text.to_string(),
    }
}

pub fn capitalise(text: &str) -> String {
    match text.char_indices().find(|(_, c)| c.is_alphabetic()) {
        Some((i, c)) => format!("{}{}{}", &text[..i], c.to_uppercase(), &text[i + c.len_utf8()..]),
        None => text.to_string(),
    }
}

/// What a phrase becomes: text to insert, after deleting `backspaces` characters
/// before the cursor first (Whisper's "." giving way to the "?" you asked for).
#[derive(Debug, Default, PartialEq)]
pub struct Rendered {
    pub text: String,
    pub backspaces: usize,
}

const SENTENCE_END: &str = ".!?";
const PUNCT: &str = ".,;:!?";

/// after: whether the text before the cursor wants a space after it.
/// cap: whether the next word starts a sentence. prev: the character before the cursor.
pub fn render(tokens: &[Token], mut after: bool, mut cap: bool, mode: Option<&str>, prev: Option<char>) -> Rendered {
    let mut buf = String::new();
    let mut backspaces = 0;
    let mut prev = prev;
    for token in tokens {
        let (text, before, aft, spacing) = match token {
            Token::Break(v) => {
                let trimmed = buf.trim_end_matches([' ', ',', ';', ':']).len();
                buf.truncate(trimmed);
                buf.push_str(v);
                after = false;
                cap = true;
                prev = Some('\n');
                continue;
            }
            Token::Sym(v, spacing) => {
                let last = buf.chars().last().or(prev);
                if PUNCT.contains(v.as_str()) && v.len() == 1 {
                    if let Some(l) = last {
                        if PUNCT.contains(l) && !buf.ends_with("...") {
                            if l.to_string() == *v {
                                continue; // "Hello. period" -> "Hello."
                            }
                            if buf.is_empty() {
                                backspaces += 1;
                                after = false;
                            } else {
                                buf.pop();
                            }
                        }
                    }
                }
                let (b, a) = spacing.around();
                (v.clone(), b, a, Some(*spacing))
            }
            Token::Text(v) => {
                let mut t = apply_mode(v, mode);
                if cap {
                    t = capitalise(&t);
                }
                let first = t.chars().next().unwrap_or(' ');
                let last = t.chars().last().unwrap_or(' ');
                (t, !".,;:!?%)]}".contains(first), !"([{".contains(last), None)
            }
        };
        if after && before {
            buf.push(' ');
        }
        buf.push_str(&text);
        after = aft;
        prev = text.chars().last();
        cap = match spacing {
            Some(sp) => (sp == Close && SENTENCE_END.contains(text.as_str())) || (cap && "\"'([".contains(text.as_str())),
            None => text.trim_end().chars().last().is_some_and(|c| SENTENCE_END.contains(c)),
        };
    }
    Rendered { text: buf, backspaces }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn say(raw: &str, punct: bool) -> String {
        render(&tokenize(raw, true, punct), false, true, None, None).text
    }

    #[test]
    fn punctuation_and_breaks() {
        assert_eq!(say("is it ready question mark", false), "Is it ready?");
        assert_eq!(say("hello comma how are you", true), "Hello, how are you");
        assert_eq!(say("hello comma how are you", false), "Hello comma how are you");
        assert_eq!(say("dear team new paragraph thanks", false), "Dear team\n\nThanks");
        assert_eq!(say("she said open quote hi close quote.", false), "She said \"hi\".");
        assert_eq!(say("2 plus 2 equals 4", true), "2 + 2 = 4");
        assert_eq!(say("1 plus 2 plus 3", true), "1 + 2 + 3");
        assert_eq!(say("email me at sam at sign example dot com", true), "Email me at sam@example.com");
    }

    #[test]
    fn a_question_mark_replaces_the_full_stop_before_it() {
        let r = render(&tokenize("question mark", true, false), false, false, None, Some('.'));
        assert_eq!(r, Rendered { text: "?".into(), backspaces: 1 });
        assert_eq!(say("Done. period", true), "Done.");
    }

    #[test]
    fn modes() {
        assert_eq!(apply_mode("hello there friend", Some("caps")), "HELLO THERE FRIEND");
        assert_eq!(apply_mode("o'neil goes home", Some("title")), "O'neil Goes Home");
    }
}
