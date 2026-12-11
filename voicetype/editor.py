"""Carries out dictation and voice commands in whatever app has focus.

VoiceType can't read other programs' documents, so it remembers what it has
typed since dictation started (the "session") and where the cursor is in it.
Selecting, formatting and undoing work on that text with ordinary arrow and
shift keys, which every editor understands. If you click or type yourself,
the session is forgotten (reset) so nothing lands in the wrong place; after
that, case and format commands act on whatever you have selected.
"""

import re
import sys
import threading
from dataclasses import dataclass

from . import commands as cmds
from .formatting import render, tokenize


@dataclass
class Chunk:
    start: int
    text: str
    dead: bool = False

    @property
    def end(self):
        return self.start + len(self.text)


def _transform(text, how):
    if how == "upper":
        return text.upper()
    if how == "lower":
        return text.lower()
    if how == "capitalize":
        return text[:1].upper() + text[1:]
    return re.sub(r"(?<![\w'])([^\W\d_])", lambda m: m.group(1).upper(), text)


class Editor:
    MAX_REACH = 4000  # arrow presses; beyond this it's slow and risky

    def __init__(self, writer, commands=True, spoken_punct=False, on_ui=None, system=None, mac=None,
                 dictionary=None):
        self.w = writer
        self.dictionary = dictionary
        self.commands = commands
        self.spoken_punct = spoken_punct
        self.on_ui = on_ui or (lambda *_: None)
        self.mac = sys.platform == "darwin" if mac is None else mac
        if system is None:
            from . import output as system
        self.system = system
        self.mode = None
        self.lock = threading.RLock()
        self.reset()

    # --- session --------------------------------------------------------------
    def reset(self):
        with self.lock:
            self.doc = ""
            self.cursor = 0
            self.sel = None
            self.chunks = []
            self.undo_stack = []  # (start, removed, inserted)
            self.scratched = []   # (start, text)
            self.recent = None    # range the last format/case command used, for chaining

    @property
    def known(self):
        return bool(self.doc)

    def _context(self):
        if not self.doc:
            return None, False, ""
        pos = self.sel[0] if self.sel else self.cursor
        before = self.doc[:pos]
        if not before:
            return False, True, ""
        ch = before[-1]
        if ch.isspace() or ch in "([{<'/\\-_@^~$#—":
            after = False
        elif ch == '"':
            after = before.count('"') % 2 == 0  # closing quote wants a space, opening doesn't
        else:
            after = True
        stripped = before.rstrip(" \t")
        cap = not stripped or stripped[-1] in ".!?\n" or stripped.endswith(('."', '!"', '?"'))
        return after, cap, ch

    # --- model bookkeeping ------------------------------------------------------
    def _edit(self, start, end, new):
        """Update our copy of the document after replacing [start, end) with new."""
        old = self.doc[start:end]
        self.doc = self.doc[:start] + new + self.doc[end:]
        delta = len(new) - (end - start)
        for c in self.chunks:
            if c.dead or c.end <= start:
                continue  # entirely before the edit
            if c.start >= end:
                c.start += delta  # entirely after: just moves
            elif c.start < start and c.end <= end:
                c.text = c.text[:start - c.start]  # its tail was deleted
            else:
                c.dead = True
        self.undo_stack = [(s + delta if s >= end else s, r, i) for s, r, i in self.undo_stack]
        self.scratched = [(s + delta if s >= end else s, t) for s, t in self.scratched]
        self.cursor = start + len(new)
        self.sel = None
        self.recent = None
        return old

    def _trim(self, s, e):
        while s < e and self.doc[s].isspace():
            s += 1
        while e > s and self.doc[e - 1].isspace():
            e -= 1
        return s, e

    def _last_chunk(self):
        for c in reversed(self.chunks):
            if not c.dead and c.text and self.doc[c.start:c.end] == c.text:
                return c
        return None

    # --- moving the real cursor -------------------------------------------------
    def _goto(self, pos):
        if self.sel:
            s, e = self.sel
            if pos <= s:
                self.w.tap("left")
                self.cursor = s
            else:
                self.w.tap("right")
                self.cursor = e
            self.sel = None
        delta = pos - self.cursor
        if abs(delta) > self.MAX_REACH:
            return False
        if delta:
            self.w.tap("right" if delta > 0 else "left", abs(delta))
        self.cursor = pos
        return True

    def _select(self, start, end):
        if self.sel == (start, end):
            return True
        if not self._goto(end):
            return False
        if end > start:
            self.w.select_left(end - start)
            self.sel = (start, end)
            self.cursor = start
        return True

    def _replace(self, start, end, new):
        """Replace doc[start:end] with new, in the real app and in our copy."""
        if end > start:
            if not self._select(start, end):
                return None
            if new:
                self.w.write(new)
            else:
                self.w.tap("backspace")
        else:
            if not self._goto(start):
                return None
            if new:
                self.w.write(new)
        return self._edit(start, end, new)

    # --- entry point --------------------------------------------------------------
    def handle(self, raw):
        """Act on one transcribed phrase. Returns (kind, message) for the UI, or None."""
        with self.lock:
            raw = raw.strip()
            if not raw:
                return None
            if self.commands:
                cmd = cmds.parse(raw, mac=self.mac)
                if cmd:
                    feedback = self.run(cmd)
                    if feedback is not None:
                        return feedback
            return self.dictate(raw)

    def dictate(self, raw, tokens=None):
        tokens = tokens if tokens is not None else tokenize(raw, self.commands, self.spoken_punct)
        after, cap, prev = self._context()
        if self.sel and tokens and tokens[0][0] == "text":
            tokens = self._match_replaced(tokens)
        shown = ""
        for kind, value in render(tokens, after, cap, self.mode, prev):
            if kind == "text":
                self.insert(value)
                shown += value
            else:
                self.press((), value)
                shown += {"enter": " ⏎", "tab": " ⇥"}.get(value, "")
        if not shown.strip() and "\n" in shown + "".join(str(t[1]) for t in tokens):
            return ("cmd", "New paragraph" if any(t[1] == "\n\n" for t in tokens) else "New line")
        shown = shown.strip()
        return ("text", shown) if shown else None

    def _match_replaced(self, tokens):
        """Saying a word over a selection: keep the selected text's case and punctuation.
        Whisper writes a lone word as "Ready." even when it goes mid-sentence."""
        old = self.doc[self.sel[0]:self.sel[1]]
        kind, text, sp = tokens[-1]
        if kind == "text" and text[-1:] in ".!?" and not text.endswith("..") and old[-1:] not in ".!?":
            tokens = tokens[:-1] + [(kind, text[:-1], sp)]
        kind, text, sp = tokens[0]
        if old[:1].islower() and text[:1].isupper() and text[1:2].islower() and not re.match(r"I\b", text):
            tokens = [(kind, text[0].lower() + text[1:], sp)] + tokens[1:]
        return [t for t in tokens if t[1]]

    def insert(self, text):
        # A fresh session starts at 0: we only know about what we type from here on.
        start, end = self.sel if self.sel else (self.cursor, self.cursor)
        self.w.write(text)  # with a selection, this replaces it
        old = self._edit(start, end, text)
        self.chunks.append(Chunk(start, text))
        self.undo_stack.append((start, old, text))

    # --- keys -----------------------------------------------------------------------
    def press(self, mods, key, count=1):
        mods = tuple(mods)
        for _ in range(count):
            if mods:
                self.w.combo(mods, key)
            else:
                self.w.tap(key)
        self._track_key(mods, key, count)

    def _track_key(self, mods, key, count):
        if not self.doc:
            return
        p = cmds.primary(self.mac)
        if mods:
            if mods == (p,) and key in ("b", "i", "u", "c"):
                return  # formatting/copy doesn't move anything
            self.reset()
            return
        for _ in range(count):
            if key in ("enter", "tab", "space"):
                s, e = self.sel or (self.cursor, self.cursor)
                self._edit(s, e, {"enter": "\n", "tab": "\t", "space": " "}[key])
            elif key == "backspace":
                if self.sel:
                    self._edit(*self.sel, "")
                elif self.cursor > 0:
                    self._edit(self.cursor - 1, self.cursor, "")
            elif key == "delete":
                if self.sel:
                    self._edit(*self.sel, "")
                elif self.cursor < len(self.doc):
                    self._edit(self.cursor, self.cursor + 1, "")
            elif key in ("left", "right"):
                if self.sel:
                    self.cursor = self.sel[0] if key == "left" else self.sel[1]
                    self.sel = None
                else:
                    self.cursor += -1 if key == "left" else 1
                    if not 0 <= self.cursor <= len(self.doc):
                        self.reset()
                        return
            else:
                self.reset()  # home/end/up/down etc: we no longer know where the cursor is
                return

    # --- commands ---------------------------------------------------------------------
    def run(self, c):
        """Carry out a command. None means "not a command after all, type it"."""
        a = c.action
        if a == "scratch":
            return self.scratch(c.count)
        if a == "restore":
            return self.restore()
        if a == "undo":
            return self.undo()
        if a == "select_last":
            chunk = self._last_chunk()
            if not chunk:
                return ("warn", "Nothing to select yet. This works on what you dictated since you last clicked.")
            return self._select_feedback(*self._trim(chunk.start, chunk.end))
        if a == "select_unit":
            return self.select_unit(c.arg, c.extra["previous"])
        if a == "phrase":
            return self.phrase(c.arg, c.extra["op"])
        if a == "transform":
            return self.transform(c.arg)
        if a == "format":
            return self.format(c.arg)
        if a == "mode":
            return self.set_mode(c.arg, c.extra["state"])
        if a == "delete_words":
            return self.delete_words(c.count)
        if a in ("select_line", "delete_line"):
            return self.line(a == "delete_line")
        if a == "keys":
            mods, key = c.arg
            self.press(mods, key, c.count)
            label = "+".join([m.title() for m in mods] + [key.replace("_", " ").title()])
            return ("cmd", f"Pressed {label}" + (f" ×{c.count}" if c.count > 1 else ""))
        if a == "raw":
            self.insert(c.arg)
            return ("cmd", "Added a space")
        if a in ("raw_text", "spell"):
            if not c.arg:
                return None
            return self.dictate(c.arg, tokens=[("text", c.arg, None)])
        if a == "emoji":
            if self.mac:
                self.press(("ctrl", "cmd"), "space")
            elif sys.platform == "win32":
                self.press(("cmd",), ".")
            else:
                return ("warn", "The emoji picker shortcut is only available on Windows and Mac.")
            return ("cmd", "Opened the emoji picker")
        if a == "open_url":
            self.system.open_url(c.arg)
            self.reset()
            return ("cmd", "Opening " + c.arg.split("//", 1)[-1].removeprefix("www."))
        if a == "launch":
            ok = self.system.launch_app(c.arg)
            self.reset()
            return ("cmd", f"Opening {c.arg.title()}") if ok else ("warn", f"Couldn't find {c.arg.title()} on this computer.")
        if a == "ui":
            self.on_ui(c.arg)
            return ("cmd", {"settings": "Opening settings", "help": "Showing voice commands",
                            "dictionary": "Opening your dictionary",
                            "stop": "Stopped listening", "pause": "Paused"}.get(c.arg, c.arg))
        if a == "dict_add":
            return self.add_to_dictionary(c.arg)
        return None

    def scratch(self, count=1):
        removed = []
        for _ in range(count):
            if self.sel:
                s, e = self.sel
                # a whole phrase is selected: take the space before it too
                for c in self.chunks:
                    if not c.dead and self.doc[c.start:c.end] == c.text and self._trim(c.start, c.end) == (s, e):
                        s, e = c.start, c.end
                        break
            else:
                chunk = self._last_chunk()
                if not chunk:
                    break
                s, e = chunk.start, chunk.end
            text = self._replace(s, e, "")
            if text is None:
                break
            self.undo_stack.append((s, text, ""))
            self.scratched.append((s, text))
            removed.append(text)
        if removed:
            gone = " ".join(t.strip() for t in reversed(removed))
            return ("cmd", f"Removed “{gone}”")
        if not self.doc:
            picked = self.w.copy_selection()
            if picked:
                self.w.tap("backspace")
                return ("cmd", f"Removed “{picked.strip()}”")
        return ("warn", "Nothing to scratch yet.")

    def add_to_dictionary(self, word=None):
        """"add Kowalski to my dictionary", or select a word anywhere and say "add that to my dictionary"."""
        if self.dictionary is None:
            return ("warn", "The dictionary isn't available here.")
        if not word:
            span = self.sel or self.recent
            word = self.doc[span[0]:span[1]] if span and self.doc else self.w.copy_selection()
        word = (word or "").strip()
        if not word:
            return ("warn", "Select the word or name first, then say “add that to my dictionary”.")
        if len(word.split()) > 4 or len(word) > 60:
            return ("warn", "That's a lot for one entry. Select just the word or name, then say it again.")
        added = self.dictionary.add_word(word)
        if not added:
            return ("warn", "Couldn't add that one.")
        self.on_ui("dictionary-changed")
        return ("cmd", f"Added “{added}” to your dictionary")

    def restore(self):
        if not self.scratched:
            return ("warn", "Nothing to restore.")
        start, text = self.scratched.pop()
        start = min(start, len(self.doc))
        if self._replace(start, start, text) is None:
            return ("warn", "That's too far back to reach.")
        self.chunks.append(Chunk(start, text))
        self.undo_stack.append((start, "", text))
        return ("cmd", f"Restored “{text.strip()}”")

    def undo(self):
        while self.undo_stack:
            start, removed, inserted = self.undo_stack.pop()
            if self.doc[start:start + len(inserted)] != inserted:
                continue
            if self._replace(start, start + len(inserted), removed) is None:
                return ("warn", "That's too far back to reach.")
            for c in self.chunks:
                if not c.dead and c.start == start and c.text == inserted:
                    if removed:
                        c.text = removed
                    else:
                        c.dead = True
                    break
            else:
                if removed:
                    self.chunks.append(Chunk(start, removed))
            if not inserted and self.scratched and self.scratched[-1] == (start, removed):
                self.scratched.pop()
            return ("cmd", "Undid the last change")
        return ("warn", "Nothing to undo.")

    def _select_feedback(self, s, e):
        if not self._select(s, e):
            return ("warn", "That's too far back to reach.")
        text = " ".join(self.doc[s:e].split())
        return ("cmd", f"Selected “{text[:60]}{'…' if len(text) > 60 else ''}”")

    def _units(self, unit):
        if unit == "paragraph":
            return [(m.start(), m.end()) for m in re.finditer(r"[^\n]+", self.doc) if m.group().strip()]
        out = []
        for m in re.finditer(r"[^.!?\n]+(?:[.!?]+[\"')\]]*)?", self.doc):
            s = m.start() + len(m.group()) - len(m.group().lstrip())
            e = m.start() + len(m.group().rstrip())
            if e > s:
                out.append((s, e))
        return out

    def select_unit(self, unit, previous):
        if not self.doc:
            return ("warn", f"I can only select a {unit} you dictated since you last clicked or typed.")
        units = self._units(unit)
        if not units:
            return ("warn", f"No {unit} to select.")
        if self.sel:
            ref = self.sel[0]
            idx = max((i for i, (s, e) in enumerate(units) if s <= ref), default=0)
            if previous:
                idx -= 1
        else:
            ref = self.cursor
            idx = max((i for i, (s, e) in enumerate(units) if s < ref), default=0)
            if previous and units[idx][1] > ref:
                idx -= 1  # cursor is inside this one, so "previous" is the one before
        if idx < 0:
            return ("warn", f"There's no earlier {unit} in what you dictated.")
        return self._select_feedback(*units[idx])

    def _find(self, phrase):
        words = re.findall(r"[\w']+", phrase)
        if not words:
            return None
        rx = r"(?<![\w'])" + r"[\W_]+".join(re.escape(w) for w in words) + r"(?![\w'])"
        matches = list(re.finditer(rx, self.doc, re.I))
        if not matches:
            return None
        before = [m for m in matches if m.end() <= (self.sel[0] if self.sel else self.cursor)]
        m = (before or matches)[-1]
        return m.start(), m.end()

    def phrase(self, phrase, op):
        span = self._find(phrase) if self.doc else None
        if not span:
            return None  # not in this session's text: treat "select the best one" as dictation
        fb = self._select_feedback(*span)
        if op != "select" and fb[0] == "cmd":
            return self._apply_format(op, fb)
        return fb

    def _target(self):
        """Range for case/format commands: our selection, the text the previous
        format command used ("bold that, italicize that"), else the last phrase."""
        if self.sel:
            return self.sel
        if self.recent:
            return self.recent
        chunk = self._last_chunk()
        return self._trim(chunk.start, chunk.end) if chunk else None

    def transform(self, how):
        target = self._target() if self.doc else None
        if target is None:
            picked = self.w.copy_selection()
            if not picked:
                return ("warn", "Select some text first, then say it again.")
            new = _transform(picked, how)
            self.w.write(new)
            self.w.select_left(len(new))
            return ("cmd", f"Changed to “{new.strip()[:60]}”")
        s, e = target
        old = self.doc[s:e]
        new = _transform(old, how)
        if new == old:
            self._done_with((s, e))
            return ("cmd", "Already like that")
        # keep the phrase this came from intact, so "scratch that" still removes all of it
        chunk = next((c for c in self.chunks if not c.dead and c.start <= s and e <= c.end), None)
        whole = chunk and chunk.text[:s - chunk.start] + new + chunk.text[e - chunk.start:]
        if self._replace(s, e, new) is None:
            return ("warn", "That's too far back to reach.")
        if chunk:
            chunk.text, chunk.dead = whole, False
        self.undo_stack.append((s, old, new))
        self._done_with((s, s + len(new)))
        return ("cmd", f"Changed to “{new.strip()[:60]}”")

    def _done_with(self, span):
        """Leave the cursor after the text a command changed, so the next thing you
        say doesn't overwrite it, but remember it for a follow-up command."""
        if self.sel:
            self._goto(self.sel[1])
        self.recent = span

    def _apply_format(self, style, fb=None):
        key = {"bold": "b", "italic": "i", "underline": "u"}[style]
        span = self.sel
        self.press((cmds.primary(self.mac),), key)
        if span:
            self._done_with(span)
        word = {"bold": "Bold", "italic": "Italic", "underline": "Underline"}[style]
        if fb:
            return ("cmd", f"{word}: {fb[1].removeprefix('Selected ')}")
        return ("cmd", f"{word} applied")

    def format(self, style):
        if self.doc:
            target = self._target()
            if target and not self._select(*target):
                return ("warn", "That's too far back to reach.")
        return self._apply_format(style)

    def set_mode(self, which, state):
        on = (self.mode != which) if state == "toggle" else state == "on"
        self.mode = which if on else (None if self.mode == which else self.mode)
        self.on_ui(f"mode:{self.mode or 'none'}")
        name = "Caps lock" if which == "caps" else "Title lock"
        return ("cmd", f"{name} {'on' if on else 'off'}")

    def delete_words(self, n):
        if self.doc and not self.sel:
            before = self.doc[:self.cursor]
            i = len(before)
            for _ in range(n):
                while i > 0 and before[i - 1].isspace():
                    i -= 1
                while i > 0 and not before[i - 1].isspace():
                    i -= 1
            if i < self.cursor:
                removed = self._replace(i, self.cursor, "")
                if removed is not None:
                    self.undo_stack.append((i, removed, ""))
                    return ("cmd", f"Removed “{removed.strip()}”")
        word_mod = "alt" if self.mac else "ctrl"
        self.press((word_mod,), "backspace", n)
        return ("cmd", f"Deleted {n} word{'s' if n > 1 else ''}")

    def line(self, delete):
        if self.mac:
            self.w.combo(("cmd",), "left")
        else:
            self.w.tap("home")
        if delete:
            self.w.combo(("shift",), "down")
            self.w.tap("backspace")
        else:
            self.w.combo(("shift", "cmd") if self.mac else ("shift",), "right" if self.mac else "end")
        self.reset()
        return ("cmd", "Deleted the line" if delete else "Selected the line")
