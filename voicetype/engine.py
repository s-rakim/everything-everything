"""Local Whisper transcription via faster-whisper. No network after the first model download."""

import os
import sys
import threading
import types
from pathlib import Path

DEFAULT_MODELS_DIR = Path.home() / ".voicetype" / "models"

# Approximate download sizes, for the progress message on first run.
MODEL_MB = {"tiny": 75, "base": 145, "small": 484, "medium": 1530,
            "large-v2": 3090, "large-v3": 3090, "large-v3-turbo": 1620, "turbo": 1620}

# What a GPU run needs besides the NVIDIA driver. The engine doesn't ship these
# (they're over 1 GB), so most PCs with an NVIDIA card don't have them.
CUDA_LIBS = {
    "win32": ["cublas64_12.dll", "cublasLt64_12.dll", "cudnn_ops64_9.dll", "cudnn_cnn64_9.dll"],
    "linux": ["libcublas.so.12", "libcublasLt.so.12", "libcudnn_ops.so.9", "libcudnn_cnn.so.9"],
}


class DownloadFailed(RuntimeError):
    """The model isn't on this computer and couldn't be fetched (no internet, or offline mode)."""


def model_mb(name):
    return MODEL_MB.get(name[:-3] if name.endswith(".en") else name)


def bundled_models_dir():
    """A "models" folder next to the app (an older installer put one there) or set by env."""
    if os.environ.get("VOICETYPE_BUNDLED_MODELS"):
        return Path(os.environ["VOICETYPE_BUNDLED_MODELS"])
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent / "models"
    return None


def bundled_model(name):
    base = bundled_models_dir()
    if base and (base / name / "model.bin").is_file():
        return base / name
    return None


def whisper_model_class():
    # faster-whisper imports PyAV at the top, but only uses it to decode audio
    # files. We hand it raw mic samples, so the standalone app leaves PyAV out.
    try:
        import av  # noqa: F401
    except ImportError:
        sys.modules["av"] = types.ModuleType("av")
    from faster_whisper import WhisperModel

    return WhisperModel


def cuda_ready():
    """An NVIDIA GPU is present *and* the CUDA libraries Whisper needs will load.

    Checking the libraries matters: with only the driver installed, the model
    loads on the GPU fine and then every transcription fails (or the missing
    cuDNN kills the process outright)."""
    libs = CUDA_LIBS.get(sys.platform)
    if not libs:
        return False
    try:
        import ctranslate2

        if ctranslate2.get_cuda_device_count() < 1:
            return False
    except Exception:
        return False
    import ctypes

    for name in libs:
        try:
            if sys.platform == "win32":
                ctypes.WinDLL(name, winmode=0)
            else:
                ctypes.CDLL(name)
        except OSError:
            return False
    return True


def pick_device(device):
    if device == "auto":
        return "cuda" if cuda_ready() else "cpu"
    return device


