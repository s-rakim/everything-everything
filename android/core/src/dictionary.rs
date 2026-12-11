//! Your personal dictionary: words spelled your way, and "when you hear X, type Y" swaps.

use regex::Regex;
use serde::Deserialize;

#[derive(Deserialize, Default, Clone, Debug)]
pub struct Dictionary {
    #[serde(default)]
    pub words: Vec<String>,
    #[serde(default)]
    pub swaps: Vec<(String, String)>,
}

fn is_word(c: char) -> bool {
    c.is_alphanumeric() || c == '_' || c == '\''
}

/// A phrase matched as whole words, any case, with spaces, commas or hyphens between its words.
fn pattern(phrase: &str) -> Option<Regex> {
    let parts: Vec<String> = phrase.split_whitespace().map(regex::escape).collect();
    if parts.is_empty() {
        return None;
    }
    Regex::new(&format!("(?i){}", parts.join(r"[\s,.-]+"))).ok()
}

/// Capitals a lowercase-or-Capitalized transcript would get wrong ("iPhone", "SQL", "McAllister").
fn odd_caps(word: &str) -> bool {
    word.chars().skip(1).any(char::is_uppercase) || word.chars().any(|c| !c.is_alphabetic() && !c.is_whitespace())
}

fn replace_whole(text: &str, rx: &Regex, with: &str) -> String {
    let mut out = String::with_capacity(text.len());
    let mut last = 0;
    let mut at = 0;
    while let Some(m) = rx.find_at(text, at) {
        let before_ok = text[..m.start()].chars().last().is_none_or(|c| !is_word(c));
        let after_ok = text[m.end()..].chars().next().is_none_or(|c| !is_word(c));
        if before_ok && after_ok && !m.as_str().is_empty() {
            out.push_str(&text[last..m.start()]);
            out.push_str(with);
            last = m.end();
            at = m.end();
        } else {
            // try again from the next character
            at = m.start() + text[m.start()..].chars().next().map_or(1, char::len_utf8);
        }
        if at >= text.len() {
            break;
        }
    }
    out.push_str(&text[last..]);
    out
}

impl Dictionary {
    pub fn apply(&self, text: &str) -> String {
        let mut swaps: Vec<&(String, String)> = self.swaps.iter().filter(|(h, t)| !h.trim().is_empty() && !t.trim().is_empty()).collect();
        swaps.sort_by_key(|(h, _)| std::cmp::Reverse(h.len()));
        let mut out = text.to_string();
        for (heard, typed) in swaps {
            if let Some(rx) = pattern(heard) {
                out = replace_whole(&out, &rx, typed.trim());
            }
        }
        for word in self.words.iter().filter(|w| odd_caps(w)) {
            if let Some(rx) = pattern(word) {
                out = replace_whole(&out, &rx, word);
            }
        }
        out
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn swaps_and_spellings() {
        let d = Dictionary {
            words: vec!["McAllister".into(), "iPhone".into(), "Nguyen".into()],
            swaps: vec![("my email".into(), "sam@example.com".into()), ("voice type".into(), "VoiceType".into())],
        };
        assert_eq!(d.apply("send it to my email please"), "send it to sam@example.com please");
        assert_eq!(d.apply("I love voice-type and my iphone"), "I love VoiceType and my iPhone");
        assert_eq!(d.apply("mcallister's report"), "mcallister's report"); // part of a longer word: left alone
        assert_eq!(d.apply("ask mcallister."), "ask McAllister.");
        assert_eq!(d.apply("my emails"), "my emails");
    }
}
