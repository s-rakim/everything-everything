"""Builds VoiceType as a standalone app (no Python needed) and, on Windows,
wraps it in VoiceType-Setup-<version>.exe.

    pip install -e ".[build]"
    python packaging/build.py                    # ~50 MB installer; the app fetches its model on first run
    python packaging/build.py --model small.en   # bundle the model too (~500 MB, offline from the start)

Output: dist/VoiceType/ (the app) and, on Windows, dist/VoiceType-Setup-<version>.exe
"""

import argparse
import os
import shutil
import struct
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HERE = ROOT / "packaging"
BUILD = ROOT / "build"
DIST = ROOT / "dist"
APP = DIST / "VoiceType"
WIN = sys.platform == "win32"

# Qt pieces PyInstaller drags in that a widgets-only app never loads.
PRUNE = [
    "**/opengl32sw.dll",                 # software OpenGL fallback, 20 MB; the bar is drawn without OpenGL
    "**/PySide6/translations",           # Qt's own UI translations
    "**/PySide6/Qt/translations",
    "**/PySide6/qml",
    "**/*Qt6Quick*", "**/*Qt6Qml*", "**/*Qt6Pdf*", "**/*Qt6VirtualKeyboard*",
    "**/plugins/imageformats/*qpdf*",
    "**/plugins/platforminputcontexts/*virtualkeyboard*",
]
SPEECH_FILES = ["config.json", "model.bin", "tokenizer.json", "vocabulary.*", "preprocessor_config.json"]
MAC = sys.platform == "darwin"

sys.path.insert(0, str(ROOT))
from voicetype import __version__  # noqa: E402


def step(msg):
    print(f"\n==> {msg}", flush=True)


def make_icon():
    """Multi-size .ico of the VoiceType mic, drawn with Qt."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6 import QtCore, QtGui, QtWidgets

    from voicetype.overlay import COLORS, mic_icon

    QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    icon = mic_icon(COLORS["idle"], 256)
    images = []
    for size in (16, 24, 32, 48, 64, 128, 256):
        buf = QtCore.QBuffer()
        buf.open(QtCore.QIODevice.WriteOnly)
        icon.pixmap(size, size).toImage().save(buf, "PNG")
        images.append((size, bytes(buf.data())))
    # .ico = header + one directory entry per size + PNG data
    out = bytearray(struct.pack("<HHH", 0, 1, len(images)))
    offset = 6 + 16 * len(images)
    for size, png in images:
        dim = 0 if size >= 256 else size
        out += struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(png), offset)
        offset += len(png)
    for _, png in images:
        out += png
    BUILD.mkdir(exist_ok=True)
    path = BUILD / "voicetype.ico"
    path.write_bytes(out)
    return path


def pyinstaller(icon):
    import PyInstaller.__main__

    backend = "_win32" if WIN else "_darwin" if MAC else "_xorg"
    args = [
        str(HERE / "entry.py"),
        "--name", "VoiceType",
        "--noconfirm", "--clean", "--onedir",
        "--distpath", str(DIST), "--workpath", str(BUILD / "pyi"), "--specpath", str(BUILD),
        "--paths", str(ROOT),
        "--collect-data", "voicetype",
        "--collect-data", "faster_whisper",   # the voice-activity model
        "--collect-all", "ctranslate2",       # Whisper's engine and its DLLs
        "--hidden-import", f"pynput.keyboard.{backend}",
        "--hidden-import", f"pynput.mouse.{backend}",
        "--hidden-import", "PySide6.QtSvg",
        "--exclude-module", "tkinter",
        "--exclude-module", "matplotlib",
        "--exclude-module", "torch",
        "--exclude-module", "IPython",
        "--exclude-module", "pytest",
        "--exclude-module", "pandas",
        "--exclude-module", "PIL",
        "--exclude-module", "cryptography",
        "--exclude-module", "scipy",
        "--exclude-module", "piper",
        "--exclude-module", "av",            # only decodes audio files; we feed raw mic samples (saves ~19 MB)
        "--exclude-module", "hf_xet",        # optional download accelerator; plain HTTPS works fine (saves ~11 MB)
    ]
    if WIN or MAC:
        args += ["--windowed", "--icon", str(icon)]
    if WIN:
        args += ["--version-file", str(write_version_file())]
    PyInstaller.__main__.run(args)


def write_version_file():
    nums = tuple(int(x) for x in __version__.split(".")) + (0,) * (4 - len(__version__.split(".")))
    path = BUILD / "version_info.txt"
    path.write_text(f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={nums}, prodvers={nums}, mask=0x3f, flags=0x0, OS=0x40004,
                    fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[StringFileInfo([StringTable('040904B0', [
      StringStruct('CompanyName', 's-rakim'),
      StringStruct('FileDescription', 'VoiceType - offline dictation'),
      StringStruct('FileVersion', '{__version__}'),
      StringStruct('InternalName', 'VoiceType'),
      StringStruct('OriginalFilename', 'VoiceType.exe'),
      StringStruct('ProductName', 'VoiceType'),
      StringStruct('ProductVersion', '{__version__}')])]),
        VarFileInfo([VarStruct('Translation', [1033, 1200])])]
)
""", encoding="utf-8")
    return path


