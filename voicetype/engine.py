"""Local Whisper transcription via faster-whisper. No network after the first model download."""

import os
import sys
from pathlib import Path

DEFAULT_MODELS_DIR = Path.home() / ".voicetype" / "models"


def bundled_models_dir():
    """Models shipped inside the Windows installer live in a "models" folder next to the app."""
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

    def is_downloaded(self):
        try:
            self._open(local_only=True)
            return True
        except Exception:
            return False

    def _open(self, local_only):
        from faster_whisper import WhisperModel

        shipped = bundled_model(self.model_name)
        source = str(shipped) if shipped else self.model_name
        kwargs = dict(compute_type=self.compute_type, download_root=self.models_dir,
                      local_files_only=local_only or bool(shipped))
        try:
            return WhisperModel(source, device=self.device, **kwargs)
        except Exception:
            if self.device != "auto":
                raise
            # "auto" picks CUDA when it sees a GPU, which fails without cuDNN; CPU always works.
            return WhisperModel(source, device="cpu", **kwargs)

    def load(self, on_status=print):
        os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")
        if self.offline:
            os.environ["HF_HUB_OFFLINE"] = "1"
        try:
            self.model = self._open(local_only=True)
            return
        except Exception:
            if self.offline:
                raise RuntimeError(
                    f"Model '{self.model_name}' isn't downloaded yet. "
                    f"Run once with internet: voicetype --download --model {self.model_name}"
                )
        on_status(f"Downloading the '{self.model_name}' speech model. One time only, needs internet.")
        try:
            self.model = self._open(local_only=False)
        except Exception as exc:
            raise RuntimeError(f"Couldn't download the speech model. Check your internet and try again. ({exc})")

    def transcribe(self, audio):
        segments, _ = self.model.transcribe(
            audio,
            language=self.language,
            beam_size=5,
            vad_filter=True,
            condition_on_previous_text=False,
            initial_prompt=self.prompt,
        )
        parts = []
        for seg in segments:
            # Whisper invents "Thank you." on near-silence; drop low-confidence non-speech.
            if seg.no_speech_prob > 0.6 and seg.avg_logprob < -1.0:
                continue
            parts.append(seg.text.strip())
        return " ".join(p for p in parts if p)
