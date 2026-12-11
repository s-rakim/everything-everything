"""Checks a built copy of VoiceType actually works: every part loads and the
speech model transcribes a recorded sentence. Used by the Windows build."""

import json
import os
import sys
import time
import traceback
import wave
from pathlib import Path

import numpy as np

from . import __version__

SAMPLE = Path(__file__).resolve().parent / "assets" / "selftest.wav"
EXPECT = ["quick", "test", "speech"]


def _step(report, name, fn):
    t = time.time()
    try:
        report[name] = {"ok": True, "detail": fn()}
    except Exception as exc:
        report[name] = {"ok": False, "detail": f"{type(exc).__name__}: {exc}",
                        "trace": traceback.format_exc(limit=4)}
    report[name]["seconds"] = round(time.time() - t, 2)


def run(out_path, args):
    report = {"version": __version__, "frozen": bool(getattr(sys, "frozen", False)),
              "platform": sys.platform, "python": sys.version.split()[0]}

    def speech():
        from .engine import Engine, bundled_model

        engine = Engine(args.model, device="cpu", compute_type=args.compute_type,
                        models_dir=args.models_dir, offline=True)
        engine.load(on_status=lambda m: None)
        with wave.open(str(SAMPLE)) as w:
            audio = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
        text = engine.transcribe(audio)
        missing = [w for w in EXPECT if w not in text.lower()]
        if missing:
            raise AssertionError(f"heard {text!r}, missing {missing}")
        return {"model": args.model, "bundled": str(bundled_model(args.model)), "heard": text}

    def service():
        """The desktop app drives the engine over stdin/stdout. Run a whole session through
        that: the model loads, Start opens a pretend mic playing a recording, and the
        sentence comes back as typed text (typed nowhere: VOICETYPE_DRY_TYPING)."""
        import queue
        import subprocess
        import tempfile
        import threading

        exe = [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, "-m", "voicetype"]
        home = Path(tempfile.mkdtemp(prefix="voicetype-selftest-"))
        env = dict(os.environ, VOICETYPE_NO_HOTKEY="1", VOICETYPE_DRY_TYPING="1",
                   VOICETYPE_FAKE_MIC=str(SAMPLE), VOICETYPE_CONFIG=str(home / "config.json"),
                   PYTHONIOENCODING="utf-8")
        cmd = exe + ["--engine", "--model", args.model, "--models-dir", args.models_dir, "--offline",
                     "--no-beep", "--device", "cpu"]
        log_path = home / "engine.log"
        with open(log_path, "w", encoding="utf-8") as log_file:
            proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log_file,
                                    env=env, text=True, encoding="utf-8",
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        lines = queue.Queue()
        threading.Thread(target=lambda: [lines.put(line) for line in proc.stdout] + [lines.put(None)],
                         daemon=True).start()
        seen = []

        def send(obj):
            proc.stdin.write(json.dumps(obj) + "\n")
            proc.stdin.flush()

        def wait_for(pred, timeout, what):
            deadline = time.time() + timeout
            while time.time() < deadline:
                try:
                    line = lines.get(timeout=max(0.05, deadline - time.time()))
                except queue.Empty:
                    break
                if line is None:
                    break
                msg = json.loads(line)
                seen.append(msg)
                if msg.get("event") == "state" and msg.get("state") == "error":
                    raise AssertionError(f"engine error while waiting for {what}: {msg.get('detail')}")
                if pred(msg):
                    return msg
            tail = log_path.read_text(encoding="utf-8", errors="replace")[-1500:]
            raise AssertionError(f"no {what} within {timeout}s; got {seen[-6:]}; log: {tail}")

        try:
            wait_for(lambda m: m.get("event") == "hello", 60, "hello")
            wait_for(lambda m: m.get("event") == "state" and m["state"] == "idle", 300, "ready state")
            send({"id": 1, "cmd": "get_settings"})
            settings = wait_for(lambda m: m.get("id") == 1, 30, "settings reply")["result"]
            send({"id": 2, "cmd": "help"})
            assert wait_for(lambda m: m.get("id") == 2, 30, "help reply")["ok"]
            send({"id": 3, "cmd": "start"})
            wait_for(lambda m: m.get("event") == "state" and m["state"] == "listening", 30, "listening")
            heard = wait_for(lambda m: m.get("event") == "text" and m.get("kind") == "text", 120, "dictated text")
            send({"id": 4, "cmd": "pause"})
            wait_for(lambda m: m.get("event") == "state" and m["state"] == "paused", 30, "paused")
            send({"id": 5, "cmd": "stop"})
            wait_for(lambda m: m.get("event") == "state" and m["state"] == "idle", 30, "stopped")
            send({"id": 6, "cmd": "quit"})
            proc.wait(timeout=20)
        finally:
            if proc.poll() is None:
                proc.kill()
        missing = [w for w in EXPECT if w not in heard["text"].lower()]
        if missing:
            raise AssertionError(f"engine typed {heard['text']!r}, missing {missing}")
        return {"heard": heard["text"], "messages": len(seen), "hotkey": settings["hotkey_label"]}

    def keyboard():
        from pynput import keyboard as kb, mouse

        kb.Controller()
        mouse.Controller()
        return "ok"

    def audio():
        import sounddevice as sd

        return {"inputs": sum(1 for d in sd.query_devices() if d["max_input_channels"] > 0)}

    def clipboard():
        import pyperclip

        return pyperclip.__version__

    def commands():
        from .commands import parse
        from .formatting import render, tokenize

        assert parse("scratch that").action == "scratch"
        assert render(tokenize("Is it ready question mark")) == [("text", "Is it ready?")]
        return "ok"

    for name, fn in [("speech", speech), ("service", service), ("keyboard", keyboard), ("audio", audio),
                     ("clipboard", clipboard), ("commands", commands)]:
        _step(report, name, fn)

    report["ok"] = all(v["ok"] for v in report.values() if isinstance(v, dict))
    Path(out_path).write_text(json.dumps(report, indent=2), encoding="utf-8")
    return 0 if report["ok"] else 1
