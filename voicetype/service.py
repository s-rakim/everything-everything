"""The speech engine behind the VoiceType desktop app.

VoiceType.exe (the Rust app that draws the bar and the windows) starts
`voicetype --engine` and talks to it one JSON object per line:

    app -> engine   {"id": 7, "cmd": "pause"}
    engine -> app   {"id": 7, "ok": true, "result": null}
    engine -> app   {"event": "state", "state": "paused", "busy": false, "detail": ""}

Commands: start, pause, resume, stop, toggle, status, get_settings, set_settings,
get_dictionary, set_dictionary, help, own_windows, models, download_model,
delete_model, quit.
Events: hello, state, level, text, ui, settings, models.

state is one of loading, idle, listening, paused, error. busy is true while
phrases you've finished saying are still being written.
"""

import io
import json
import os
import re
import sys
import threading
import types

from . import __version__, config, models
from .cli import DEFAULT_HOTKEY, Dictation, input_devices, log, log_error, make_engine, make_hotkey_listener

LANGUAGES = [
    ("English", "en"), ("Detect automatically", "auto"), ("Arabic", "ar"), ("Chinese", "zh"),
    ("Dutch", "nl"), ("French", "fr"), ("German", "de"), ("Hindi", "hi"), ("Indonesian", "id"),
    ("Italian", "it"), ("Japanese", "ja"), ("Korean", "ko"), ("Polish", "pl"), ("Portuguese", "pt"),
    ("Russian", "ru"), ("Spanish", "es"), ("Swahili", "sw"), ("Turkish", "tr"), ("Ukrainian", "uk"),
]
ACCURACY = [
    ("Fast · 75 MB · fine for quick messages", "tiny"),
    ("Balanced · 145 MB · good on older laptops", "base"),
    ("Accurate · 480 MB · recommended", "small"),
    ("Best · 1.5 GB · needs a strong PC", "medium"),
]
HOTKEY_NAMES = {"ctrl", "alt", "shift", "cmd", "space", "tab", "insert", "home", "end", "page_up", "page_down",
                "pause", "scroll_lock", "menu", "enter", "esc", "backspace", "delete", "up", "down", "left",
                "right", "caps_lock", "num_lock", "print_screen"} | {f"f{i}" for i in range(1, 25)}
MODIFIERS = {"ctrl", "alt", "shift", "cmd"}


class UserError(Exception):
    """A request that can't be done, explained in words the bar can show as is."""


def pretty_hotkey(hotkey):
    mac = sys.platform == "darwin"
    names = {"ctrl": "Ctrl", "alt": "Option" if mac else "Alt", "shift": "Shift",
             "cmd": "Cmd" if mac else "Win", "space": "Space", "page_up": "Page Up",
             "page_down": "Page Down", "scroll_lock": "Scroll Lock"}
    parts = hotkey.replace("<", "").replace(">", "").split("+")
    return "+".join(names.get(p, p.upper() if len(p) <= 3 else p.title()) for p in parts)


def check_hotkey(hotkey):
    """A shortcut in pynput's format that won't go off while you're typing normally."""
    parts = hotkey.split("+") if isinstance(hotkey, str) else []
    keys = []
    for part in parts:
        m = re.fullmatch(r"<(\w+)>", part)
        if m and m.group(1) in HOTKEY_NAMES:
            keys.append(m.group(1))
        elif len(part) == 1 and part.isalnum():
            keys.append(part.lower())
        else:
            raise UserError("That shortcut isn't one VoiceType understands.")
    mods = [k for k in keys if k in MODIFIERS]
    rest = [k for k in keys if k not in MODIFIERS]
    if len(rest) != 1 or len(set(mods)) != len(mods):
        raise UserError("Use one key together with Ctrl, Alt or Shift, or an F-key on its own.")
    if not mods and not re.fullmatch(r"f\d+|pause|scroll_lock|insert", rest[0]):
        raise UserError("A shortcut without Ctrl, Alt or Shift would go off while you type. Add one.")
    return hotkey


def ui_choices(args):
    """Model name -> the Language and Accuracy the settings window shows."""
    english = args.model.endswith(".en")
    return ("en" if english else (args.language or "auto")), args.model.removesuffix(".en")


