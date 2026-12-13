import argparse
import math
import os
import queue
import sys
import threading
import time
import traceback

import numpy as np

from . import __version__, config
from .audio import BLOCK, SAMPLE_RATE, Endpointer, FakeMic, beep
from .engine import DEFAULT_MODELS_DIR, Engine
from .editor import Editor

DEFAULT_HOTKEY = "<ctrl>+<alt>+<space>"
OLD_DEFAULT_THRESHOLD = 0.012  # 0.2.0 saved this into everyone's config; it was too deaf for quiet mics


def log(msg):
    print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}", file=sys.stderr, flush=True)


def log_error(where, exc):
    log(f"[error] {where}: {type(exc).__name__}: {exc}\n{traceback.format_exc(limit=6)}")


def level_for(rms):
    """Mic loudness on a decibel scale for the meter: -55 dBFS reads empty, -15 dBFS full.
    A linear scale made quiet laptop mics look dead even when they worked."""
    if rms <= 1e-6:
        return 0.0
    return max(0.0, min(1.0, (20 * math.log10(rms) + 55) / 40))


def privacy_hint():
    if sys.platform == "win32":
        return ("Windows may be blocking it: Settings › Privacy & security › Microphone › "
                "turn on “Let desktop apps access your microphone”.")
    if sys.platform == "darwin":
        return "macOS may be blocking it: System Settings › Privacy & Security › Microphone."
    return "Check your sound settings."


def mic_silent_hint():
    return f"Your mic is sending pure silence. Make sure it isn't muted. {privacy_hint()}"


MIC_QUIET = ("Your mic is very quiet, so nothing counted as speech. Move closer, turn up its input "
             "volume in your sound settings, or pick another mic in Settings.")
