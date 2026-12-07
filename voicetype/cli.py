import argparse
import queue
import sys
import threading
import time

import numpy as np

from . import __version__, config
from .audio import BLOCK, SAMPLE_RATE, Endpointer, beep
from .engine import DEFAULT_MODELS_DIR, Engine
from .editor import Editor

DEFAULT_HOTKEY = "<ctrl>+<alt>+<space>"


def parse_args(argv=None, use_config=True):
    p = argparse.ArgumentParser(
        prog="voicetype",
        description="Offline dictation into any app. Press the shortcut, talk, and the text appears where your cursor is.",
    )
    p.add_argument("--hotkey", default=DEFAULT_HOTKEY,
                   help="shortcut in pynput format, e.g. '<f9>' or '<ctrl>+<alt>+d' (default: %(default)s)")
    p.add_argument("--mode", choices=["toggle", "hold"], default="toggle",
                   help="toggle: press to start, press to stop. hold: dictate while the keys are held")
    p.add_argument("--model", default="small.en",
                   help="tiny.en, base.en, small.en, medium.en, or multilingual: tiny, base, small, medium, large-v3 (default: %(default)s)")
    p.add_argument("--language", help="language code for multilingual models, e.g. fr, es, de")
    p.add_argument("--device", default="auto", help="auto, cpu or cuda")
    p.add_argument("--compute-type", default="int8", help="int8 (CPU), float16 (GPU), ... (default: %(default)s)")
    p.add_argument("--insert", choices=["paste", "type"], default="paste",
                   help="paste works in Docs, Word, WhatsApp and handles accents; type simulates keystrokes")
    p.add_argument("--silence-ms", type=int, default=700, help="pause length that ends a phrase (default: %(default)s)")
    p.add_argument("--threshold", type=float, default=0.012, help="mic level counted as speech; raise it in noisy rooms")
    p.add_argument("--input-device", help="microphone index or name (see --list-devices)")
    p.add_argument("--prompt", help="words to bias spelling, e.g. names: 'Kowalski, Nguyen, Acme Corp'")
    p.add_argument("--spoken-punctuation", action="store_true",
                   help="treat saying 'comma', 'period', 'question mark' etc. as punctuation")
    p.add_argument("--no-commands", action="store_true",
                   help="turn off voice commands ('new line', 'scratch that', 'press enter', 'select that'...)")
    p.add_argument("--no-beep", action="store_true")
    p.add_argument("--no-ui", action="store_true", help="console only, no floating bar")
    p.add_argument("--offline", action="store_true", help="never touch the network (fails if the model is missing)")
    p.add_argument("--models-dir", default=str(DEFAULT_MODELS_DIR))
    p.add_argument("--download", action="store_true", help="download the model and exit")
    p.add_argument("--list-devices", action="store_true", help="list microphones and exit")
    p.add_argument("--version", action="version", version=f"VoiceType {__version__}")
    p.add_argument("--self-test", metavar="REPORT.json", help=argparse.SUPPRESS)
    if use_config:
        saved = config.load()
        p.set_defaults(**{k: saved[k] for k in config.ARG_KEYS if k in saved})
    return p.parse_args(argv)


def input_devices():
    """[(index, name)] of microphones, or [] if audio isn't available."""
    try:
        import sounddevice as sd

        return [(i, d["name"]) for i, d in enumerate(sd.query_devices()) if d["max_input_channels"] > 0]
    except Exception:
        return []


def resolve_device(value):
    """Saved mic name -> current index. Indices shift when devices are plugged in; names don't."""
    if value in (None, ""):
        return None
    if str(value).isdigit():
        return int(value)
    for index, name in input_devices():
        if name == value:
            return index
    for index, name in input_devices():
        if value.lower() in name.lower():
            return index
    return None


def _noop(*_):
    pass