def model_for(language, accuracy):
    if language == "en" and accuracy not in ("large-v3", "large-v2", "turbo"):
        return f"{accuracy}.en", None
    return accuracy, (None if language == "auto" else language)


class Service:
    def __init__(self, args, out, make_writer=None):
        self.args = args
        self._out = out
        self._write_lock = threading.Lock()
        self._boot_lock = threading.Lock()
        self.make_writer = make_writer or _default_writer
        self.engine = None
        self.app = None
        self.listener = None
        self.state = {"state": "loading", "busy": False, "detail": ""}
        self.mode = "none"
        self.mic_error = None
        self.own_windows = ()
        self.stand_in_note = ""
        self.downloading = None  # {"name": ..., "progress": ...} while a model is being fetched

    # --- talking to the app ---------------------------------------------------
    def _send(self, obj):
        line = json.dumps(obj, ensure_ascii=True, separators=(",", ":"))
        with self._write_lock:
            try:
                self._out.write(line + "\n")
                self._out.flush()
            except (OSError, ValueError):
                pass  # the app has gone; stdin closing will end this process too

    def emit(self, event, **data):
        self._send({"event": event, **data})

    def set_state(self, state, busy=False, detail=""):
        self.state = {"state": state, "busy": busy, "detail": detail}
        self.emit("state", **self.state)

    def _on_state(self, session, busy):
        if session == "listening":
            self.mic_error = None
        if session == "idle" and self.mic_error:
            self.set_state("error", busy, self.mic_error)
        else:
            self.set_state(session, busy)

    def _on_error(self, message):
        self.mic_error = message

    def _on_ui(self, name):
        if name.startswith("mode:"):
            self.mode = name.split(":", 1)[1]
        self.emit("ui", name=name)

    # --- engine lifecycle -------------------------------------------------------
    def boot(self):
        threading.Thread(target=self._boot, name="boot", daemon=True).start()

    def _boot(self):
        with self._boot_lock:
            self._teardown()
            self.set_state("loading")
            a = self.args
            try:
                e = self.engine
                same_model = e is not None and getattr(e, "model", None) is not None and \
                    (e.model_name, e.device, e.compute_type) == (a.model, a.device, a.compute_type)
                if same_model:
                    e.language = "en" if (a.language is None and a.model.endswith(".en")) else a.language
                    e.prompt = a.prompt
                else:
                    e = self._load_engine(a)
                    self.engine = e
                log(f"[engine] model {e.model_name} on {e.active_device}, {e.compute_type}")
                app = Dictation(a, e, self.make_writer(a), on_state=self._on_state,
                                on_level=lambda x: self.emit("level", value=round(x, 3)),
                                on_text=lambda kind, text: self.emit("text", kind=kind, text=text),
                                on_error=self._on_error, on_ui=self._on_ui)
                app.own_windows = self.own_windows
                self.app = app
                if not os.environ.get("VOICETYPE_NO_HOTKEY"):
                    self.listener = make_hotkey_listener(app, a.hotkey, a.mode)
                    self.listener.start()
                self.mode = "none"
                self.set_state("idle")
                self.emit("settings", **self.settings())
                if self.stand_in_note:
                    self.emit("text", kind="warn", text=self.stand_in_note)
            except Exception as exc:
                log_error("startup", exc)
                self.set_state("error", detail=" ".join(str(exc).split())[:300] or type(exc).__name__)

    def _load_engine(self, a):
        """Load the model you picked. If it isn't here and can't be downloaded, use the closest
        downloaded model that can hear your language, and say so, rather than not working at all."""
        status = lambda m: self.set_state("loading", detail=m)  # noqa: E731
        self.stand_in_note = ""
        e = make_engine(a)
        try:
            e.load(on_status=status)
            return e
        except models.DownloadFailed:
            language = a.language or ("en" if a.model.endswith(".en") else None)
            alt = models.stand_in(a.model, language, a.models_dir)
            if not alt:
                raise
            log(f"[engine] {a.model} couldn't be downloaded, using {alt} instead")
            e = make_engine(types.SimpleNamespace(**{**vars(a), "model": alt, "language": language}))
            e.load(on_status=status)
            self.stand_in_note = (f"Using the {models.describe(alt)} model for now: the "
                                  f"{models.describe(a.model)} one isn't downloaded and there's no internet to get it.")
            return e

    def models(self, language=None, accuracy=None):
        """What's downloaded, what's in use, and whether the model for a choice in Settings is here."""
        a = self.args
        have = models.downloaded(a.models_dir)
        active = getattr(self.engine, "model_name", None) if self.engine and self.engine.model else None
        for m in have:
            m["active"] = m["name"] == active
        cur_language, cur_accuracy = ui_choices(a)
        name, _ = model_for(language or cur_language, accuracy or cur_accuracy)
        return {
            "models": have,
            "active": active,
            "wanted": {"name": name, "label": models.describe(name), "mb": models.model_mb(name),
                       "downloaded": any(m["name"] == name for m in have)},
            "downloading": self.downloading,
        }

    def download_model(self, name):
        if name not in models.KNOWN:
            raise UserError("VoiceType doesn't know that model.")
        if self.downloading:
            raise UserError("Another model is downloading. Wait for it to finish.")
        self.downloading = {"name": name, "progress": ""}

        def run():
            def progress(text):
                self.downloading = {"name": name, "progress": text}
                self.emit("models", downloading=self.downloading)

            try:
                self.emit("models", downloading=self.downloading)
                models.download(name, self.args.models_dir, on_progress=progress)
                log(f"[engine] downloaded {name}")
                self.downloading = None
                self.emit("models", done=name)
                if self.stand_in_note and name == self.args.model:
                    self.boot()  # the model you picked is here now: switch to it
            except Exception as exc:
                log_error(f"download {name}", exc)
                self.downloading = None
                self.emit("models", failed=name,
                          error="Couldn't download it. Check your internet and try again.")

        threading.Thread(target=run, name="download", daemon=True).start()
        return None

    def delete_model(self, name):
        active = getattr(self.engine, "model_name", None) if self.engine else None
        if name == active:
            raise UserError("That model is in use. Pick another language or accuracy first.")
        if self.downloading and self.downloading["name"] == name:
            raise UserError("That model is still downloading.")
        try:
            models.delete(name, self.args.models_dir)
        except FileNotFoundError:
            raise UserError("That model came with the app and can't be deleted here.") from None
        log(f"[engine] deleted {name}")
        return self.models()

    def _teardown(self):
        if self.listener:
            try:
                self.listener.stop()
            except Exception as exc:
                log_error("hotkey stop", exc)
            self.listener = None
        if self.app:
            self.app.close()
            self.app = None

    def shutdown(self):
        with self._boot_lock:
            self._teardown()

    # --- requests -----------------------------------------------------------------
    def handle(self, msg):
        """Run one request. Returns False once the app has asked us to quit."""
        cmd, rid = msg.get("cmd"), msg.get("id")
        try:
            result = self._dispatch(cmd, msg)
            reply = {"ok": True, "result": result}
        except UserError as exc:
            reply = {"ok": False, "error": str(exc)}
        except Exception as exc:
            log_error(f"command {cmd}", exc)
            reply = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
        if rid is not None:
            self._send({"id": rid, **reply})
        return cmd != "quit"

    def _dispatch(self, cmd, msg):
        if cmd in ("start", "pause", "resume", "stop", "toggle"):
            if self.app is None:
                if cmd in ("start", "resume", "toggle") and self.state["state"] == "error":
                    self.boot()  # the model or the shortcut failed to load: have another go
                    return "retrying"
                raise UserError("VoiceType is still getting ready.")
            if cmd != "pause" and cmd != "stop":
                self.mic_error = None
            self.app.request(cmd)
            return None
        if cmd == "status":
            return dict(self.state, mode=self.mode)
        if cmd == "get_settings":
            return self.settings()
        if cmd == "set_settings":
            return self.apply(msg.get("values") or {})
        if cmd == "get_dictionary":
            return self.dictionary()
        if cmd == "set_dictionary":
            from .dictionary import shared

            d = shared()
            d.set([str(w) for w in msg.get("words") or []],
                  [(str(h), str(t)) for h, t in msg.get("swaps") or []])
            d.save()
            return self.dictionary()
        if cmd == "help":
            from .commands import HELP

            return [[group, [list(row) for row in rows]] for group, rows in HELP]
        if cmd == "own_windows":
            self.own_windows = tuple(tuple(float(v) for v in r[:4]) for r in msg.get("rects") or [] if len(r) >= 4)
            if self.app:
                self.app.own_windows = self.own_windows
            return None
        if cmd == "models":
            return self.models(msg.get("language"), msg.get("accuracy"))
        if cmd == "download_model":
            return self.download_model(str(msg.get("name") or ""))
        if cmd == "delete_model":
            return self.delete_model(str(msg.get("name") or ""))
        if cmd == "quit":
            return None
        raise UserError(f"Unknown command: {cmd}")

    def dictionary(self):
        from .dictionary import shared

        d = shared()
        return {"words": list(d.words), "swaps": [list(s) for s in d.swaps]}

    def settings(self):
        a = self.args
        language, accuracy = ui_choices(a)
        sizes = [size for _, size in ACCURACY]
        options = ACCURACY + ([(f"Custom: {a.model}", accuracy)] if accuracy not in sizes else [])
        return {
            "values": {
                "input_device": a.input_device, "hotkey": a.hotkey, "mode": a.mode,
                "language": language, "accuracy": accuracy, "insert": a.insert,
                "beep": not a.no_beep, "spoken_punctuation": a.spoken_punctuation,
                "live_preview": bool(getattr(a, "live_preview", True)),
            },
            "hotkey_label": pretty_hotkey(a.hotkey),
            "default_hotkey": DEFAULT_HOTKEY,
            "devices": [name for _, name in input_devices()],
            "languages": [list(x) for x in LANGUAGES],
            "accuracy": [list(x) for x in options],
            "model": a.model,
            "version": __version__,
            "log_path": str(config.HOME / "voicetype.log"),
        }

    def apply(self, values):
        a = self.args
        new = {}
        if "hotkey" in values:
            new["hotkey"] = check_hotkey(values["hotkey"])
        if "mode" in values:
            if values["mode"] not in ("toggle", "hold"):
                raise UserError("The shortcut can toggle or be held.")
            new["mode"] = values["mode"]
        if "language" in values or "accuracy" in values:
            language, accuracy = ui_choices(a)
            new["model"], new["language"] = model_for(values.get("language", language),
                                                      values.get("accuracy", accuracy))
        if "input_device" in values:
            new["input_device"] = values["input_device"] or None
        if "insert" in values:
            if values["insert"] not in ("paste", "type"):
                raise UserError("Text goes in by pasting or typing.")
            new["insert"] = values["insert"]
        if "beep" in values:
            new["no_beep"] = not values["beep"]
        for key in ("spoken_punctuation", "live_preview"):
            if key in values:
                new[key] = bool(values[key])
        for key, value in new.items():
            setattr(a, key, value)
        config.save_args(a)
        log(f"[engine] settings changed: {sorted(new)}")
        self.boot()
        return self.settings()


