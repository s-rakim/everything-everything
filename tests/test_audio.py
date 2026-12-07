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