def folder_mb(path):
    return sum(f.stat().st_size for f in Path(path).rglob("*") if f.is_file() and not f.is_symlink()) / 1e6


def prune(app):
    saved = 0.0
    for pattern in PRUNE:
        for path in list(app.glob(pattern)):
            if not path.exists():
                continue
            if path.is_dir():
                saved += folder_mb(path)
                shutil.rmtree(path)
            else:
                saved += path.stat().st_size / 1e6
                path.unlink()
    return saved


def fetch_model(name, target, source=None):
    if (target / "model.bin").is_file():
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    if source:
        shutil.copytree(source, target)
    else:
        from huggingface_hub import snapshot_download

        snapshot_download(f"Systran/faster-whisper-{name}", local_dir=target, allow_patterns=SPEECH_FILES)
    return target


def find_iscc():
    for candidate in [shutil.which("iscc"), shutil.which("ISCC"),
                      r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe", r"C:\Program Files\Inno Setup 6\ISCC.exe"]:
        if candidate and Path(candidate).exists():
            return candidate
    return None


def installer(icon, model):
    iscc = find_iscc()
    if not iscc:
        sys.exit("Inno Setup isn't installed. Get it from jrsoftware.org (or: choco install innosetup), then rerun.")
    subprocess.run([iscc, f"/DAppVersion={__version__}", f"/DSourceDir={APP}", f"/DOutputDir={DIST}",
                    f"/DIconFile={icon}", f"/DModelName={model or 'none'}", str(HERE / "voicetype.iss")],
                   check=True)
    return DIST / f"VoiceType-Setup-{__version__}.exe"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", help="bundle this speech model so it works offline from the very first run "
                                     "(the installer grows by the model's size)")
    ap.add_argument("--model-from", help="copy the bundled model from this folder instead of downloading it")
    ap.add_argument("--test-model", default="tiny.en",
                    help="model used only to check the build works when none is bundled (default: %(default)s)")
    ap.add_argument("--no-installer", action="store_true", help="skip the Windows installer")
    a = ap.parse_args()

    step(f"Building VoiceType {__version__}")
    icon = make_icon()
    pyinstaller(icon)
    step("Trimming parts of Qt the app never loads")
    print(f"  removed {prune(APP):.0f} MB; app folder is now {folder_mb(APP):.0f} MB")

    model = a.model
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
    if model:
        step(f"Bundling the '{model}' speech model so it works offline from the first run")
        print(f"  {fetch_model(model, APP / 'models' / model, a.model_from)}")
    else:
        # Nothing bundled: borrow a small model for the self-test only, kept outside the app.
        test_dir = BUILD / "testmodels"
        fetch_model(a.test_model, test_dir / a.test_model)
        env["VOICETYPE_BUNDLED_MODELS"] = str(test_dir)

    step("Checking the built app works")
    exe = APP / ("VoiceType.exe" if WIN else "VoiceType")
    report = BUILD / "selftest.json"
    cmd = [str(exe), "--self-test", str(report), "--model", model or a.test_model]
    code = subprocess.run(cmd, env=env, timeout=600).returncode
    print(report.read_text() if report.exists() else "(no report written)")
    if code != 0 and not os.environ.get("VOICETYPE_ALLOW_SELFTEST_FAIL"):
        sys.exit(f"Self-test failed (exit {code}).")

    if WIN and not a.no_installer:
        step("Making the installer")
        out = installer(icon, model)
        print(f"\nDone: {out}  ({out.stat().st_size / 1e6:.0f} MB)")
    else:
        print(f"\nDone: {APP}")


if __name__ == "__main__":
    main()
