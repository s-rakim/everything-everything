r"""Checks the installed Windows app the way a person would use it. CI runs this on a
real Windows desktop after installing VoiceType.

It opens Notepad, starts VoiceType with a recording standing in for the microphone,
and clicks Start, Pause, Resume and Stop on the floating bar with the real mouse.
It passes when:
  - the sentence lands in Notepad after Start, and again after Resume
  - Notepad keeps the keyboard focus through every click on the bar
Screenshots go to the output folder either way.

    pip install uiautomation pillow
    python packaging/windows_e2e.py --app "%LOCALAPPDATA%\Programs\VoiceType" --models DIR --out DIR
"""

import argparse
import ctypes
import json
import os
import subprocess
import sys
import tempfile
import time
from ctypes import wintypes
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RECORDING = ROOT / "voicetype" / "assets" / "selftest.wav"  # "This is a quick test of the speech engine."
WORD = "quick"
EDIT_CLASSES = {"Edit", "RichEditD2DPT", "RICHEDIT50W"}

user32 = ctypes.WinDLL("user32", use_last_error=True)
try:
    user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))  # per-monitor v2: real pixels everywhere
except (AttributeError, OSError):
    pass

import uiautomation as auto  # noqa: E402  (after the DPI call, so its rectangles are real pixels too)
from PIL import ImageGrab  # noqa: E402

EnumProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
user32.EnumWindows.argtypes = [EnumProc, wintypes.LPARAM]
user32.EnumChildWindows.argtypes = [wintypes.HWND, EnumProc, wintypes.LPARAM]
user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
user32.GetAncestor.restype = wintypes.HWND
user32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.SendMessageW.restype = ctypes.c_ssize_t
user32.MoveWindow.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.BOOL]

WM_GETTEXT, WM_GETTEXTLENGTH = 0x000D, 0x000E
MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP = 0x0002, 0x0004
GA_ROOT = 2

OUT = Path("e2e")
results = []


class Failed(Exception):
    pass


# --- plain Win32 ---------------------------------------------------------------------

def windows(parent=None):
    found = []
    cb = EnumProc(lambda h, _: found.append(h) or True)
    if parent:
        user32.EnumChildWindows(parent, cb, 0)
    else:
        user32.EnumWindows(cb, 0)
    return found


def class_name(h):
    buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(h, buf, 256)
    return buf.value


def title(h):
    buf = ctypes.create_unicode_buffer(512)
    user32.GetWindowTextW(h, buf, 512)
    return buf.value


def pid_of(h):
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(h, ctypes.byref(pid))
    return pid.value


def rect(h):
    r = wintypes.RECT()
    user32.GetWindowRect(h, ctypes.byref(r))
    return r.left, r.top, r.right, r.bottom


def text_of(h):
    n = user32.SendMessageW(h, WM_GETTEXTLENGTH, 0, 0)
    buf = ctypes.create_unicode_buffer(n + 1)
    user32.SendMessageW(h, WM_GETTEXT, n + 1, ctypes.addressof(buf))
    return buf.value


def foreground():
    fg = user32.GetForegroundWindow()
    return user32.GetAncestor(fg, GA_ROOT) if fg else None


def click(x, y):
    """A real left click: the cursor moves there and the button goes down and up."""
    user32.SetCursorPos(int(x), int(y))
    time.sleep(0.2)
    user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
    time.sleep(0.06)
    user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)


def wait(fn, timeout, what):
    end = time.time() + timeout
    while True:
        value = fn()
        if value:
            return value
        if time.time() > end:
            raise Failed(f"Gave up waiting for {what} after {timeout} s")
        time.sleep(0.25)


def shot(name, around=None):
    img = ImageGrab.grab(all_screens=True)
    img.save(OUT / f"{name}.png")
    if around:
        left, top, right, bottom = around
        pad = 24
        img.crop((max(left - pad, 0), max(top - pad, 0), right + pad, bottom + pad)).save(OUT / f"{name}-close.png")


def check(name, ok, detail=""):
    results.append({"check": name, "ok": bool(ok), "detail": detail})
    print(f"  [{'ok' if ok else 'FAIL'}] {name}{': ' + detail if detail else ''}", flush=True)
    if not ok:
        raise Failed(f"{name}: {detail}")


# --- the two apps --------------------------------------------------------------------

class Notepad:
    def __init__(self):
        before = set(windows())
        subprocess.Popen(["notepad.exe"])
        self.hwnd = wait(lambda: next((h for h in windows() if h not in before and class_name(h) == "Notepad"
                                       and user32.IsWindowVisible(h)), None), 30, "Notepad to open")
        self.edit = wait(lambda: next((c for c in windows(self.hwnd) if class_name(c) in EDIT_CLASSES), None),
                         15, "Notepad's text box")
        # below the bar, which sits at the top middle of the screen
        user32.ShowWindow(self.hwnd, 9)  # SW_RESTORE
        user32.MoveWindow(self.hwnd, 40, 250, 760, 420, True)
        time.sleep(0.5)

    def click_in(self):
        left, top, _, _ = rect(self.edit)
        click(left + 80, top + 40)
        time.sleep(0.4)

    def text(self):
        return text_of(self.edit)

    def has_focus(self):
        return foreground() == self.hwnd


