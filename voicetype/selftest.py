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

    def ui():
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6 import QtWidgets

        from .dictionary import Dictionary
        from .overlay import CommandsDialog, DictionaryDialog, Overlay, SettingsDialog

        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        bar = Overlay("Ctrl+Alt+Space")
        for state in ("idle", "listening", "working"):
            bar.set_state(state)
            assert not bar.grab().isNull()
        SettingsDialog(args).grab()
        CommandsDialog().grab()
        DictionaryDialog(Dictionary(words=["Kowalski"])).grab()
        app.processEvents()
        return {"qt_platform": app.platformName()}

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

    for name, fn in [("speech", speech), ("ui", ui), ("keyboard", keyboard), ("audio", audio),
                     ("clipboard", clipboard), ("commands", commands)]:
        _step(report, name, fn)

    report["ok"] = all(v["ok"] for v in report.values() if isinstance(v, dict))
    Path(out_path).write_text(json.dumps(report, indent=2), encoding="utf-8")
    return 0 if report["ok"] else 1
