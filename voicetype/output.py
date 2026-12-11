"""Sends text and keys to whichever window has keyboard focus, and opens apps/sites."""

import contextlib
import shlex
import shutil
import subprocess
import sys
import time
import webbrowser

MAC = sys.platform == "darwin"
WIN = sys.platform == "win32"


class Writer:
    def __init__(self, method="paste"):
        from pynput.keyboard import Controller, Key

        self.kb = Controller()
        self.Key = Key
        self.method = method
        self.primary = "cmd" if MAC else "ctrl"
        self._quiet_until = 0.0

    # The keyboard listener sees our own key presses too. While this is true it
    # knows they're ours and doesn't treat them as you typing.
    def injecting(self):
        return time.monotonic() < self._quiet_until

    @contextlib.contextmanager
    def _busy(self):
        self._quiet_until = float("inf")
        try:
            yield
        finally:
            self._quiet_until = time.monotonic() + 0.4

    def _key(self, name):
        if len(name) == 1:
            return name
        return getattr(self.Key, {"escape": "esc", "pageup": "page_up", "pagedown": "page_down"}.get(name, name))

    def _mod(self, name):
        return {"ctrl": self.Key.ctrl, "shift": self.Key.shift, "alt": self.Key.alt, "cmd": self.Key.cmd}[name]

    def write(self, text):
        with self._busy():
            if self.method == "paste":
                try:
                    self._paste(text)
                    return
                except Exception as exc:  # no clipboard tool, etc.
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
        with self.kb.pressed(self._mod(self.primary)):
            self.kb.tap("v")
        time.sleep(0.25)  # let the app read the clipboard before we put it back
        if saved is not None:
            pyperclip.copy(saved)

    def tap(self, name, times=1):
        key = self._key(name)
        with self._busy():
            for i in range(times):
                self.kb.tap(key)
                if times > 1:
                    time.sleep(0.001)

    def combo(self, mods, key):
        mods = [self._mod(m) for m in mods]
        with self._busy():
            for m in mods:
                self.kb.press(m)
            try:
                self.kb.tap(self._key(key))
            finally:
                for m in reversed(mods):
                    self.kb.release(m)

    def select_left(self, n):
        with self._busy(), self.kb.pressed(self.Key.shift):
            for _ in range(n):
                self.kb.tap(self.Key.left)
                time.sleep(0.001)

    def copy_selection(self):
        """Text currently selected in the focused app, or None. Leaves your clipboard as it was."""
        try:
            import pyperclip

            saved = pyperclip.paste()
            marker = f"⁣voicetype-{time.monotonic()}"
            pyperclip.copy(marker)
        except Exception:
            return None
        self.combo((self.primary,), "c")
        picked = None
        for _ in range(12):
            time.sleep(0.04)
            current = pyperclip.paste()
            if current != marker:
                picked = current
                break
        pyperclip.copy(saved)
        return picked or None


class DryWriter:
    """Writes nowhere: logs what would have been typed. For self-tests on machines
    where typing into whatever has focus would be rude (VOICETYPE_DRY_TYPING=1)."""

    primary = "ctrl"

    def __init__(self):
        self.text = ""

    def injecting(self):
        return False

    def write(self, text):
        self.text += text
        print(f"[dry] write {text!r}", file=sys.stderr, flush=True)

    def tap(self, name, times=1):
        print(f"[dry] tap {name} x{times}", file=sys.stderr, flush=True)

    def combo(self, mods, key):
        print(f"[dry] combo {'+'.join(mods)}+{key}", file=sys.stderr, flush=True)

    def select_left(self, n):
        print(f"[dry] select left {n}", file=sys.stderr, flush=True)

    def copy_selection(self):
        return None


def open_url(url):
    webbrowser.open(url)


# name -> (Windows "start" target, macOS app name, Linux command, web fallback)
APPS = {
    "word": ("winword", "Microsoft Word", "libreoffice --writer", "https://www.office.com/launch/word"),
    "excel": ("excel", "Microsoft Excel", "libreoffice --calc", "https://www.office.com/launch/excel"),
    "powerpoint": ("powerpnt", "Microsoft PowerPoint", "libreoffice --impress",
                   "https://www.office.com/launch/powerpoint"),
    "outlook": ("outlook", "Microsoft Outlook", None, "https://outlook.live.com"),
    "notepad": ("notepad", "TextEdit", "gedit", None),
    "whatsapp": ("whatsapp:", "WhatsApp", None, "https://web.whatsapp.com"),
    "calculator": ("calc", "Calculator", "gnome-calculator", None),
    "teams": ("msteams:", "Microsoft Teams", None, "https://teams.microsoft.com"),
}


def launch_app(name):
    win, mac, linux, web = APPS.get(name, (None, None, None, None))
    try:
        if WIN and win:
            subprocess.run(["cmd", "/c", "start", "", win], check=True, capture_output=True,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), timeout=10)
            return True
        if MAC and mac:
            if subprocess.run(["open", "-a", mac], capture_output=True, timeout=10).returncode == 0:
                return True
        if not WIN and not MAC and linux and shutil.which(shlex.split(linux)[0]):
            subprocess.Popen(shlex.split(linux), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True
    except Exception:
        pass
    if web:
        open_url(web)
        return True
    return False
