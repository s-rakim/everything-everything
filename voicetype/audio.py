"""Microphone capture and silence-based utterance splitting."""

import threading
import time
import wave
from collections import deque

import numpy as np

SAMPLE_RATE = 16000
BLOCK = 480  # 30 ms at 16 kHz


class Endpointer:
    """Collects audio blocks and emits one array per spoken phrase.

    A phrase ends after `silence_ms` of quiet, or when it runs past `max_s`.
    The noise floor is tracked while idle, so a hissy mic or a fan in the
    room does not keep the recorder stuck "on".
    """

    def __init__(self, silence_ms=700, min_ms=200, max_s=25, threshold=0.012, preroll_ms=300):
        block_ms = 1000 * BLOCK / SAMPLE_RATE
        self.silence_blocks = max(1, round(silence_ms / block_ms))
        self.min_speech_blocks = max(1, round(min_ms / block_ms))
        self.max_blocks = round(max_s * 1000 / block_ms)
        self.base_threshold = threshold
        self.noise = 0.0
        self._pre = deque(maxlen=max(1, round(preroll_ms / block_ms)))
        self._reset()

    def _reset(self):
        self._buf = []
        self._quiet = 0
        self._voiced = 0
        self._speaking = False

    def feed(self, block):
        block = np.array(block, dtype=np.float32).reshape(-1)  # our own copy: callers may reuse theirs
        rms = float(np.sqrt(np.mean(block * block))) if block.size else 0.0
        loud = rms > max(self.base_threshold, self.noise * 3)

        if not self._speaking:
            self._pre.append(block)
            if loud:
                self._speaking = True
                self._buf = list(self._pre)
                self._pre.clear()
                self._quiet = 0
                self._voiced = 1
            else:
                self.noise = 0.95 * self.noise + 0.05 * rms
            return []

        self._buf.append(block)
        self._quiet = 0 if loud else self._quiet + 1
        self._voiced += loud
        if self._quiet >= self.silence_blocks or len(self._buf) >= self.max_blocks:
            audio = self._finish()
            return [audio] if audio is not None else []
        return []

    @property
    def trailing_quiet_ms(self):
        """How long it's been quiet since the last loud block of the current phrase."""
        return self._quiet * 1000 * BLOCK / SAMPLE_RATE if self._speaking else 0.0

    def snapshot(self):
        """The phrase so far while someone is still talking (for the live preview), else None."""
        if not self._speaking:
            return None
        blocks = list(self._buf)  # the audio thread keeps appending; a copy is enough
        return np.concatenate(blocks) if blocks else None

    def flush(self):
        """Return whatever is buffered (used when recording stops)."""
        if not self._speaking:
            return None
        return self._finish()

    def _finish(self):
        blocks, quiet, voiced = self._buf, self._quiet, self._voiced
        self._reset()
        if voiced < self.min_speech_blocks:
            return None
        keep = len(blocks) - max(0, quiet - 3)  # leave a little trailing silence
        return np.concatenate(blocks[:keep])


def beep(freq, ms=80):
    """Short tone so you can hear when dictation switches on and off."""
    try:
        import sounddevice as sd

        t = np.arange(int(SAMPLE_RATE * ms / 1000)) / SAMPLE_RATE
        tone = (0.2 * np.sin(2 * np.pi * freq * t) * np.hanning(t.size)).astype(np.float32)
        sd.play(tone, SAMPLE_RATE)
        sd.wait()
    except Exception:
        pass


def read_wav(path):
    """16 kHz mono 16-bit WAV -> float32 samples."""
    with wave.open(str(path)) as w:
        if w.getframerate() != SAMPLE_RATE or w.getnchannels() != 1 or w.getsampwidth() != 2:
            raise ValueError(f"{path}: needs 16 kHz mono 16-bit audio")
        return np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768


class FakeMic:
    """Stands in for the microphone in tests and on build machines (VOICETYPE_FAKE_MIC=file.wav):
    plays the recording once in real time, then sends silence until it's stopped."""

    def __init__(self, path, callback):
        self.audio = read_wav(path)
        self.callback = callback
        self.name = f"test recording ({path})"
        self._halt = threading.Event()
        self._thread = None

    def start(self):
        self._thread = threading.Thread(target=self._play, daemon=True)
        self._thread.start()

    def _play(self):
        started, sent, pos = time.monotonic(), 0, 0
        while not self._halt.is_set():
            block = self.audio[pos:pos + BLOCK]
            pos += BLOCK
            if block.size < BLOCK:
                block = np.pad(block, (0, BLOCK - block.size))
            self.callback(block.reshape(-1, 1), BLOCK, None, None)
            sent += 1
            wait = started + sent * BLOCK / SAMPLE_RATE - time.monotonic()
            if wait > 0:
                self._halt.wait(wait)

    def stop(self):
        self._halt.set()
        if self._thread and self._thread is not threading.current_thread():
            self._thread.join(timeout=1)

    def close(self):
        pass
