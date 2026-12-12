import pytest

from conftest import say
from voicetype.commands import parse, spell


# --- plain dictation --------------------------------------------------------------
def test_phrases_join_with_spaces(ed, box):
    say(ed, "Hello there.", "How are you?")
    assert box.text == "Hello there. How are you?"


def test_capital_after_sentence_end_only(ed, box):
    say(ed, "It works.", "and keeps going", "this is fine")
    assert box.text == "It works. And keeps going this is fine"


def test_question_mark_on_its_own(ed, box):
    say(ed, "Wait", "?")
    assert box.text == "Wait?"


def test_line_breaks(ed, box):
    say(ed, "First point. New paragraph. second point.")
    assert box.text == "First point.\n\nSecond point."
    box2_ed, box2 = _fresh()
    say(box2_ed, "Milk, new line, eggs")
    assert box2.text == "Milk\nEggs"


def test_break_on_its_own_phrase(ed, box):
    say(ed, "Dear Sam,", "New paragraph.", "thanks for the notes.")
    assert box.text == "Dear Sam,\n\nThanks for the notes."


def test_commands_off_types_everything(box):
    from conftest import FakeSystem
    from voicetype.editor import Editor

    e = Editor(box, commands=False, system=FakeSystem(), mac=False)
    say(e, "Add a new line here.", "Scratch that.")
    assert box.text == "Add a new line here. Scratch that."


# --- punctuation & symbols ----------------------------------------------------------
@pytest.mark.parametrize("phrase, expected", [
    ("Is it ready question mark", "Is it ready?"),
    ("Is it ready question mark?", "Is it ready?"),
    ("Watch out exclamation mark", "Watch out!"),
    ("He said open quote hello close quote.", 'He said "hello".'),
    ("Call me open paren after five close paren", "Call me (after five)"),
    ("The list open bracket one close bracket", "The list [one]"),
    ("It costs dollar sign 40", "It costs $40"),
    ("Email me at john at sign example", "Email me at john@example"),
    ("Use the hash symbol launch tag", "Use the #launch tag"),
    ("Growth was 20 percent sign", "Growth was 20%"),
    ("Tom ampersand Jerry", "Tom & Jerry"),
    ("Wait em dash really", "Wait—really"),
    ("file underscore name", "file_name"),
    ("and forward slash or", "and/or"),
    ("Note semicolon later", "Note; later"),
    ("Time press colon now", "Time: now"),
    ("A short period of time", "A short period of time"),
    ("Not a comma here", "Not a comma here"),
    ("He waited ellipsis", "He waited..."),
])
def test_symbols(ed, box, phrase, expected):
    say(ed, phrase)
    assert box.text == expected


def test_capital_after_spoken_question_mark(ed, box):
    say(ed, "Ready question mark yes we are")
    assert box.text == "Ready? Yes we are"


@pytest.mark.parametrize("phrase, expected", [
    ("Hello comma world period", "Hello, world."),
    ("Hello period.", "Hello."),
    ("well hyphen known", "well-known"),
    ("2 plus 2 equals 4", "2 + 2 = 4"),
    ("6 times 7", "6 * 7"),
    ("I called three times", "I called three times"),
    ("john dot smith", "john.smith"),
    ("Big news hashtag launch", "Big news #launch"),
])
def test_everyday_words_need_say_punctuation(phrase, expected):
    e, b = _fresh(spoken_punct=True)
    say(e, phrase)
    assert b.text == expected


def test_whisper_period_swapped_for_question_mark(ed, box):
    say(ed, "Is this right.", "question mark")
    assert box.text == "Is this right?"


def test_ellipsis_from_whisper_survives(ed, box):
    say(ed, "Well...")
    assert box.text == "Well..."


# --- fixing mistakes ----------------------------------------------------------------
def test_scratch_that_and_variants(ed, box):
    say(ed, "Keep this.", "Drop this.", "Scratch that.", "Then this.")
    assert box.text == "Keep this. Then this."
    for cmd in ["Delete that.", "CRATCH THAT!", "Remove this.", "Scrap that"]:
        e, b = _fresh()
        say(e, "One.", "Two.", cmd)
        assert b.text == "One.", cmd


def test_scratch_twice_and_restore(ed, box):
    say(ed, "One.", "Two.", "Three.", "Scratch that twice.")
    assert box.text == "One."
    say(ed, "Restore that.")
    assert box.text == "One. Two."
    say(ed, "Restore that.")
    assert box.text == "One. Two. Three."