class Engine:
    def __init__(self, model="small.en", device="auto", compute_type="int8",
                 language=None, models_dir=None, offline=False, prompt=None):
        self.model_name = model
        self.device = device
        self.compute_type = compute_type
        self.language = "en" if (language is None and model.endswith(".en")) else language
        self.models_dir = str(models_dir or DEFAULT_MODELS_DIR)
        self.offline = offline
        self.prompt = prompt
        self.model = None
        self.active_device = None
        self.hotwords = None  # personal dictionary words, as a hint

    def is_downloaded(self):
        try:
            self._open(local_only=True, device="cpu")
            return True
        except Exception:
            return False

    def _open(self, local_only, device=None):
        WhisperModel = whisper_model_class()
        shipped = bundled_model(self.model_name)
        source = str(shipped) if shipped else self.model_name
        kwargs = dict(compute_type=self.compute_type, download_root=self.models_dir,
                      local_files_only=local_only or bool(shipped))
        device = device or pick_device(self.device)
        try:
            return WhisperModel(source, device=device, **kwargs), device
        except Exception:
            if device == "cpu" or self.device == "cuda":
                raise
            return WhisperModel(source, device="cpu", **kwargs), "cpu"

    def load(self, on_status=print):
        os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")
        if self.offline:
            os.environ["HF_HUB_OFFLINE"] = "1"
        try:
            self.model, self.active_device = self._open(local_only=True)
        except Exception:
            if self.offline:
                raise DownloadFailed(
                    f"Model '{self.model_name}' isn't downloaded yet. "
                    f"Run once with internet: voicetype --download --model {self.model_name}"
                )
            self._download(on_status)
        if self.active_device == "cuda":
            self._check_gpu()

    def _download(self, on_status):
        total = model_mb(self.model_name)
        size = f"about {total} MB" if total else "a few hundred MB"
        on_status(f"Downloading the speech model ({size}). One time only, needs internet.")
        done = threading.Event()
        watcher = threading.Thread(target=self._report_progress, args=(on_status, total, done), daemon=True)
        watcher.start()
        try:
            self.model, self.active_device = self._open(local_only=False)
        except Exception as exc:
            raise DownloadFailed(f"Couldn't download the speech model. Check your internet and try again. ({exc})")
        finally:
            done.set()
            watcher.join(timeout=2)

    def _report_progress(self, on_status, total, done):
        root = Path(self.models_dir)
        while not done.wait(0.7):
            got = 0
            for folder in root.glob(f"models--*{self.model_name}"):
                for f in folder.rglob("*"):
                    try:
                        if f.is_file() and not f.is_symlink():
                            got += f.stat().st_size
                    except OSError:
                        pass
            mb = got / 1e6
            if mb < 1 or done.is_set():
                continue
            if total:
                pct = min(99, int(100 * mb / total))
                on_status(f"Downloading the speech model: {pct}% ({mb:.0f} of {total} MB). One time only.")
            else:
                on_status(f"Downloading the speech model: {mb:.0f} MB so far. One time only.")

    def _check_gpu(self):
        """Run one tiny transcription so a broken GPU setup shows up now, not mid-sentence."""
        try:
            import numpy as np

            self._run(np.zeros(16000, dtype=np.float32), quick=True)
        except Exception as exc:
            print(f"[gpu] {exc}; using the CPU instead", file=sys.stderr)
            self._use_cpu()

    def _use_cpu(self):
        self.model = None
        self.model, self.active_device = self._open(local_only=True, device="cpu")

    def _run(self, audio, quick=False):
        segments, _ = self.model.transcribe(
            audio,
            language=self.language,
            beam_size=1 if quick or not self._beam_pays() else 5,
            vad_filter=not quick,
            condition_on_previous_text=False,
            initial_prompt=self.prompt,
            hotwords=self.hotwords or None,
        )
        parts = []
        for seg in segments:
            # Whisper invents "Thank you." on near-silence; drop low-confidence non-speech.
            if seg.no_speech_prob > 0.6 and seg.avg_logprob < -1.0:
                continue
            parts.append(seg.text.strip())
        return " ".join(p for p in parts if p)

    def _beam_pays(self):
        """Beam search tries five readings instead of taking the first. On a graphics card it's
        nearly free; for the Fast and Balanced models it's cheap and they need it (greedy tiny.en
        heard "speech engine" as "speed-changing"). On Accurate and up, run on the processor, it
        costs about a third more time for the same words in almost every phrase."""
        name = (self.model_name or "").lower()
        return self.active_device == "cuda" or "tiny" in name or "base" in name

    def transcribe(self, audio):
        return self._safely(audio, quick=False)

    def preview(self, audio):
        """Fast, rougher pass over a phrase that's still being spoken, for the live text on the bar."""
        return self._safely(audio, quick=True)

    def _safely(self, audio, quick):
        try:
            return self._run(audio, quick)
        except RuntimeError as exc:
            if self.active_device != "cuda":
                raise
            print(f"[gpu] {exc}; switching to the CPU", file=sys.stderr)
            self._use_cpu()
            return self._run(audio, quick)
