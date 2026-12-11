import json
import threading
import time
import wave

import numpy as np
import pytest

from conftest import TextBox

from voicetype import config, service
from voicetype.cli import parse_args


class Out:
    """The engine's stdout, as the app would read it."""

    def __init__(self):
        self.lines = []
        self.lock = threading.Lock()

    def write(self, s):
        with self.lock:
            self.lines += [json.loads(x) for x in s.splitlines() if x.strip()]

    def flush(self):
        pass

    def find(self, pred):
        with self.lock:
            return [m for m in self.lines if pred(m)]

    def wait(self, pred, timeout=10):
        deadline = time.time() + timeout
        while time.time() < deadline:
            hits = self.find(pred)
            if hits:
                return hits[-1]
            time.sleep(0.02)
        raise AssertionError(f"waited for a message that never came; last ones: {self.lines[-5:]}")

    def state(self):
        states = self.find(lambda m: m.get("event") == "state")
        return states[-1] if states else None


class FakeEngine:
    def __init__(self, replies=(), model="small.en"):
        self.replies = list(replies)
        self.model_name, self.device, self.compute_type = model, "auto", "int8"
        self.active_device, self.model, self.loads = "cpu", None, 0
        self.language = self.prompt = self.hotwords = None

    def load(self, on_status=None):
        self.loads += 1
        if on_status:
            on_status("Downloading the speech model: 50% (1 of 2 MB). One time only.")
        self.model = object()

    def transcribe(self, audio):
        return self.replies.pop(0) if self.replies else ""


@pytest.fixture
def svc(tmp_path, monkeypatch):
    monkeypatch.setenv("VOICETYPE_NO_HOTKEY", "1")
    monkeypatch.setattr(config, "CONFIG_PATH", tmp_path / "config.json")
    engines = []

    def make_engine(args):
        engines.append(FakeEngine(["Dear team.", "the draft is attached."], model=args.model))
        return engines[-1]

    monkeypatch.setattr(service, "make_engine", make_engine)
    out = Out()
    s = service.Service(parse_args(["--no-beep", "--silence-ms", "300"], use_config=False), out,
                        make_writer=lambda args: TextBox())
    s.out, s.engines = out, engines
    yield s
    s.shutdown()


def request(s, msg):
    rid = len(s.out.lines) + 1000
    s.handle({"id": rid, **msg})
    return s.out.wait(lambda m: m.get("id") == rid)


def ready(s):
    s.boot()
    return s.out.wait(lambda m: m.get("event") == "state" and m["state"] in ("idle", "error"))


def fake_mic(tmp_path, monkeypatch):
    path = tmp_path / "voice.wav"
    t = np.arange(16000) / 16000
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes((0.2 * np.sin(2 * np.pi * 220 * t) * 32767).astype(np.int16).tobytes())
    monkeypatch.setenv("VOICETYPE_FAKE_MIC", str(path))


def test_boot_reports_loading_progress_then_ready_with_settings(svc):
    assert ready(svc)["state"] == "idle"
    assert svc.out.find(lambda m: m.get("event") == "state" and "Downloading" in m.get("detail", ""))
    settings = svc.out.wait(lambda m: m.get("event") == "settings")
    assert settings["values"]["accuracy"] == "small" and settings["values"]["language"] == "en"
    assert settings["hotkey_label"] in ("Ctrl+Alt+Space", "Ctrl+Option+Space")


def test_control_panel_session(svc, tmp_path, monkeypatch):
    fake_mic(tmp_path, monkeypatch)
    ready(svc)
    assert request(svc, {"cmd": "start"})["ok"]
    svc.out.wait(lambda m: m.get("event") == "state" and m["state"] == "listening")
    svc.out.wait(lambda m: m.get("event") == "text" and m["text"] == "Dear team.")
    request(svc, {"cmd": "pause"})
    svc.out.wait(lambda m: m.get("event") == "state" and m["state"] == "paused")
    request(svc, {"cmd": "resume"})
    svc.out.wait(lambda m: m.get("event") == "text" and m["text"] == "The draft is attached.")
    assert svc.out.find(lambda m: m.get("event") == "level" and m["value"] > 0.3)
    request(svc, {"cmd": "stop"})
    svc.out.wait(lambda m: m.get("event") == "state" and m["state"] == "idle" and not m["busy"])


def test_commands_before_ready_are_refused_politely(svc):
    reply = request(svc, {"cmd": "start"})
    assert not reply["ok"] and "getting ready" in reply["error"]
    assert not request(svc, {"cmd": "fly"})["ok"]


