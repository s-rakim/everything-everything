import sys

import numpy as np

from voicetype import engine as eng


def test_auto_uses_cpu_without_cuda_libraries(monkeypatch):
    monkeypatch.setattr(eng, "CUDA_LIBS", {sys.platform: ["definitely-not-a-real-cuda-lib-1234"]})
    assert eng.pick_device("auto") == "cpu"
    assert eng.pick_device("cuda") == "cuda"


def test_model_sizes_for_progress():
    assert eng.model_mb("small.en") == eng.model_mb("small") == 484
    assert eng.model_mb("something-else") is None


def test_av_is_stubbed_when_missing(monkeypatch):
    monkeypatch.setitem(sys.modules, "av", None)  # makes "import av" fail like in the slim build
    cls = eng.whisper_model_class()
    assert cls.__name__ == "WhisperModel"
    assert sys.modules["av"] is not None


class Seg:
    def __init__(self, text):
        self.text, self.no_speech_prob, self.avg_logprob = text, 0.0, -0.2


class GpuModel:
    def transcribe(self, audio, **kw):
        raise RuntimeError("Library cublas64_12.dll is not found or cannot be loaded")


class CpuModel:
    def transcribe(self, audio, **kw):
        return iter([Seg(" hello there")]), None


def test_gpu_failure_mid_transcription_falls_back_to_cpu(monkeypatch):
    e = eng.Engine("tiny.en")
    e.model, e.active_device = GpuModel(), "cuda"
    opened = []

    def fake_open(local_only, device=None):
        opened.append(device)
        return CpuModel(), "cpu"

    monkeypatch.setattr(e, "_open", fake_open)
    assert e.transcribe(np.zeros(1600, np.float32)) == "hello there"
    assert opened == ["cpu"] and e.active_device == "cpu"


def test_cpu_errors_are_not_swallowed(monkeypatch):
    e = eng.Engine("tiny.en")
    e.model, e.active_device = GpuModel(), "cpu"
    try:
        e.transcribe(np.zeros(1600, np.float32))
    except RuntimeError:
        return
    raise AssertionError("expected the error to reach the caller")


def test_broken_gpu_is_caught_at_load(monkeypatch):
    e = eng.Engine("tiny.en")
    monkeypatch.setattr(e, "_open", lambda local_only, device=None:
                        (GpuModel(), "cuda") if device is None else (CpuModel(), "cpu"))
    e.load(on_status=lambda m: None)
    assert e.active_device == "cpu"


def test_beam_search_where_it_pays():
    seen = []

    class Model:
        def transcribe(self, audio, **kw):
            seen.append(kw["beam_size"])
            return iter([Seg(" hi")]), None

    for name in ("small.en", "tiny.en", "base"):
        e = eng.Engine(name)
        e.model = Model()
        for device in ("cpu", "cuda"):
            e.active_device = device
            e.transcribe(np.zeros(1600, np.float32))
            e.preview(np.zeros(1600, np.float32))
    assert seen == [1, 1, 5, 1] + [5, 1, 5, 1] * 2
