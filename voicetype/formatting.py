"""Inline dictation formatting: spoken punctuation and symbols, line breaks,
Enter/Tab inside a phrase, spacing between phrases and capitalisation.

A phrase is split into tokens (plain text, symbols, line breaks, key presses)
and then joined back together with the right spacing for each symbol.
"""

import re

# How a symbol sits next to its neighbours: (space before, space after)
OPEN, CLOSE, JOIN, INFIX, PREFIX = "open", "close", "join", "infix", "prefix"
SPACING = {
    OPEN: (True, False),    # ( [ { “
    CLOSE: (False, True),   # . , ? ! ) ] }
    JOIN: (False, False),   # well-known, john@mail, and/or
    INFIX: (True, True),    # 2 + 2 = 4, Tom & Jerry
    PREFIX: (True, False),  # $5, #launch
}

TEXT, SYM, BREAK, KEY = "text", "sym", "break", "key"

# (what you say, what gets written, spacing, always on?, only between numbers?)
# Always-on entries are phrases nobody says by accident ("question mark", "at sign").
# The rest are everyday words ("comma", "dash", "plus"), so they need
# "say punctuation" switched on in Settings.
SYMBOLS = [
    ("open paren|open parenthesis|open parentheses|left paren|left parenthesis|open round bracket", "(", OPEN, True, False),
    ("close paren|close parenthesis|close parentheses|right paren|right parenthesis|close round bracket", ")", CLOSE, True, False),
    ("open angle bracket|left angle bracket", "<", OPEN, True, False),
    ("close angle bracket|right angle bracket", ">", CLOSE, True, False),
    ("open curly brace|open curly bracket|open brace|left brace", "{", OPEN, True, False),
    ("close curly brace|close curly bracket|close brace|right brace", "}", CLOSE, True, False),
    ("open square bracket|open bracket|left bracket", "[", OPEN, True, False),
    ("close square bracket|close bracket|right bracket", "]", CLOSE, True, False),
    ("open single quote|begin single quote", "'", OPEN, True, False),
    ("close single quote|end single quote", "'", CLOSE, True, False),
    ("open quotation marks|open quotation mark|open quotes|open quote|begin quote", '"', OPEN, True, False),
    ("close quotation marks|close quotation mark|close quotes|close quote|end quote|unquote", '"', CLOSE, True, False),
    ("press em dash|em dash|m dash", "—", JOIN, True, False),
    ("press hyphen|press dash|hyphen symbol|hyphen sign|dash symbol|dash sign|press minus", "-", JOIN, True, False),
    ("press underscore|underscore", "_", JOIN, True, False),
    ("press asterisk|press star|asterisk symbol|asterisk sign|star symbol", "*", JOIN, True, False),
    ("press plus|plus sign|plus symbol", "+", INFIX, True, False),
    ("press equals|equals sign|equals symbol|equal sign", "=", INFIX, True, False),
    ("press forward slash|press slash|forward slash|slash symbol", "/", JOIN, True, False),
    ("press back slash|press backslash|back slash|backslash", "\\", JOIN, True, False),
    ("press tilde|tilde symbol|tilde sign", "~", PREFIX, True, False),
    ("press pipe|pipe symbol|pipe sign", "|", INFIX, True, False),
    ("press at sign|press at|at sign|at symbol", "@", JOIN, True, False),
    ("press pound|press hash|hash symbol|hash sign|pound symbol|pound sign", "#", PREFIX, True, False),
    ("press dollar|dollar sign|dollar symbol", "$", PREFIX, True, False),
    ("press percent|percent sign|percent symbol", "%", CLOSE, True, False),
    ("press caret|caret sign|caret symbol", "^", JOIN, True, False),
    ("press ampersand|ampersand|and symbol|and sign", "&", INFIX, True, False),
    ("less than symbol|less than sign|less symbol", "<", INFIX, True, False),
    ("greater than symbol|greater than sign|greater symbol", ">", INFIX, True, False),
    ("press apostrophe|apostrophe", "'", JOIN, True, False),
    ("press question mark|question mark|alama ya kuuliza", "?", CLOSE, True, False),
    ("press exclamation mark|press exclamation point|exclamation mark|exclamation point|alama ya mshangao", "!", CLOSE, True, False),
    ("press semicolon|press semi colon|semicolon|semi colon", ";", CLOSE, True, False),
    ("press colon", ":", CLOSE, True, False),
    ("ellipsis|dot dot dot", "...", CLOSE, True, False),
    ("press period|press full stop|press dot", ".", CLOSE, True, False),
    ("press comma", ",", CLOSE, True, False),
    # everyday words: only with "say punctuation" on
    ("comma|koma|mkato", ",", CLOSE, False, False),
    ("period|full stop|nukta", ".", CLOSE, False, False),
    ("colon", ":", CLOSE, False, False),
    ("hyphen|dash", "-", JOIN, False, False),
    ("hashtag|hash tag", "#", PREFIX, False, False),
    ("asterisk", "*", JOIN, False, False),
    ("dot", ".", JOIN, False, False),
    ("multiplied by|times", "*", INFIX, False, True),
    ("divided by", "/", INFIX, False, True),
    ("plus", "+", INFIX, False, True),
    ("minus", "-", INFIX, False, True),
    ("equals|is equal to", "=", INFIX, False, True),
    ("to the power of", "^", JOIN, False, True),
]

