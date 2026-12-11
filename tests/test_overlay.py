import os
import sys

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtWidgets = pytest.importorskip("PySide6.QtWidgets")

from PySide6 import QtCore, QtGui  # noqa: E402

from voicetype.overlay import Overlay, SettingsDialog, pretty_hotkey, qt_to_pynput  # noqa: E402


@pytest.fixture(scope="module")
def qapp(tmp_path_factory):
    import voicetype.config as cfg

    home = tmp_path_factory.mktemp("vt")
    cfg.HOME, cfg.CONFIG_PATH = home, home / "config.json"
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def test_hotkey_label():
    if sys.platform != "darwin":
        assert pretty_hotkey("<ctrl>+<alt>+<space>") == "Ctrl+Alt+Space"
    assert pretty_hotkey("<f9>") == "F9"


def test_shortcut_picker_conversion(qapp):
    Qt = QtCore.Qt
    seq = lambda mods, key: QtGui.QKeySequence(QtCore.QKeyCombination(mods, key))
    if sys.platform != "darwin":
        assert qt_to_pynput(seq(Qt.ControlModifier | Qt.AltModifier, Qt.Key_Space)) == "<ctrl>+<alt>+<space>"
        assert qt_to_pynput(seq(Qt.ControlModifier | Qt.ShiftModifier, Qt.Key_D)) == "<ctrl>+<shift>+d"
    assert qt_to_pynput(seq(Qt.NoModifier, Qt.Key_F9)) == "<f9>"
    assert qt_to_pynput(seq(Qt.NoModifier, Qt.Key_D)) is None  # would fire while typing
    assert qt_to_pynput(QtGui.QKeySequence()) is None


def test_overlay_never_takes_focus_and_renders_every_state(qapp):
    o = Overlay("Ctrl+Alt+Space")
    flags = o.windowFlags()
    assert flags & QtCore.Qt.WindowDoesNotAcceptFocus
    assert flags & QtCore.Qt.WindowStaysOnTopHint
    assert o.testAttribute(QtCore.Qt.WA_ShowWithoutActivating)
    for s in ["loading", "idle", "listening", "working", "error"]:
        o.set_state(s, "detail")
        o.set_level(0.5)
        assert not o.grab().isNull()
    o.show_text("text", "Hello world")
    assert "Hello world" in o.note.text()
    o.show_text("cmd", "Removed “Hello world”")
    assert o.note.text().startswith("› Removed")
    o.set_mode("caps")
    o.set_state("listening")
    assert "ALL CAPS" in o.hint.text()
    o.set_mode("none")
    assert "ALL CAPS" not in o.hint.text()
    from voicetype.cli import mic_silent_hint

    o.show_text("warn", mic_silent_hint())
    assert o.note.text() == " ".join(mic_silent_hint().split())  # problems are never cut short
    assert o.fade.interval() == 15000
    o.show_text("text", "Hello again")
    assert o.fade.interval() == 8000


def test_commands_window_lists_and_filters(qapp):
    from voicetype.overlay import CommandsDialog

    d = CommandsDialog()
    assert "scratch that" in d.view.toPlainText()
    d.search.setText("bold")
    text = d.view.toPlainText()
    assert "bold that" in text and "spell" not in text


def test_settings_dialog_maps_choices_to_models(qapp):
    from voicetype.cli import parse_args

    d = SettingsDialog(parse_args([], use_config=False))
    v = d.values()
    assert v["model"] == "small.en" and v["language"] is None
    d.language.setCurrentIndex(d.language.findData("fr"))
    d.accuracy.setCurrentIndex(d.accuracy.findData("base"))
    v = d.values()
    assert v["model"] == "base" and v["language"] == "fr"
    d.language.setCurrentIndex(d.language.findData("auto"))
    assert d.values()["language"] is None and d.values()["model"] == "base"


def test_dictionary_window_round_trip(qapp):
    from voicetype.dictionary import Dictionary
    from voicetype.overlay import DictionaryDialog

    d = Dictionary(words=["Kowalski"], swaps=[("my email", "jo@example.com")])
    dlg = DictionaryDialog(d)
    assert not dlg.grab().isNull()
    dlg.word_input.setText("McAllister")
    dlg._add_word()
    dlg._add_swap("cooper netties", "Kubernetes")
    words, swaps = dlg.entries()
    assert words == ["Kowalski", "McAllister"]
    assert ("cooper netties", "Kubernetes") in swaps
    dlg._save()
    assert d.apply("ask cooper netties") == "ask Kubernetes"
    assert Dictionary.load().words == ["Kowalski", "McAllister"]


def test_live_words_and_settings_toggle(qapp):
    from voicetype.cli import parse_args
    from voicetype.overlay import Overlay, SettingsDialog

    o = Overlay("Ctrl+Alt+Space")
    o.set_state("listening")
    o.show_text("partial", "so this is what I'm saying right")
    assert o.note.text().endswith("…") and "saying right" in o.note.text()
    args = parse_args([], use_config=False)
    assert args.live_preview is True
    dlg = SettingsDialog(args)
    dlg.live.setChecked(False)
    assert dlg.values()["live_preview"] is False