class Dictation:
    """Mic -> phrase splitter -> Whisper -> editor -> focused window.

    on_state(state): "listening", "working" or "idle".
    on_level(x): mic level 0..1, about 20 times a second.
    on_text(kind, message): what happened with each phrase. kind is "text"
        (words went in), "cmd" (a command ran) or "warn" (it couldn't).
    on_error(message): the mic couldn't be opened, etc.
    on_ui(name): a voice command wants the UI ("settings", "help", "mode:caps"...).
    """

    def __init__(self, args, engine, writer, on_state=None, on_level=None, on_text=None,
                 on_error=None, on_ui=None):
        self.args = args
        self.engine = engine
        self.writer = writer
        self.on_state = on_state or _noop
        self.on_level = on_level or _noop
        self.on_text = on_text or _noop
        self.on_error = on_error or _noop
        self.on_ui = on_ui or _noop
        self.editor = Editor(writer, commands=not args.no_commands,
                             spoken_punct=args.spoken_punctuation, on_ui=self._ui)
        self.endpointer = self._new_endpointer()
        self.jobs = queue.Queue()
        self.controls = queue.Queue()
        self.stream = None
        # Cleared while the shortcut or a modifier is physically held, so a paste
        # never turns into Ctrl+Alt+V (Paste Special in Word).
        self.keys_free = threading.Event()
        self.keys_free.set()
        self._last_level = 0.0
        threading.Thread(target=self._worker, daemon=True).start()
        threading.Thread(target=self._control_loop, daemon=True).start()

    def _ui(self, name):
        if name == "stop":
            self.request("stop")
        else:
            self.on_ui(name)

    def context_lost(self):
        """You clicked or typed: forget what we know about the text around the cursor."""
        self.editor.reset()

    def _new_endpointer(self):
        return Endpointer(silence_ms=self.args.silence_ms, threshold=self.args.threshold)

    @property
    def active(self):
        return self.stream is not None

    # Called from hotkey/UI threads. Actions run one at a time, in order.
    def request(self, action):
        self.controls.put(action)

    def _control_loop(self):
        while True:
            action = self.controls.get()
            if action is None:
                return
            try:
                if action == "toggle":
                    action = "stop" if self.active else "start"
                getattr(self, action)()
            except Exception as exc:
                self.stream = None
                self.on_error(friendly_mic_error(exc))

    def start(self):
        import sounddevice as sd

        if self.stream:
            return
        if not self.args.no_beep:
            beep(880)
        self.editor.reset()
        self.endpointer = self._new_endpointer()
        stream = sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32", blocksize=BLOCK,
                                device=resolve_device(self.args.input_device), callback=self._on_audio)
        stream.start()
        self.stream = stream
        self.on_state("listening")

    def stop(self):
        if not self.stream:
            return
        stream, self.stream = self.stream, None
        stream.stop()
        stream.close()
        tail = self.endpointer.flush()
        if tail is not None:
            self.jobs.put(tail)
        self.on_level(0.0)
        if not self.args.no_beep:
            beep(520)
        self.on_state("working" if tail is not None or not self.jobs.empty() else "idle")

    def close(self):
        self.request("stop")
        self.controls.put(None)
        self.jobs.put(None)

    def _on_audio(self, indata, frames, time_info, status):
        mono = indata[:, 0]
        now = time.monotonic()
        if now - self._last_level > 0.05:
            self._last_level = now
            rms = float(np.sqrt(np.mean(mono * mono)))
            self.on_level(min(1.0, rms * 12))
        for utterance in self.endpointer.feed(mono):
            self.jobs.put(utterance)

    def _worker(self):
        while True:
            audio = self.jobs.get()
            if audio is None:
                return
            self.on_state("working")
            try:
                self.handle_text(self.engine.transcribe(audio))
            except Exception as exc:
                print(f"[error] {exc}", file=sys.stderr)
            if self.jobs.empty():
                self.on_state("listening" if self.active else "idle")

    def handle_text(self, raw):
        if not raw.strip():
            return None
        self.keys_free.wait(timeout=10)
        feedback = self.editor.handle(raw)
        if feedback:
            self.on_text(*feedback)
        return feedback