MIC_NO_WORDS = "Heard sound but no words. Try again a bit closer to the mic."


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
    p.add_argument("--threshold", type=float, default=0.006,
                   help="quietest mic level counted as speech; raise it if noise sets it off (default: %(default)s)")
    p.add_argument("--input-device", help="microphone index or name (see --list-devices)")
    p.add_argument("--prompt", help="words to bias spelling, e.g. names: 'Kowalski, Nguyen, Acme Corp'")
    p.add_argument("--spoken-punctuation", action="store_true",
                   help="treat saying 'comma', 'period', 'question mark' etc. as punctuation")
    p.add_argument("--no-commands", action="store_true",
                   help="turn off voice commands ('new line', 'scratch that', 'press enter', 'select that'...)")
    p.add_argument("--no-beep", action="store_true")
    p.add_argument("--live-preview", action=argparse.BooleanOptionalAction, default=True,
                   help="show the words on the bar while you're still talking (default: on)")
    p.add_argument("--no-ui", action="store_true", help=argparse.SUPPRESS)  # console is the default now
    p.add_argument("--engine", action="store_true",
                   help="run as the speech engine behind the VoiceType app (JSON lines on stdin/stdout)")
    p.add_argument("--offline", action="store_true", help="never touch the network (fails if the model is missing)")
    p.add_argument("--models-dir", default=os.environ.get("VOICETYPE_MODELS_DIR") or str(DEFAULT_MODELS_DIR))
    p.add_argument("--download", action="store_true", help="download the model and exit")
    p.add_argument("--list-devices", action="store_true", help="list microphones and exit")
    p.add_argument("--version", action="version", version=f"VoiceType {__version__}")
    p.add_argument("--self-test", metavar="REPORT.json", help=argparse.SUPPRESS)
    if use_config:
        saved = config.load()
        if saved.get("threshold") == OLD_DEFAULT_THRESHOLD:
            saved.pop("threshold")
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

    on_state(session, busy): session is "idle", "listening" or "paused"; busy is True
        while phrases are still being turned into text.
    on_level(x): mic level 0..1, about 20 times a second.
    on_text(kind, message): what happened with each phrase. kind is "text"
        (words went in), "cmd" (a command ran) or "warn" (it couldn't).
    on_error(message): the mic couldn't be opened, etc.
    on_ui(name): a voice command wants the UI ("settings", "help", "mode:caps"...).

    Pausing closes the mic but keeps the session, so "scratch that" and capitals
    carry on where you left off when you resume. Stopping ends the session.
    """

    def __init__(self, args, engine, writer, on_state=None, on_level=None, on_text=None,
                 on_error=None, on_ui=None, dictionary=None):
        from .dictionary import shared

        self.args = args
        self.dictionary = dictionary or shared()
        self.engine = engine
        self.writer = writer
        self.on_state = on_state or _noop
        self.on_level = on_level or _noop
        self.on_text = on_text or _noop
        self.on_error = on_error or _noop
        self.on_ui = on_ui or _noop
        self.editor = Editor(writer, commands=not args.no_commands,
                             spoken_punct=args.spoken_punctuation, on_ui=self._ui,
                             dictionary=self.dictionary)
        self.endpointer = self._new_endpointer()
        self.jobs = queue.Queue()
        self.controls = queue.Queue()
        self.stream = None
        self.paused = False
        self._working = False
        self._state_lock = threading.Lock()
        # Cleared while the shortcut or a modifier is physically held, so a paste
        # never turns into Ctrl+Alt+V (Paste Special in Word).
        self.keys_free = threading.Event()
        self.keys_free.set()
        self._last_level = 0.0
        self._preview_at = 0.0
        self._preview_gap = 1.0
        self._preview_len = 0
        self._preview_slow = 0  # previews in a row that took too long; at 2 they stop for the session
        self._slow_phrases = 0
        self._told_slow = False
        self._reset_stats()
        threading.Thread(target=self._worker, daemon=True).start()
        threading.Thread(target=self._control_loop, daemon=True).start()

    def _reset_stats(self):
        self._started = time.monotonic()
        self._peak = 0.0
        self._nonzero = False
        self._phrases = 0
        self._warned = False
        self._preview_len = 0

    def _warn(self, msg):
        if not self._warned:
            self._warned = True
            log(f"[mic] {msg}")
            self.on_text("warn", msg)

    def _ui(self, name):
        if name in ("stop", "pause"):
            self.request(name)
        else:
            self.on_ui(name)

    @property
    def session(self):
        if self.stream is not None:
            return "listening"
        return "paused" if self.paused else "idle"

    @property
    def busy(self):
        return self._working or not self.jobs.empty()

    def _emit_state(self):
        # worked out and sent under one lock, so a slow thread can't report an old state last
        with self._state_lock:
            self.on_state(self.session, self.busy)

    def context_lost(self):
        """You clicked or typed: forget what we know about the text around the cursor."""
        self.editor.reset()

    # Screen rectangles of VoiceType's own windows (x, y, width, height). Clicking Pause or
    # Resume there doesn't move your cursor, so it mustn't make the editor forget the session.
    own_windows = ()

    def is_own_window(self, x, y):
        return any(rx <= x < rx + rw and ry <= y < ry + rh for rx, ry, rw, rh in self.own_windows)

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
                    action = "stop" if self.active else ("resume" if self.paused else "start")
                getattr(self, action)()
            except Exception as exc:
                self.stream = None
                self.paused = False
                self.on_error(friendly_mic_error(exc))
                self._emit_state()

    def _open_mic(self):
        fake = os.environ.get("VOICETYPE_FAKE_MIC")
        if fake:
            stream = FakeMic(fake, self._on_audio)
            mic = stream.name
        else:
            import sounddevice as sd

            stream = sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32", blocksize=BLOCK,
                                    device=resolve_device(self.args.input_device), callback=self._on_audio)
            try:
                mic = sd.query_devices(stream.device)["name"]
            except Exception:
                mic = "?"
        self.endpointer = self._new_endpointer()
        self._reset_stats()
        stream.start()
        self.stream = stream
        log(f"[mic] listening on {mic!r} ({'chosen' if self.args.input_device else 'system default'})")

    def _close_mic(self):
        stream, self.stream = self.stream, None
        stream.stop()
        stream.close()
        tail = self.endpointer.flush()
        if tail is not None:
            self._phrases += 1
            self.jobs.put(tail)
        self.on_level(0.0)
        if not self._phrases and time.monotonic() - self._started > 1.5:
            self._explain_silence()

    def start(self):
        """A new session: what you said before is forgotten."""
        if self.stream:
            return
        if not self.args.no_beep:
            beep(880)
        self.paused = False
        self.editor.reset()
        self._open_mic()
        self._emit_state()

    def pause(self):
        if not self.stream:
            return
        self._close_mic()
        self.paused = True
        if not self.args.no_beep:
            beep(660)
        self._emit_state()

    def resume(self):
        """Back to listening in the same session. Resuming when nothing was paused just starts."""
        if self.stream:
            return
        if not self.paused:
            return self.start()
        if not self.args.no_beep:
            beep(880)
        self._open_mic()
        self.paused = False
        self._emit_state()

    def stop(self):
        if not self.stream:
            if self.paused:
                self.paused = False
                self._emit_state()
            return
        self._close_mic()
        self.paused = False
        if not self.args.no_beep:
            beep(520)
        self._emit_state()

    def close(self):
        self.request("stop")
        self.controls.put(None)
        self.jobs.put(None)

    def _explain_silence(self):
        log(f"[mic] session ended with no speech; peak rms {self._peak:.4f}, threshold {self.args.threshold}")
        if not self._nonzero:
            self._warn(mic_silent_hint())
        elif self._peak < self.args.threshold:
            self._warn(MIC_QUIET)
        else:
            self._warn(MIC_NO_WORDS)

    def _on_audio(self, indata, frames, time_info, status):
        # Copy: sounddevice hands us PortAudio's own buffer, which it refills for the next
        # block as soon as we return. Keeping the view meant every phrase was overwritten
        # with the quiet that ended it, and the model got silence.
        mono = indata[:, 0].copy()
        rms = float(np.sqrt(np.mean(mono * mono))) if mono.size else 0.0
        self._peak = max(self._peak, rms)
        if not self._nonzero and mono.size and np.any(mono):
            self._nonzero = True
        now = time.monotonic()
        if now - self._last_level > 0.05:
            self._last_level = now
            self.on_level(level_for(rms))
            if not self._nonzero and now - self._started > 2.0:
                self._warn(mic_silent_hint())
        for utterance in self.endpointer.feed(mono):
            self._phrases += 1
            self.jobs.put(utterance)

    def _maybe_preview(self):
        """While you're mid-sentence, show a rough transcript on the bar. Only runs when
        nothing else is waiting, and backs off on slower computers."""
        if not (self.active and getattr(self.args, "live_preview", False)):
            return
        preview = getattr(self.engine, "preview", None)
        if preview is None or time.monotonic() - self._preview_at < self._preview_gap:
            return
        if self._preview_slow >= 2:
            return
        if self.endpointer.trailing_quiet_ms > 150:
            return  # they've stopped talking: the real transcription is about to want the CPU
        audio = self.endpointer.snapshot()
        if audio is None or len(audio) < 0.6 * SAMPLE_RATE or len(audio) == self._preview_len:
            return
        self._preview_len = len(audio)
        started = time.monotonic()
        try:
            self.engine.hotwords = self.dictionary.hints()
            text = preview(audio).strip()
        except Exception as exc:
            log_error("preview", exc)
            self._preview_gap = 60.0
            return
        took = time.monotonic() - started
        self._preview_at = time.monotonic()
        self._preview_gap = max(0.8, 1.5 * took)
        self._preview_slow = self._preview_slow + 1 if took > 1.2 else 0
        if self._preview_slow >= 2:
            log(f"[preview] off until restart: each one took {took:.1f}s, which would hold up your words")
        if text and self.active and self.jobs.empty():
            self.on_text("partial", self.dictionary.apply(text))

    def _worker(self):
        while True:
            try:
                audio = self.jobs.get(timeout=0.25)
            except queue.Empty:
                self._maybe_preview()
                continue
            if audio is None:
                return
            self._working = True
            self._emit_state()
            try:
                self.engine.hotwords = self.dictionary.hints()
                started = time.monotonic()
                raw = self.engine.transcribe(audio)
                took = time.monotonic() - started
                seconds = len(audio) / SAMPLE_RATE
                level = float(np.sqrt(np.mean(audio * audio))) if audio.size else 0.0
                log(f"[heard] {seconds:.1f}s of audio at level {level:.3f} -> {len(raw)} characters in {took:.1f}s")
                self._note_speed(seconds, took)
                self.handle_text(raw)
            except Exception as exc:
                # Never fail silently: the bar is the only place most people will look.
                log_error("transcribe/type", exc)
                detail = " ".join(str(exc).split())[:160] or type(exc).__name__
                self.on_text("warn", f"Couldn't write that: {detail}")
            self._working = False
            if self.jobs.empty():
                self._emit_state()

    def _note_speed(self, seconds, took):
        """After a few phrases that took longer to write out than to say, suggest a faster model once."""
        self._slow_phrases = self._slow_phrases + 1 if took > max(2.0, seconds) else 0
        if self._slow_phrases >= 3 and not self._told_slow:
            self._told_slow = True
            msg = SLOW_PC.get(model_size(self.args.model))
            if msg:
                log(f"[engine] {self.args.model} is slow on this PC: {took:.1f}s for {seconds:.1f}s of speech")
                self.on_text("warn", msg)

    def _wait_for_keys(self):
        """Hold the paste while the shortcut or a modifier is held, so it can't become Ctrl+Alt+V.
        Windows is asked directly, so a key release the listener missed can't stall every phrase."""
        if self.keys_free.is_set():
            return
        started = time.monotonic()
        while time.monotonic() - started < 3.0:
            if self.keys_free.wait(0.05) or not modifiers_down():
                break
        waited = time.monotonic() - started
        if waited > 0.3:
            log(f"[keys] waited {waited:.1f}s for Ctrl, Alt, Shift or Windows to be let go")

    def handle_text(self, raw):
        if not raw.strip():
            return None
        self._wait_for_keys()
        feedback = self.editor.handle(self.dictionary.apply(raw))
        if feedback:
            self.on_text(*feedback)
        return feedback


SLOW_PC = {
    "medium": "This PC takes a while with the Best model. Balanced, in Settings, is several times as fast.",
    "small": "This PC takes a while with the Accurate model. Balanced, in Settings, is about twice as fast.",
    "large": "This PC takes a while with the Large model. Balanced, in Settings, is many times faster.",
    "turbo": "This PC takes a while with the Turbo model. Balanced, in Settings, is many times faster.",
}


def model_size(name):
    name = (name or "").lower()
    for size in ("medium", "small", "large", "turbo"):
        if size in name:
            return size
    return ""


def modifiers_down():
    """Whether Windows says Ctrl, Alt, Shift or a Windows key is down right now. Elsewhere we
    can't ask cheaply, so assume yes and let the listener's own tracking decide."""
    if sys.platform != "win32":
        return True
    import ctypes

    state = ctypes.windll.user32.GetAsyncKeyState
    return any(state(vk) & 0x8000 for vk in (0x10, 0x11, 0x12, 0x5B, 0x5C))


def friendly_mic_error(exc):
    msg = str(exc)
    low = msg.lower()
    if "invalid" in low or "no default" in low or "device" in low:
        return "No microphone found. Plug one in or pick it in Settings."
    if "permission" in low or "denied" in low or "unanticipated host error" in low:
        return f"Microphone blocked. {privacy_hint()}"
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
            if pressed and not app.is_own_window(x, y):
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

    labels = {"listening": "● listening", "paused": "‖ paused", "idle": "○ stopped"}
    marks = {"text": "  +", "cmd": "  ›", "warn": "  !"}
    shown = [None]

    def on_state(session, busy):
        label = "… transcribing" if busy else labels[session]
        if label != shown[0]:
            shown[0] = label
            print(label)

    app = Dictation(args, engine, Writer(args.insert),
                    on_state=on_state,
                    on_text=lambda kind, msg: print(marks.get(kind, " "), msg.replace("\n", "⏎")),
                    on_error=lambda m: print("[!]", m),
                    on_ui=lambda name: print("  ›", name))
    verb = "Press" if args.mode == "toggle" else "Hold"
    print(f"Ready. {verb} {args.hotkey} to dictate. Ctrl+C here to quit.")
    print("Try: 'new paragraph', 'scratch that', 'select that', 'bold that', 'pause listening'")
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

    if args.engine:
        from .service import run_service

        run_service(args)
        sys.stderr.flush()
        os._exit(0)  # don't wait on audio or keyboard-hook threads that may never wake up

    engine = make_engine(args)
    print(f"Loading model '{args.model}'...")
    try:
        engine.load()
    except RuntimeError as exc:
        sys.exit(str(exc))
    if args.download:
        print("Model is ready. You can now dictate with no internet.")
        return
    return run_console(args, engine)
