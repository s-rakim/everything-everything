"""Sends text to whichever window currently has keyboard focus."""

import sys
import time


class Writer:
    def __init__(self, method="paste"):
        from pynput.keyboard import Controller, Key

        self.kb = Controller()
        self.Key = Key
        self.method = method
        self.paste_mod = Key.cmd if sys.platform == "darwin" else Key.ctrl

    def write(self, text):
        if self.method == "paste":
            try:
                self._paste(text)
                return
            except Exception as exc:  # clipboard tool missing, etc.
                print(f"[paste failed: {exc}; typing instead]")
        self.kb.type(text)

    def _paste(self, text):
        import pyperclip

        try:
            saved = pyperclip.paste()
        except Exception:
            saved = None
        pyperclip.copy(text)
        time.sleep(0.03)
        with self.kb.pressed(self.paste_mod):
            self.kb.tap("v")
        time.sleep(0.25)  # let the app read the clipboard before we put it back
        if saved is not None:
            pyperclip.copy(saved)

    def press(self, name):
        self.kb.tap(getattr(self.Key, name))

    def backspace(self, n):
        for _ in range(n):
            self.kb.tap(self.Key.backspace)