def test_undo_that_reverses_last_change(ed, box):
    say(ed, "The plan is ready.", "Uppercase that.")
    assert box.text == "THE PLAN IS READY."
    say(ed, "Undo that.")
    assert box.text == "The plan is ready."
    say(ed, "Scratch that.", "Undo that.")
    assert box.text == "The plan is ready."


def test_scratch_with_nothing(ed, box):
    kind, _ = say(ed, "Scratch that.")
    assert kind == "warn" and box.text == ""


def test_delete_last_words(ed, box):
    say(ed, "The numbers look really good.", "Delete last two words.")
    assert box.text == "The numbers look "
    say(ed, "great.")
    assert box.text == "The numbers look great."


def test_backspace_times(ed, box):
    say(ed, "Hello there", "Backspace 3 times")
    assert box.text == "Hello th"


# --- selecting and editing ------------------------------------------------------------
def test_select_that_then_bold(ed, box):
    say(ed, "Intro.", "The quarterly report is attached.", "Select that.")
    assert box.selected_text() == "The quarterly report is attached."
    say(ed, "Bold that.")
    assert box.formatted == [("b", "The quarterly report is attached.")]


def test_keep_talking_after_bold_doesnt_overwrite(ed, box):
    say(ed, "Can you review it by Friday?", "Bold that.", "Italicize that.", "Thanks.")
    assert box.text == "Can you review it by Friday? Thanks."
    assert box.formatted == [("b", "Can you review it by Friday?"), ("i", "Can you review it by Friday?")]


def test_select_then_bold_then_italic_chains(ed, box):
    say(ed, "Revenue grew in March.", "Select revenue.", "Bold that.", "Underline that.")
    assert box.formatted == [("b", "Revenue"), ("u", "Revenue")]


def test_bold_that_without_selecting_uses_last_phrase(ed, box):
    say(ed, "First.", "Second part.", "Italicize that.")
    assert box.formatted == [("i", "Second part.")]


def test_select_phrase_and_replace_by_talking(ed, box):
    say(ed, "The report is late. Send it today.")
    say(ed, "Select late.")
    assert box.selected_text() == "late"
    say(ed, "Ready!")
    assert box.text == "The report is ready. Send it today."


def test_select_phrase_ignores_case_and_punctuation(ed, box):
    say(ed, "Thanks, John. See you Friday.", "select john see")
    assert box.selected_text() == "John. See"


def test_select_phrase_not_found_is_just_dictation(ed, box):
    say(ed, "Hi team.", "Select the best candidate.")
    assert box.text == "Hi team. Select the best candidate."


def test_bold_phrase(ed, box):
    say(ed, "Revenue grew in March and April.", "Bold march and april")
    assert box.formatted == [("b", "March and April")]


def test_select_sentences_backwards(ed, box):
    say(ed, "One is first. Two is second. Three is third.")
    say(ed, "Select previous sentence.")
    assert box.selected_text() == "Three is third."
    say(ed, "Select previous sentence.")
    assert box.selected_text() == "Two is second."
    say(ed, "Select sentence.")
    assert box.selected_text() == "Two is second."
    say(ed, "Select previous sentence.")
    assert box.selected_text() == "One is first."
    kind, _ = say(ed, "Select previous sentence.")
    assert kind == "warn"


def test_select_paragraph(ed, box):
    say(ed, "Para one here. New paragraph. Para two here.")
    say(ed, "Select paragraph.")
    assert box.selected_text() == "Para two here."
    say(ed, "Select previous paragraph.")
    assert box.selected_text() == "Para one here."


def test_capitalize_then_scratch_removes_whole_phrase(ed, box):
    say(ed, "Done.", "Notes:", "the big launch", "Capitalize that.")
    assert box.text == "Done. Notes: The big launch"
    say(ed, "Scratch that.")
    assert box.text == "Done. Notes:"


def test_case_commands(ed, box):
    say(ed, "Done.", "the big launch", "Capitalize that.")
    assert box.text == "Done. The big launch"
    say(ed, "Title case that.")
    assert box.text == "Done. The Big Launch"
    say(ed, "Lowercase that.")
    assert box.text == "Done. the big launch"


def test_case_on_text_you_selected_yourself(ed, box):
    box.text, box.caret, box.anchor = "make this loud", 14, 10
    say(ed, "Uppercase that.")
    assert box.text == "make this LOUD"


