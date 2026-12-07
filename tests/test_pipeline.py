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
