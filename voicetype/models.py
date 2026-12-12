"""The speech models on this computer: which ones are downloaded, getting and deleting them,
and which one can stand in when the model you picked isn't here and there's no internet."""

import shutil
import threading
from pathlib import Path

from .engine import DEFAULT_MODELS_DIR, DownloadFailed, bundled_models_dir, model_mb, whisper_model_class  # noqa: F401

SIZES = ["tiny", "base", "small", "medium"]  # least to most accurate
LABELS = {"tiny": "Fast", "base": "Balanced", "small": "Accurate", "medium": "Best",
          "large-v3": "Large", "turbo": "Turbo"}
KNOWN = [f"{s}{suffix}" for s in SIZES for suffix in (".en", "")] + ["large-v3", "turbo"]


def _repo(name):
    if name in ("turbo", "large-v3-turbo"):
        return "mobiuslabsgmbh/faster-whisper-large-v3-turbo"
    return f"Systran/faster-whisper-{name}"


def _cache(models_dir, name):
    return Path(models_dir or DEFAULT_MODELS_DIR) / ("models--" + _repo(name).replace("/", "--"))


def _mb(folder):
    """Size of the files a model is made of. A download cache's snapshot links to its files, so follow them."""
    snaps = [d for d in folder.glob("snapshots/*") if d.is_dir()]
    best = 0
    for d in snaps or [folder]:
        total = 0
        for f in d.rglob("*"):
            try:
                if f.is_file():
                    total += f.stat().st_size
            except OSError:
                pass
        best = max(best, total)
    return round(best / 1e6)


def _partial_mb(folder):
    """How much of a download has arrived so far (the files land in blobs/ before the snapshot links)."""
    total = 0
    for f in folder.rglob("*"):
        try:
            if f.is_file() and not f.is_symlink():
                total += f.stat().st_size
        except OSError:
            pass
    return round(total / 1e6)


def describe(name):
    size = name.removesuffix(".en")
    return f"{LABELS.get(size, size)} · {'English only' if name.endswith('.en') else 'all languages'}"


def downloaded(models_dir=None):
    """Models ready to use with no internet: [{name, label, mb, bundled}]."""
    out = []
    for name in KNOWN:
        folder = _cache(models_dir, name)
        if folder.is_dir() and any(folder.glob("snapshots/*/model.bin")):
            out.append({"name": name, "label": describe(name), "mb": _mb(folder), "bundled": False})
    base = bundled_models_dir()
    if base and base.is_dir():
        for sub in sorted(base.iterdir()):
            if (sub / "model.bin").is_file() and not any(m["name"] == sub.name for m in out):
                out.append({"name": sub.name, "label": describe(sub.name), "mb": _mb(sub), "bundled": True})
    return out


def is_downloaded(name, models_dir=None):
    return any(m["name"] == name for m in downloaded(models_dir))


def fits(name, language):
    """Can this model hear that language? English-only models only do English."""
    return language == "en" or not name.endswith(".en")


def stand_in(wanted, language, models_dir=None):
    """The downloaded model closest in accuracy to the one wanted that can do the language, or None."""
    size = wanted.removesuffix(".en")
    want_at = SIZES.index(size) if size in SIZES else len(SIZES)
    best = None
    for m in downloaded(models_dir):
        name = m["name"]
        if name == wanted or not fits(name, language):
            continue
        s = name.removesuffix(".en")
        at = SIZES.index(s) if s in SIZES else len(SIZES)
        # nearest accuracy first; on a tie the smaller (faster) one, and for English the English-only one
        key = (abs(at - want_at), at, not (language == "en" and name.endswith(".en")))
        if best is None or key < best[0]:
            best = (key, name)
    return best[1] if best else None


def delete(name, models_dir=None):
    folder = _cache(models_dir, name)
    if not folder.is_dir():
        raise FileNotFoundError(name)
    shutil.rmtree(folder)


def download(name, models_dir=None, on_progress=lambda text: None):
    """Fetch a model into the cache (needs internet). Blocks; reports progress as it goes."""
    whisper_model_class()  # lets faster_whisper import without PyAV
    from faster_whisper.utils import download_model

    total = model_mb(name)
    folder = _cache(models_dir, name)
    done = threading.Event()

    def watch():
        while not done.wait(0.7):
            got = _partial_mb(folder) if folder.is_dir() else 0
            if got >= 1:
                on_progress(f"{min(99, int(100 * got / total))}%" if total else f"{got} MB")

    t = threading.Thread(target=watch, daemon=True)
    t.start()
    try:
        download_model(name, cache_dir=str(models_dir or DEFAULT_MODELS_DIR))
    finally:
        done.set()
        t.join(timeout=2)