def test_typing_or_clicking_forgets_session(ed, box):
    say(ed, "Hello.")
    ed.reset()  # what a click does
    say(ed, "Scratch that.")
    assert box.text == "Hello."


def test_select_line_and_delete_line(ed, box):
    say(ed, "First line. New line. Second line.")
    say(ed, "Delete line.")
    assert box.text == "First line.\n"


# --- writing helpers ----------------------------------------------------------------
def test_spell_and_case_words(ed, box):
    say(ed, "My name is", "spell capital bravo oscar bravo")
    assert box.text == "My name is Bob"
    e, b = _fresh()
    say(e, "Spell B-O-B.")
    assert b.text == "bob"
    e, b = _fresh()
    say(e, "Contact", "all caps nasa", "uppercase john")
    assert b.text == "Contact NASA John"


def test_caps_and_title_lock(ed, box):
    say(ed, "Caps lock on.", "this is loud.", "Caps lock off.", "quiet now.")
    assert box.text == "THIS IS LOUD. Quiet now."
    assert "mode:caps" in ed.ui_events and ed.ui_events[-1] == "mode:none"
    e, b = _fresh()
    say(e, "Enable title lock.", "the grand budapest hotel")
    assert b.text == "The Grand Budapest Hotel"


def test_add_space(ed, box):
    say(ed, "a", "add space", "b")
    assert box.text == "a b"


# --- keys, shortcuts, apps ------------------------------------------------------------
def test_press_enter_inline_and_alone(ed, box):
    say(ed, "See you soon press enter")
    assert box.text == "See you soon\n"
    say(ed, "next one")
    assert box.text == "See you soon\nNext one"


def test_shortcuts_are_sent(ed, box):
    say(ed, "Press control shift T.")
    say(ed, "Press Ctrl+Alt+Delete.")
    say(ed, "Press escape.")
    say(ed, "press f5")
    assert box.pressed == ["ctrl+shift+t", "ctrl+alt+delete", "esc", "f5"]


def test_named_shortcuts(ed, box):
    say(ed, "Some text here.")
    say(ed, "Press select all.")
    assert box.selected_text() == "Some text here."
    say(ed, "press copy")
    assert box.clipboard == "Some text here."


def test_open_sites_and_apps(ed):
    say(ed, "Open Google.", "Press YouTube", "open bbc dot co dot uk", "Press Word.")
    assert ed.system.urls == ["https://www.google.com", "https://www.youtube.com", "https://bbc.co.uk"]
    assert ed.system.apps == ["word"]


def test_ui_commands(ed):
    say(ed, "Press settings.", "Press help.", "Stop listening.")
    assert ed.ui_events == ["settings", "help", "stop"]


def test_ordinary_sentences_are_not_commands(ed, box):
    say(ed, "Press the button twice.", "Open the door.", "Select a winner.")
    assert box.text == "Press the button twice. Open the door. Select a winner."


# --- parser details --------------------------------------------------------------------
def test_parser_mac_uses_command_key():
    assert parse("press copy", mac=True).arg == (("cmd",), "c")
    assert parse("press redo", mac=True).arg == (("cmd", "shift"), "z")
    assert parse("press redo", mac=False).arg == (("ctrl",), "y")


def test_parser_sound_alike_letters():
    assert parse("Press control see.", mac=False).arg == (("ctrl",), "c")
    assert spell("alpha x ray capital zulu") == "axZ"


def _fresh(spoken_punct=False):
    from conftest import FakeSystem, TextBox
    from voicetype.editor import Editor

    b = TextBox()
    return Editor(b, commands=True, spoken_punct=spoken_punct, system=FakeSystem(), mac=False), b


def test_kiswahili_and_sheng():
    from voicetype.commands import parse
    from voicetype.formatting import render, tokenize

    for phrase in ("tuma", "Tuma hiyo.", "sendi", "send hio", "tuma ujumbe", "send it"):
        c = parse(phrase)
        assert c and c.action == "keys" and c.arg == ((), "enter"), phrase
    assert parse("futa hiyo").action == "scratch"
    assert parse("acha kusikiliza").arg == "stop"
    assert parse("tuma pesa kwa mama") is None  # a sentence, not a command
    assert tokenize("habari yako alama ya kuuliza mstari mpya poa", spoken_punct=True) == [
        ("text", "habari yako", None), ("sym", "?", "close"), ("break", "\n", None), ("text", "poa", None)]
    assert render(tokenize("sawa koma tutaonana nukta", spoken_punct=True), cap=True) == [("text", "Sawa, tutaonana.")]
