import pytest

from voicetype.editor import Editor


class TextBox:
    """Acts like a plain editor (Notepad, a chat box): caret, selection, clipboard, shortcuts.
    Implements the same methods as voicetype.output.Writer, so the Editor drives it the same way."""

    def __init__(self, text=""):
        self.text = text
        self.caret = len(text)
        self.anchor = None
        self.clipboard = ""
        self.formatted = []  # (style key, text it was applied to)
        self.pressed = []    # shortcuts that do nothing here
        self.primary = "ctrl"

    def injecting(self):
        return False

    def selection(self):
        if self.anchor is None or self.anchor == self.caret:
            return None
        return min(self.anchor, self.caret), max(self.anchor, self.caret)

    def selected_text(self):
        sel = self.selection()
        return self.text[sel[0]:sel[1]] if sel else ""

    def write(self, s):
        sel = self.selection()
        a, b = sel if sel else (self.caret, self.caret)
        self.text = self.text[:a] + s + self.text[b:]
        self.caret, self.anchor = a + len(s), None

    def select_left(self, n):
        if self.anchor is None:
            self.anchor = self.caret
        self.caret = max(0, self.caret - n)

    def copy_selection(self):
        return self.selected_text() or None

    def tap(self, key, times=1):
        for _ in range(times):
            self._key((), key)

    def combo(self, mods, key):
        self._key(tuple(mods), key)

    def _line_bounds(self):
        start = self.text.rfind("\n", 0, self.caret) + 1
        end = self.text.find("\n", self.caret)
        return start, (len(self.text) if end < 0 else end)

    def _key(self, mods, key):
        shift = "shift" in mods
        ctrl = "ctrl" in mods
        sel = self.selection()
        if shift and self.anchor is None:
            self.anchor = self.caret
        if ctrl and key == "a":
            self.anchor, self.caret = 0, len(self.text)
        elif ctrl and key in "biu":
            self.formatted.append((key, self.selected_text()))
        elif ctrl and key == "c":
            self.clipboard = self.selected_text()
        elif ctrl and key == "v":
            self.write(self.clipboard)
        elif key in ("left", "right"):
            step = -1 if key == "left" else 1
            if sel and not shift:
                self.caret, self.anchor = (sel[0] if key == "left" else sel[1]), None
            else:
                self.caret = min(len(self.text), max(0, self.caret + step))
                if not shift:
                    self.anchor = None
        elif key in ("home", "end"):
            s, e = self._line_bounds()
            self.caret = s if key == "home" else e
            if not shift:
                self.anchor = None
        elif key == "down" and shift:
            nl = self.text.find("\n", self.caret)
            self.caret = len(self.text) if nl < 0 else nl + 1
        elif key == "backspace" and set(mods) <= {"ctrl"}:
            if sel:
                self.write("")
            elif ctrl:
                i = self.caret
                while i > 0 and self.text[i - 1].isspace():
                    i -= 1
                while i > 0 and not self.text[i - 1].isspace():
                    i -= 1
                self.text, self.caret = self.text[:i] + self.text[self.caret:], i
            elif self.caret > 0:
                self.text = self.text[:self.caret - 1] + self.text[self.caret:]
                self.caret -= 1
        elif key == "delete" and not mods:
            if sel:
                self.write("")
            else:
                self.text = self.text[:self.caret] + self.text[self.caret + 1:]
        elif key in ("enter", "tab", "space") and not mods:
            self.write({"enter": "\n", "tab": "\t", "space": " "}[key])
        else:
            self.pressed.append(("+".join(mods + (key,))))
            if not shift:
                self.anchor = None


class FakeSystem:
    def __init__(self):
        self.urls, self.apps = [], []

    def open_url(self, url):
        self.urls.append(url)

    def launch_app(self, name):
        self.apps.append(name)
        return True


@pytest.fixture
def box():
    return TextBox()


@pytest.fixture
def ed(box):
    ui = []
    e = Editor(box, commands=True, spoken_punct=False, on_ui=ui.append, system=FakeSystem(), mac=False)
    e.ui_events = ui
    return e


def say(editor, *phrases):
    out = None
    for p in phrases:
        out = editor.handle(p)
    return out
