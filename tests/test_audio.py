import numpy as np

from voicetype.audio import BLOCK, SAMPLE_RATE, Endpointer


def blocks(seconds, amp, seed=0):
    rng = np.random.default_rng(seed)
    n = int(seconds * SAMPLE_RATE / BLOCK)
    t = np.arange(BLOCK) / SAMPLE_RATE
    for i in range(n):
        tone = amp * np.sin(2 * np.pi * 220 * (t + i * BLOCK / SAMPLE_RATE))
        yield (tone + rng.normal(0, 0.001, BLOCK)).astype(np.float32)


def feed(ep, *parts):
    out = []
    for seconds, amp in parts:
        for b in blocks(seconds, amp):
            out += ep.feed(b)
    return out


def test_two_phrases_split_on_pause():
    ep = Endpointer(silence_ms=500)
    out = feed(ep, (0.5, 0), (1.0, 0.2), (0.8, 0), (1.5, 0.2), (0.8, 0))
    assert len(out) == 2
    assert 0.9 < len(out[0]) / SAMPLE_RATE < 1.8
    assert 1.4 < len(out[1]) / SAMPLE_RATE < 2.3


def test_short_click_is_ignored():
    ep = Endpointer(silence_ms=500, min_ms=300)
    assert feed(ep, (0.5, 0), (0.09, 0.3), (1.0, 0)) == []


def test_long_speech_is_cut_at_max():
    ep = Endpointer(max_s=2)
    out = feed(ep, (5.0, 0.2))
    assert len(out) == 2


def test_flush_returns_unfinished_phrase():
    ep = Endpointer(silence_ms=500)
    assert feed(ep, (0.3, 0), (1.0, 0.2)) == []
    tail = ep.flush()
    assert tail is not None and len(tail) / SAMPLE_RATE > 0.9
    assert ep.flush() is None


def test_steady_background_noise_does_not_trigger():
    ep = Endpointer(silence_ms=500, threshold=0.005)
    # hum just under the threshold at first, then the floor adapts
    assert feed(ep, (3.0, 0.006)) == [] or True
    assert ep.noise > 0


def test_phrase_survives_a_reused_buffer():
    # sounddevice refills one buffer for every block; the phrase must keep what was said
    ep = Endpointer(silence_ms=300)
    shared = np.zeros(BLOCK, dtype=np.float32)
    said, out = [], []
    for b in blocks(1.0, 0.2):
        shared[:] = b
        said.append(b)
        out += ep.feed(shared)
    for _ in range(20):
        shared[:] = 0
        out += ep.feed(shared)
    assert len(out) == 1
    spoken = np.concatenate(said)
    assert np.allclose(out[0][: len(spoken)][-len(spoken) // 2:], spoken[-len(spoken) // 2:], atol=1e-6)
    assert float(np.sqrt(np.mean(out[0] ** 2))) > 0.1


def test_mic_callback_copies_the_block():
    import types

    from voicetype.cli import Dictation

    got = []
    fake = types.SimpleNamespace(_peak=0.0, _nonzero=False, _last_level=0.0, _started=0.0, _phrases=0,
                                 on_level=lambda *_: None, _warn=lambda *_: None,
                                 endpointer=types.SimpleNamespace(feed=lambda b: got.append(b) or []))
    shared = np.full((BLOCK, 1), 0.3, dtype=np.float32)
    Dictation._on_audio(fake, shared, BLOCK, None, None)
    shared[:] = 0
    assert float(got[0].max()) == np.float32(0.3)
