from voicetype.formatting import Formatter


def run(chunks, **kw):
    f = Formatter(**kw)
    out = ""
    for c in chunks:
        r = f.process(c)
        if r.kind == "insert":
            out += r.text
        elif r.kind == "undo":
            out = out[: len(out) - r.count]
    return out


def test_chunks_are_joined_with_spaces():
    assert run(["Hello there.", "How are you?"]) == "Hello there. How are you?"


def test_new_paragraph_and_new_line():
    assert run(["First point. New paragraph. second point."]) == "First point.\n\nSecond point."
    assert run(["Milk, new line, eggs"]) == "Milk\nEggs"


def test_command_on_its_own_chunk():
    assert run(["Dear Sam,", "New paragraph.", "thanks for the notes."]) == "Dear Sam,\n\nThanks for the notes."


def test_scratch_that_removes_last_phrase():
    assert run(["Keep this.", "Drop this.", "Scratch that.", "Then this."]) == "Keep this. Then this."


def test_scratch_that_with_nothing_to_undo():
    assert run(["Scratch that."]) == ""


def test_capitalises_after_sentence_end():
    assert run(["It works.", "and keeps going"]) == "It works. And keeps going"


def test_no_capital_mid_sentence():
    assert run(["I think", "this is fine"]) == "I think this is fine"


def test_no_space_before_punctuation_chunk():
    assert run(["Wait", "?"]) == "Wait?"


def test_spoken_punctuation_is_opt_in():
    assert run(["A short period of time"]) == "A short period of time"
    assert run(["Hello comma world period"], spoken_punct=True) == "Hello, world."
    assert run(["Is it ready question mark"], spoken_punct=True) == "Is it ready?"


def test_double_punctuation_collapses_but_ellipsis_stays():
    assert run(["Hello period."], spoken_punct=True) == "Hello."
    assert run(["Well..."]) == "Well..."


def test_commands_can_be_disabled():
    assert run(["Add a new line here."], commands=False) == "Add a new line here."


def test_empty_is_ignored():
    assert run(["", "   "]) == ""


def test_undo_variants_and_mishearings():
    for cmd in ["Delete that.", "undo that", "CRATCH THAT!", "Remove this.", "Scrap that"]:
        assert run(["One.", "Two.", cmd]) == "One.", cmd


def test_press_enter_is_a_key_not_text():
    f = Formatter()
    f.process("See you soon")
    r = f.process("Press enter.")
    assert r.kind == "key" and r.text == "enter"
    assert f.process("next line").text == "Next line"


def test_new_session_starts_clean():
    f = Formatter()
    f.process("Hello there.")
    f.reset()
    assert f.process("fresh start").text == "fresh start"
    assert f.process("Scratch that.").count == len("fresh start")