def test_settings_change_saves_and_reloads_only_when_the_model_changes(svc):
    ready(svc)
    reply = request(svc, {"cmd": "set_settings", "values": {"hotkey": "<ctrl>+<shift>+d", "beep": True}})
    assert reply["ok"] and reply["result"]["hotkey_label"] == "Ctrl+Shift+D"
    svc.out.wait(lambda m: m.get("event") == "settings" and m["hotkey_label"] == "Ctrl+Shift+D")
    assert len(svc.engines) == 1  # same model: no reload
    saved = json.loads(config.CONFIG_PATH.read_text())
    assert saved["hotkey"] == "<ctrl>+<shift>+d" and saved["no_beep"] is False

    request(svc, {"cmd": "set_settings", "values": {"language": "fr", "accuracy": "base"}})
    svc.out.wait(lambda m: m.get("event") == "settings" and m["model"] == "base")
    assert len(svc.engines) == 2 and svc.args.language == "fr"


def test_bad_shortcuts_are_explained():
    for bad in ["d", "<ctrl>", "<ctrl>+<alt>", "<space>", "<ctrl>+d+e", "<bogus>+d", ""]:
        with pytest.raises(service.UserError):
            service.check_hotkey(bad)
    for good in ["<ctrl>+<alt>+<space>", "<f9>", "<ctrl>+<shift>+d", "<alt>+5", "<pause>"]:
        assert service.check_hotkey(good) == good


def test_language_and_accuracy_map_to_models():
    assert service.model_for("en", "small") == ("small.en", None)
    assert service.model_for("auto", "base") == ("base", None)
    assert service.model_for("fr", "medium") == ("medium", "fr")
    assert service.ui_choices(parse_args(["--model", "base", "--language", "de"], use_config=False)) == ("de", "base")


def test_dictionary_round_trip(svc, tmp_path, monkeypatch):
    from voicetype import dictionary

    monkeypatch.setattr(dictionary, "_shared", None, raising=False)
    reply = request(svc, {"cmd": "set_dictionary", "words": ["Kowalski"], "swaps": [["my email", "me@example.com"]]})
    assert reply["ok"] and reply["result"]["words"] == ["Kowalski"]
    assert request(svc, {"cmd": "get_dictionary"})["result"]["swaps"] == [["my email", "me@example.com"]]


def test_help_and_own_windows(svc):
    groups = request(svc, {"cmd": "help"})["result"]
    assert any("pause listening" in say for _, rows in groups for say, _ in rows)
    assert request(svc, {"cmd": "own_windows", "rects": [[10, 20, 300, 60]]})["ok"]
    assert svc.own_windows == ((10.0, 20.0, 300.0, 60.0),)


def test_failed_start_can_be_retried(svc, monkeypatch):
    def broken(args):
        raise RuntimeError("Couldn't download the speech model. Check your connection.")

    monkeypatch.setattr(service, "make_engine", broken)
    assert ready(svc)["state"] == "error"
    assert "download" in svc.out.state()["detail"]
    monkeypatch.setattr(service, "make_engine", lambda a: FakeEngine())
    assert request(svc, {"cmd": "start"})["result"] == "retrying"
    svc.out.wait(lambda m: m.get("event") == "state" and m["state"] == "idle")


def test_mic_errors_stay_on_the_bar_until_the_next_start(svc, monkeypatch):
    ready(svc)
    monkeypatch.setenv("VOICETYPE_FAKE_MIC", "/no/such/file.wav")
    request(svc, {"cmd": "start"})
    err = svc.out.wait(lambda m: m.get("event") == "state" and m["state"] == "error")
    assert "icrophone" in err["detail"]


def test_run_service_speaks_json_lines(tmp_path, monkeypatch):
    monkeypatch.setenv("VOICETYPE_NO_HOTKEY", "1")
    monkeypatch.setattr(config, "CONFIG_PATH", tmp_path / "config.json")
    monkeypatch.setattr(service, "make_engine", lambda a: FakeEngine())
    monkeypatch.setattr(service, "_default_writer", lambda a: TextBox())
    out = Out()
    stdin = ["not json\n", '{"id": 1, "cmd": "status"}\n', '{"id": 2, "cmd": "quit"}\n', '{"id": 3, "cmd": "status"}\n']
    service.run_service(parse_args([], use_config=False), stdin=stdin, stdout=out)
    assert out.lines[0]["event"] == "hello"
    assert out.find(lambda m: m.get("id") == 1)[0]["ok"]
    assert out.find(lambda m: m.get("id") == 2) and not out.find(lambda m: m.get("id") == 3)
