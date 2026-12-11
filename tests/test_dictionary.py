import json

import numpy as np
import pytest

from conftest import FakeSystem, TextBox, say

from voicetype import config
from voicetype.commands import parse
from voicetype.dictionary import Dictionary
from voicetype.editor import Editor


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    path = tmp_path / "config.json"
    monkeypatch.setattr(config, "CONFIG_PATH", path)
    return path


def test_swaps_replace_whole_phrases_any_case():
    d = Dictionary(swaps=[("cooper netties", "Kubernetes"), ("my email", "jo@example.com")])
    assert d.apply("We moved to Cooper Netties last week.") == "We moved to Kubernetes last week."
    assert d.apply("Send it to my email, please.") == "Send it to jo@example.com, please."
    assert d.apply("We are cooperative.") == "We are cooperative."  # never inside other words


def test_unusual_capitals_are_forced_but_plain_names_are_not():
    d = Dictionary(words=["iPhone", "SQL", "McAllister", "Will"])
    assert d.apply("my iphone runs sql for mcallister") == "my iPhone runs SQL for McAllister"
    assert d.apply("I will call.") == "I will call."  # "Will" is a name, but don't touch the verb
    assert d.hints() == "iPhone, SQL, McAllister, Will"


def test_longer_swaps_win_and_blank_entries_are_dropped():
    d = Dictionary(words=["", "  "], swaps=[("new york", "NY"), ("new york times", "NYT"), ("", "x"), ("y", "")])
    assert d.apply("the new york times in new york") == "the NYT in NY"
    assert d.words == [] and len(d.swaps) == 2
    assert d.hints() is None


def test_save_load_and_add_word(cfg):
    d = Dictionary(words=["Kowalski"], swaps=[("acme", "ACME Corp")])
    d.save()
    again = Dictionary.load()
    assert again.words == ["Kowalski"] and again.swaps == [("acme", "ACME Corp")]
    assert again.add_word(" Nguyen. ") == "Nguyen"
    assert again.add_word("kowalski") == "kowalski"  # already there, not duplicated
    assert json.loads(cfg.read_text())["dictionary"]["words"] == ["Kowalski", "Nguyen"]


def test_dictionary_voice_commands_parse():
    assert parse("Add that to my dictionary.", mac=False).action == "dict_add"
    assert parse("Add that to my dictionary.", mac=False).arg is None
    assert parse("add McAllister to my dictionary", mac=False).arg == "McAllister"
    assert parse("Open dictionary.", mac=False).arg == "dictionary"
    assert parse("add milk to the shopping list", mac=False) is None


def test_select_then_add_that_to_dictionary(cfg):
    box, d = TextBox(), Dictionary()
    ed = Editor(box, on_ui=lambda *_: None, system=FakeSystem(), mac=False, dictionary=d)
    say(ed, "Meet Kowalski tomorrow.", "Select Kowalski.")
    kind, msg = say(ed, "Add that to my dictionary.")
    assert kind == "cmd" and "Kowalski" in msg
    assert d.words == ["Kowalski"]
    assert box.text == "Meet Kowalski tomorrow."  # nothing typed or removed


def test_add_that_uses_the_apps_own_selection(cfg):
    box, d = TextBox(), Dictionary()
    box.selection_text = "Nguyen"
    box.copy_selection = lambda: box.selection_text
    ed = Editor(box, on_ui=lambda *_: None, system=FakeSystem(), mac=False, dictionary=d)
    kind, _ = say(ed, "Add that to my dictionary.")
    assert kind == "cmd" and d.words == ["Nguyen"]
    box.selection_text = "this whole long sentence is far too much for one entry"
    kind, msg = say(ed, "Add that to my dictionary.")
    assert kind == "warn" and d.words == ["Nguyen"]


def test_pipeline_uses_dictionary_and_live_preview():
    from voicetype.cli import Dictation, parse_args

    class Engine:
        hotwords = None

        def __init__(self):
            self.seen_hints = []

        def transcribe(self, audio):
            self.seen_hints.append(self.hotwords)
            return "Ask cooper netties."

        def preview(self, audio):
            return "ask cooper"

    args = parse_args(["--no-beep"], use_config=False)
    box, eng, texts = TextBox(), Engine(), []
    d = Dictation(args, eng, box, on_text=lambda k, m: texts.append((k, m)),
                  dictionary=Dictionary(words=["Kubernetes"], swaps=[("cooper netties", "Kubernetes")]))
    d.handle_text(d.dictionary.apply(eng.transcribe(None)))
    assert box.text == "Ask Kubernetes."

    # live preview: pretend we're mid-sentence with 1 s of speech buffered
    d.stream = object()
    d.endpointer._speaking = True
    d.endpointer._buf = [np.full(480, 0.1, np.float32)] * 34
    d._maybe_preview()
    assert texts[-1] == ("partial", "ask cooper")
    assert eng.hotwords == "Kubernetes"
    d._maybe_preview()  # nothing new since: no second preview
    assert sum(1 for k, _ in texts if k == "partial") == 1
    d.stream = None
