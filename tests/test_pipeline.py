import numpy as np

from conftest import TextBox

from voicetype.cli import Dictation, parse_args


class FakeEngine:
    def __init__(self, replies):
        self.replies = list(replies)

    def transcribe(self, audio):
        return self.replies.pop(0)




def test_worker_types_into_document():
    args = parse_args(["--no-beep"])
    engine = FakeEngine(["Dear team,", "New paragraph.", "the draft is attached.", "Oops wrong.", "Scratch that."])
    writer = TextBox()
    states, texts = [], []
    d = Dictation(args, engine, writer, on_state=states.append,
                  on_text=lambda kind, msg: texts.append((kind, msg)))
    for _ in range(5):
        d.jobs.put(np.zeros(16000, dtype=np.float32))
    import time
    deadline = time.time() + 5
    while (engine.replies or not d.jobs.empty()) and time.time() < deadline:
        time.sleep(0.02)
    time.sleep(0.1)
    assert writer.text == "Dear team,\n\nThe draft is attached."
    assert "working" in states and states[-1] == "idle"
    assert texts[-1][0] == "cmd"


def _wait_until(cond, timeout=5):
    import time
    deadline = time.time() + timeout
    while not cond() and time.time() < deadline:
        time.sleep(0.02)


class BrokenEngine:
    def transcribe(self, audio):
        raise RuntimeError("Library cublas64_12.dll is not found or cannot be loaded")


def test_transcription_errors_show_on_the_bar():
    args = parse_args(["--no-beep"], use_config=False)
    texts = []
    d = Dictation(args, BrokenEngine(), TextBox(), on_text=lambda kind, msg: texts.append((kind, msg)))
    d.jobs.put(np.zeros(16000, dtype=np.float32))
    _wait_until(lambda: texts)
    assert texts and texts[0][0] == "warn" and "cublas64_12.dll" in texts[0][1]


def _dictation():
    args = parse_args(["--no-beep"], use_config=False)
    texts = []
    d = Dictation(args, FakeEngine([]), TextBox(), on_text=lambda kind, msg: texts.append((kind, msg)))
    return d, texts


def test_all_zero_mic_is_explained_while_listening():
    d, texts = _dictation()
    d._started -= 3  # pretend we've been listening a few seconds
    for _ in range(5):
        d._last_level = 0
        d._on_audio(np.zeros((480, 1), dtype=np.float32), 480, None, None)
    assert len(texts) == 1 and texts[0][0] == "warn" and "silence" in texts[0][1]


def test_quiet_mic_and_no_words_are_explained_after_stopping():
    d, texts = _dictation()
    d._nonzero, d._peak = True, 0.002
    d._explain_silence()
    assert "quiet" in texts[-1][1]
    d._reset_stats()
    d._nonzero, d._peak = True, 0.2
    d._explain_silence()
    assert "no words" in texts[-1][1]


def test_quiet_speech_still_starts_a_phrase():
    args = parse_args([], use_config=False)
    ep = Dictation(args, FakeEngine([]), TextBox())._new_endpointer()
    t = np.arange(480) / 16000
    quiet_voice = (0.011 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)  # rms ~0.008, a soft laptop mic
    out = []
    for _ in range(20):
        out += ep.feed(quiet_voice)
    for _ in range(40):
        out += ep.feed(np.zeros(480, dtype=np.float32))
    assert len(out) == 1


def test_old_saved_threshold_is_replaced(tmp_path, monkeypatch):
    import json
    from voicetype import config

    path = tmp_path / "config.json"
    path.write_text(json.dumps({"threshold": 0.012, "model": "base.en"}))
    monkeypatch.setattr(config, "CONFIG_PATH", path)
    args = parse_args([])
    assert args.threshold == 0.006 and args.model == "base.en"
    path.write_text(json.dumps({"threshold": 0.02}))
    assert parse_args([]).threshold == 0.02