def _default_writer(args):
    if os.environ.get("VOICETYPE_DRY_TYPING"):
        from .output import DryWriter

        return DryWriter()
    from .output import Writer

    return Writer(args.insert)


def run_service(args, stdin=None, stdout=None):
    """Serve the app until it says quit or closes our stdin."""
    if stdout is None:
        if sys.stdout is None or sys.stdin is None:
            sys.exit("voicetype --engine needs to be started by the VoiceType app.")
        stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace", newline="\n",
                                  line_buffering=True)
        stdin = io.TextIOWrapper(sys.stdin.buffer, encoding="utf-8", errors="replace")
        sys.stdout = sys.stderr  # a stray print() goes to the log instead of corrupting the conversation
    import platform

    log(f"==== VoiceType engine {__version__} on {platform.platform()}, Python {platform.python_version()} ====")
    svc = Service(args, stdout)
    svc.emit("hello", version=__version__, pid=os.getpid())
    svc.boot()
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
            if not isinstance(msg, dict):
                raise ValueError("not an object")
        except ValueError:
            log(f"[engine] ignoring a line that isn't a request: {line[:80]!r}")
            continue
        if not svc.handle(msg):
            break
    svc.shutdown()
    try:
        stdout.flush()
    except (OSError, ValueError):
        pass
    return svc
