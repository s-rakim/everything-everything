"""Your personal dictionary.

Words: names, brands and jargon you want spelled your way. They're handed to
Whisper as hints so it leans towards them, and anything with unusual capitals
("iPhone", "SQL", "McAllister") is also corrected after the fact.

Swaps: "when you hear X, type Y". Fixes a name it keeps mishearing, or turns a
short phrase like "my email" into the full address.

Saved in ~/.voicetype/config.json under "dictionary".
"""

import re
import threading

from . import config

KEY = "dictionary"
MAX_HINT_WORDS = 60  # Whisper only reads ~220 tokens of hints; the rest would be cut anyway


def _phrase_pattern(phrase):
    words = [re.escape(w) for w in phrase.split()]
    return re.compile(r"(?<![\w'])" + r"[\s,.-]+".join(words) + r"(?![\w'])", re.IGNORECASE)


def _odd_caps(word):
    """True for spellings a lowercase-or-Capitalized transcript would get wrong."""
    return any(c.isupper() for c in word[1:]) or any(not c.isalpha() and not c.isspace() for c in word)


class Dictionary:
    def __init__(self, words=(), swaps=()):
        self.lock = threading.Lock()
        self.words = []
        self.swaps = []
        self.set(words, swaps)

    # --- storage ---------------------------------------------------------------
    @classmethod
    def load(cls):
        data = config.load().get(KEY) or {}
        return cls(data.get("words", []), [tuple(s) for s in data.get("swaps", []) if len(s) == 2])

    def save(self):
        with self.lock:
            config.save({KEY: {"words": list(self.words), "swaps": [list(s) for s in self.swaps]}})

    def set(self, words, swaps):
        clean_words, seen = [], set()
        for w in words:
            w = " ".join(str(w).split())
            if w and w.lower() not in seen:
                seen.add(w.lower())
                clean_words.append(w)
        clean_swaps = []
        for heard, typed in swaps:
            heard, typed = " ".join(str(heard).split()), str(typed).strip()
            if heard and typed:
                clean_swaps.append((heard, typed))
        rules = [(_phrase_pattern(h), t) for h, t in sorted(clean_swaps, key=lambda s: -len(s[0]))]
        rules += [(_phrase_pattern(w), w) for w in clean_words if _odd_caps(w)]
        with self.lock:
            self.words, self.swaps, self._rules = clean_words, clean_swaps, rules

    def add_word(self, word):
        word = " ".join(word.split()).strip(" .,!?;:\"'“”")
        if not word or len(word) > 60:
            return None
        if word.lower() in (w.lower() for w in self.words):
            return word
        self.set(self.words + [word], self.swaps)
        self.save()
        return word

    # --- use ---------------------------------------------------------------------
    def hints(self):
        with self.lock:
            words = self.words[:MAX_HINT_WORDS]
        return ", ".join(words) or None

    def apply(self, text):
        with self.lock:
            rules = self._rules
        for pattern, typed in rules:
            text = pattern.sub(lambda m: typed, text)
        return text


_shared = None


def shared():
    """The one dictionary the running app uses; the settings window edits this same object."""
    global _shared
    if _shared is None:
        _shared = Dictionary.load()
    return _shared