class VoiceType:
    def __init__(self, app, models, home):
        config = home / "config.json"
        config.write_text(json.dumps({"model": "tiny.en"}), encoding="utf-8")
        env = dict(os.environ, VOICETYPE_CONFIG=str(config), VOICETYPE_MODELS_DIR=str(models),
                   VOICETYPE_FAKE_MIC=str(RECORDING))
        self.proc = subprocess.Popen([str(app / "VoiceType.exe")], env=env)
        self.bar = wait(lambda: next((h for h in windows() if pid_of(h) == self.proc.pid and title(h) == "VoiceType"
                                      and user32.IsWindowVisible(h)), None), 60, "the VoiceType bar")
        self.root = auto.ControlFromHandle(self.bar)

    def button(self, name, timeout=30):
        """The bar's button with this label, once it's there and clickable."""
        def find():
            b = self.root.ButtonControl(searchDepth=30, Name=name)
            return b if b.Exists(0, 0) and b.IsEnabled else None
        return wait(find, timeout, f"the bar's {name} button")

    def press(self, name):
        r = self.button(name).BoundingRectangle
        click((r.left + r.right) / 2, (r.top + r.bottom) / 2)

    def rect(self):
        return rect(self.bar)

    def close(self):
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(self.proc.pid)], capture_output=True)
        subprocess.run(["taskkill", "/F", "/IM", "voicetype-engine.exe"], capture_output=True)


def dump_tree(control, out, depth=0):
    if depth > 30:
        return
    for child in control.GetChildren():
        out.append(f"{'  ' * depth}{child.ControlTypeName} {child.Name!r} enabled={child.IsEnabled}")
        dump_tree(child, out, depth + 1)


# --- the run -------------------------------------------------------------------------

def main():
    global OUT
    ap = argparse.ArgumentParser()
    ap.add_argument("--app", required=True, help="the installed VoiceType folder")
    ap.add_argument("--models", required=True, help="folder holding the tiny.en speech model")
    ap.add_argument("--out", default="e2e")
    a = ap.parse_args()
    OUT = Path(a.out)
    OUT.mkdir(parents=True, exist_ok=True)
    app = Path(os.path.expandvars(a.app))
    home = Path(tempfile.mkdtemp(prefix="vt-e2e-"))
    log = Path.home() / ".voicetype" / "voicetype.log"

    notepad = vt = None
    ok = False
    try:
        print("Opening Notepad", flush=True)
        notepad = Notepad()
        print("Starting VoiceType", flush=True)
        vt = VoiceType(app, a.models, home)
        vt.button("Start", timeout=180)  # enabled once the speech model has loaded
        shot("0-ready", vt.rect())

        notepad.click_in()
        check("Notepad has the keyboard focus before we start", notepad.has_focus(),
              f"foreground is {title(foreground() or 0)!r}")

        vt.press("Start")
        vt.button("Pause")
        check("Clicking Start leaves the focus in Notepad", notepad.has_focus(),
              f"foreground is {title(foreground() or 0)!r}")
        wait(lambda: notepad.text().lower().count(WORD) >= 1, 90, "the first sentence in Notepad")
        check("The words land in Notepad", True, repr(notepad.text()))
        shot("1-listening", vt.rect())

        vt.press("Pause")
        vt.button("Resume")
        check("Clicking Pause leaves the focus in Notepad", notepad.has_focus())
        shot("2-paused", vt.rect())

        vt.press("Resume")
        vt.button("Pause")
        check("Clicking Resume leaves the focus in Notepad", notepad.has_focus())
        wait(lambda: notepad.text().lower().count(WORD) >= 2, 90, "the second sentence in Notepad")
        text = notepad.text()
        check("Resume carries on in the same place", text.lower().count(WORD) == 2, repr(text))
        shot("3-resumed", vt.rect())

        vt.press("Stop")
        vt.button("Start")
        check("Clicking Stop leaves the focus in Notepad", notepad.has_focus())

        vt.press("Settings")
        wait(lambda: any(title(h) == "VoiceType settings" and user32.IsWindowVisible(h) for h in windows()),
             30, "the settings window")
        time.sleep(2)
        shot("4-settings")
        ok = True
    except Exception as exc:  # report it, keep the evidence, then fail
        print(f"\nFAILED: {type(exc).__name__}: {exc}", flush=True)
        try:
            shot("failed")
        except Exception:
            pass
        if vt:
            lines = []
            try:
                dump_tree(vt.root, lines)
            except Exception as err:
                lines.append(f"(couldn't read the bar: {err})")
            (OUT / "bar-tree.txt").write_text("\n".join(lines), encoding="utf-8")
            print("The bar, as Windows sees it:\n  " + "\n  ".join(lines[:80]))
        if notepad:
            print(f"Notepad holds: {notepad.text()!r}")
    finally:
        if vt:
            vt.close()
        if notepad:
            subprocess.run(["taskkill", "/F", "/PID", str(pid_of(notepad.hwnd))], capture_output=True)
        if log.exists():
            tail = log.read_text(encoding="utf-8", errors="replace").splitlines()[-60:]
            (OUT / "voicetype.log").write_text("\n".join(tail), encoding="utf-8")
            print("\nEnd of the VoiceType log:\n  " + "\n  ".join(tail))
        (OUT / "e2e.json").write_text(json.dumps({"ok": ok, "checks": results}, indent=2), encoding="utf-8")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
