"""Settings saved between runs in ~/.voicetype/config.json."""

import json
import os
from pathlib import Path

HOME = Path.home() / ".voicetype"
CONFIG_PATH = Path(os.environ.get("VOICETYPE_CONFIG", HOME / "config.json"))

ARG_KEYS = ["hotkey", "mode", "model", "language", "input_device", "insert",
            "spoken_punctuation", "no_beep", "silence_ms", "threshold", "prompt", "live_preview"]


def load():
    try:
        return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save(values):
    data = load()
    data.update(values)
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    CONFIG_PATH.write_text(json.dumps(data, indent=2), encoding="utf-8")


def save_args(args):
    save({k: getattr(args, k) for k in ARG_KEYS})
