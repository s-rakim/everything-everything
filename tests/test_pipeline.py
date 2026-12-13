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
    d = Dictation(args, engine, writer, on_state=lambda session, busy: states.append((session, busy)),
                  on_text=lambda kind, msg: texts.append((kind, msg)))
    for _ in range(5):
        d.jobs.put(np.zeros(16000, dtype=np.float32))
    import time
    deadline = time.time() + 5
    while (engine.replies or not d.jobs.empty()) and time.time() < deadline:
        time.sleep(0.02)
    time.sleep(0.1)
    assert writer.text == "Dear team,\n\nThe draft is attached."
    assert ("idle", True) in states and states[-1] == ("idle", False)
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


class Recorder:
    """A Dictation whose mic is a recording, with everything it reports kept in order."""

    def __init__(self, tmp_path, monkeypatch, replies):
        import wave

        path = tmp_path / "voice.wav"
        t = np.arange(16000) / 16000
        voice = (0.2 * np.sin(2 * np.pi * 220 * t) * 32767).astype(np.int16)
        with wave.open(str(path), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(16000)
            w.writeframes(voice.tobytes())
        monkeypatch.setenv("VOICETYPE_FAKE_MIC", str(path))
        self.states, self.texts = [], []
        self.box = TextBox()
        self.engine = FakeEngine(replies)
        self.d = Dictation(parse_args(["--no-beep", "--silence-ms", "300"], use_config=False), self.engine,
                           self.box, on_state=lambda s, busy: self.states.append((s, busy)),
                           on_text=lambda kind, msg: self.texts.append((kind, msg)))

    def do(self, action, until):
        self.d.request(action)
        _wait_until(lambda: self.states and until(self.states[-1]))
        assert until(self.states[-1]), (action, self.states[-6:])


def test_pause_keeps_the_session_and_resume_carries_on(tmp_path, monkeypatch):
    r = Recorder(tmp_path, monkeypatch, ["Dear team.", "the draft is attached.", "Scratch that."])
    r.do("start", lambda s: s[0] == "listening")
    _wait_until(lambda: r.box.text == "Dear team.")
    r.do("pause", lambda s: s == ("paused", False))
    assert r.d.paused and not r.d.active
    r.do("toggle", lambda s: s[0] == "listening")          # the shortcut resumes a paused session
    _wait_until(lambda: "attached" in r.box.text)
    assert r.box.text == "Dear team. The draft is attached."  # capitals carry on: same session
    r.do("pause", lambda s: s == ("paused", False))
    r.do("resume", lambda s: s[0] == "listening")
    _wait_until(lambda: r.texts and r.texts[-1][0] == "cmd")
    assert r.box.text == "Dear team."                      # "scratch that" still knows the last phrase
    r.do("stop", lambda s: s == ("idle", False))
    r.d.close()


def test_stop_while_paused_ends_the_session(tmp_path, monkeypatch):
    r = Recorder(tmp_path, monkeypatch, ["Hello."])
    r.do("start", lambda s: s[0] == "listening")
    r.do("pause", lambda s: s[0] == "paused")
    r.do("stop", lambda s: s == ("idle", False))
    assert not r.d.paused
    r.do("toggle", lambda s: s[0] == "listening")          # from idle the shortcut starts afresh
    r.do("toggle", lambda s: s[0] == "idle")
    r.d.close()


def test_clicks_on_the_bar_keep_the_session():
    d, _ = _dictation()
    d.own_windows = ((100, 50, 400, 60),)
    assert d.is_own_window(150, 70) and not d.is_own_window(99, 70) and not d.is_own_window(150, 111)


def test_pause_listening_is_a_voice_command():
    from voicetype.commands import parse

    assert parse("Pause listening.").arg == "pause"
    assert parse("stop dictation").arg == "stop"


class Previewer(FakeEngine):
    def __init__(self, seconds):
        super().__init__([])
        self.seconds, self.calls = seconds, 0

    def preview(self, audio):
        self.calls += 1
        self.now[0] += self.seconds
        return "partial words"


def _previewing(monkeypatch, seconds):
    import voicetype.cli as cli

    now = [100.0]
    monkeypatch.setattr(cli.time, "monotonic", lambda: now[0])
    engine = Previewer(seconds)
    engine.now = now
    d = Dictation(parse_args(["--no-beep"], use_config=False), engine, TextBox(), on_text=lambda *a: None)
    d.stream = object()  # pretend the mic is open
    talk = np.full(480, 0.2, dtype=np.float32)
    for _ in range(40):
        d.endpointer.feed(talk)
    return d, engine, now


def test_no_preview_once_they_stop_talking(monkeypatch):
    d, engine, now = _previewing(monkeypatch, 0.3)
    for _ in range(8):
        d.endpointer.feed(np.zeros(480, dtype=np.float32))
    now[0] += 5
    d._maybe_preview()
    assert engine.calls == 0


def test_slow_previews_switch_themselves_off(monkeypatch):
    d, engine, now = _previewing(monkeypatch, 2.0)
    talk = np.full(480, 0.2, dtype=np.float32)
    for _ in range(5):
        for _ in range(10):
            d.endpointer.feed(talk)
        now[0] += 10
        d._maybe_preview()
    assert engine.calls == 2


def test_slow_pc_gets_one_hint(monkeypatch):
    d, texts = _dictation()
    for _ in range(6):
        d._note_speed(2.0, 6.0)
    warns = [m for kind, m in texts if kind == "warn"]
    assert len(warns) == 1 and "Balanced" in warns[0]


def test_a_missed_key_release_doesnt_stall_typing(monkeypatch):
    import time

    import voicetype.cli as cli

    d, _ = _dictation()
    d.keys_free.clear()  # the listener thinks Ctrl is still down
    monkeypatch.setattr(cli, "modifiers_down", lambda: False)  # Windows says it isn't
    t = time.monotonic()
    d._wait_for_keys()
    assert time.monotonic() - t < 0.5