BREAKS = [("new paragraph|aya mpya", "\n\n"), ("new line|newline|mstari mpya", "\n")]
INLINE_KEYS = [("press enter|press return|hit enter", "enter"), ("press tab", "tab")]

_TRAIL = r"(?P<trail>[,.;:!?]?)"


def _words(pattern):
    # "em dash" also matches "em-dash" and "Em  Dash"
    return pattern.replace(" ", r"[\s-]+")


def _compile():
    rules = []
    for spoken, out, spacing, always, numeric in SYMBOLS:
        pat = _words(spoken)
        if numeric:
            rx = re.compile(rf"(?<=\d)\s*\b(?:{pat})\b\s*(?=\d)", re.I)
        else:
            rx = re.compile(rf"[,;]?[ \t]*\b(?:{pat})\b{_TRAIL}", re.I)
        rules.append((rx, SYM, (out, spacing), always))
    for spoken, out in BREAKS:
        rules.append((re.compile(rf"[,;]?[ \t]*\b(?:{_words(spoken)})\b{_TRAIL}", re.I), BREAK, out, True))
    for spoken, key in INLINE_KEYS:
        rules.append((re.compile(rf"[,;]?[ \t]*\b(?:{_words(spoken)})\b{_TRAIL}", re.I), KEY, key, True))
    return rules


_RULES = _compile()
_MARK = re.compile("\x00(.)\x00", re.S)


def tokenize(raw, commands=True, spoken_punct=False):
    """Phrase -> [(kind, value, spacing)]."""
    if not commands:
        return [(TEXT, raw.strip(), None)] if raw.strip() else []

    found = []

    def mark(kind, value):
        found.append((kind, value))
        return "\x00" + chr(0xE000 + len(found) - 1) + "\x00"

    text = raw
    # line breaks and keys first, so "press enter" isn't read as "press" + something
    ordered = [r for r in _RULES if r[1] in (BREAK, KEY)] + [r for r in _RULES if r[1] == SYM]
    for rx, kind, value, always in ordered:
        if not (always or spoken_punct):
            continue

        def repl(m, kind=kind, value=value):
            trail = m.groupdict().get("trail") or ""
            out = mark(kind, value)
            if kind == SYM and value[0] in ')]}"\'' and trail in (".", "!", "?"):
                out += mark(SYM, (trail, CLOSE))  # keep the sentence's own full stop after a bracket
            return out

        text = rx.sub(repl, text)

    tokens = []
    parts = _MARK.split(text)
    for i, part in enumerate(parts):
        if i % 2:
            kind, value = found[ord(part) - 0xE000]
            if kind == SYM:
                tokens.append((SYM, value[0], value[1]))
            else:
                tokens.append((kind, value, None))
        elif part.strip():
            tokens.append((TEXT, part.strip(), None))
    return tokens


def apply_mode(text, mode):
    if mode == "caps":
        return text.upper()
    if mode == "title":
        return re.sub(r"(?<![\w'])([^\W\d_])", lambda m: m.group(1).upper(), text)
    return text


def capitalise(text):
    for i, c in enumerate(text):
        if c.isalpha():
            return text[:i] + c.upper() + text[i + 1:]
    return text


_SENTENCE_END = ".!?"
_PUNCT = ".,;:!?"


def render(tokens, after=None, cap=False, mode=None, prev=""):
    """Tokens -> [("text", str) | ("key", name)].

    after: whether the text before the cursor wants a space after it
           (None when we don't know what's there, e.g. right after you clicked).
    cap:   whether the next word starts a sentence.
    prev:  the character right before the cursor, if known.
    """
    actions = []
    buf = ""

    def flush():
        nonlocal buf
        if buf:
            actions.append(("text", buf))
            buf = ""

    for kind, value, spacing in tokens:
        if kind == KEY:
            flush()
            actions.append(("key", value))
            if value == "enter":
                after, cap, prev = False, True, "\n"
            elif value == "tab":
                after, prev = False, "\t"
            continue

        if kind == BREAK:
            buf = buf.rstrip(" ,;:")
            buf += value
            after, cap, prev = False, True, "\n"
            continue

        if kind == SYM:
            text = value
            before, aft = SPACING[spacing]
            last = buf[-1:] or prev
            if text in _PUNCT and last and last in _PUNCT and not (buf or prev).endswith("..."):
                if last == text:
                    continue  # "Hello. period" -> "Hello."
                if buf:
                    buf = buf[:-1]
                else:
                    flush()
                    actions.append(("key", "backspace"))  # Whisper's "." -> the "?" you asked for
                    after = False
        else:
            text = apply_mode(value, mode)
            if cap:
                text = capitalise(text)
            before = text[0] not in ".,;:!?%)]}"
            aft = text[-1] not in "([{"

        if after and before:
            buf += " "
        buf += text
        after = aft
        prev = text[-1]
        if kind == SYM:
            cap = (spacing == CLOSE and text in _SENTENCE_END) or (cap and text in "\"'([")
        else:
            cap = text.rstrip()[-1:] in _SENTENCE_END

    flush()
    return actions