def friendly_mic_error(exc):
    msg = str(exc)
    low = msg.lower()
    if "invalid" in low or "no default" in low or "device" in low:
        return "No microphone found. Plug one in or pick it in Settings."
    if "permission" in low or "denied" in low or "unanticipated host error" in low:
        return "Microphone blocked. Allow mic access for Python in your system privacy settings."
    return f"Microphone problem: {msg}"


class Listeners:
    """The global shortcut, plus noticing when you click or type yourself."""

    def __init__(self, app, hotkey, mode):
        from pynput import keyboard, mouse

        combo = set(keyboard.HotKey.parse(hotkey))
        modifiers = {keyboard.Key.ctrl, keyboard.Key.alt, keyboard.Key.shift, keyboard.Key.cmd}
        blocking = combo | modifiers
        held = set()
        fired = [False]
        ours = getattr(app.writer, "injecting", lambda: False)

        def refresh_gate():
            if held & blocking:
                app.keys_free.clear()
            else:
                app.keys_free.set()

        def on_press(key):
            k = self.kb.canonical(key)
            held.add(k)
            refresh_gate()
            if ours():
                return  # a key VoiceType itself is pressing
            if combo <= held:
                if not fired[0]:
                    fired[0] = True
                    app.request("toggle" if mode == "toggle" else "start")
            elif k not in blocking:
                app.context_lost()  # you're typing yourself

        def on_release(key):
            held.discard(self.kb.canonical(key))
            if not combo <= held and fired[0]:
                fired[0] = False
                if mode == "hold":
                    app.request("stop")
            refresh_gate()

        def on_click(x, y, button, pressed):
            if pressed:
                app.context_lost()

        self.kb = keyboard.Listener(on_press=on_press, on_release=on_release)
        self.mouse = mouse.Listener(on_click=on_click)

    def start(self):
        self.kb.start()
        self.mouse.start()

    def stop(self):
        self.kb.stop()
        self.mouse.stop()

    def join(self):
        self.kb.join()


def make_hotkey_listener(app, hotkey, mode):
    return Listeners(app, hotkey, mode)


def make_engine(args):
    return Engine(model=args.model, device=args.device, compute_type=args.compute_type,
                  language=args.language, models_dir=args.models_dir,
                  offline=args.offline, prompt=args.prompt)


def run_console(args, engine):
    from .output import Writer

    labels = {"listening": "● listening", "working": "… transcribing", "idle": "○ stopped"}
    marks = {"text": "  +", "cmd": "  ›", "warn": "  !"}
    app = Dictation(args, engine, Writer(args.insert),
                    on_state=lambda s: print(labels[s]),
                    on_text=lambda kind, msg: print(marks.get(kind, " "), msg.replace("\n", "⏎")),
                    on_error=lambda m: print("[!]", m),
                    on_ui=lambda name: print("  ›", name))
    verb = "Press" if args.mode == "toggle" else "Hold"
    print(f"Ready. {verb} {args.hotkey} to dictate. Ctrl+C here to quit.")
    print("Try: 'new paragraph', 'scratch that', 'select that', 'bold that', 'press enter'")
    listener = make_hotkey_listener(app, args.hotkey, args.mode)
    listener.start()
    try:
        listener.join()
    except KeyboardInterrupt:
        pass
    app.close()


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")  # old Windows consoles choke on ● and ⏎
        except (AttributeError, ValueError):
            pass
    args = parse_args(argv)
    if args.self_test:
        from .selftest import run

        sys.exit(run(args.self_test, args))
    if args.list_devices:
        for index, name in input_devices():
            print(f"{index:3}  {name}")
        return

    engine = make_engine(args)

    if args.download or args.no_ui:
        print(f"Loading model '{args.model}'...")
        try:
            engine.load()
        except RuntimeError as exc:
            sys.exit(str(exc))
        if args.download:
            print("Model is ready. You can now dictate with no internet.")
            return
        return run_console(args, engine)

    from .overlay import run_overlay

    return run_overlay(args, engine)
