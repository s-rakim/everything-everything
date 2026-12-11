"""Builds the Windows app and its installer.

    pip install -e ".[build]"
    python packaging/build.py                    # the app fetches its speech model on first run
    python packaging/build.py --model small.en   # bundle the model too (~500 MB, offline from the start)

Three parts go into dist/VoiceType/:
    VoiceType.exe   the app you see: the bar, the tray, the settings windows (Rust + TypeScript)
    engine/         the speech engine it runs in the background (Python, frozen with PyInstaller)
and on Windows the lot is wrapped in dist/VoiceType-Setup-<version>.exe (Inno Setup).

Needs Python, Node 20+ and Rust. On Windows also Inno Setup 6.
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HERE = ROOT / "packaging"
BUILD = ROOT / "build"
DIST = ROOT / "dist"
APP = DIST / "VoiceType"
UI = ROOT / "ui"
SHELL = ROOT / "desktop" / "src-tauri"
ICON = SHELL / "icons" / "icon.ico"
WIN = sys.platform == "win32"
MAC = sys.platform == "darwin"
EXE = ".exe" if WIN else ""
SPEECH_FILES = ["config.json", "model.bin", "tokenizer.json", "vocabulary.*", "preprocessor_config.json"]
# Microsoft's small "evergreen" WebView2 installer. Windows 10/11 nearly always have WebView2
# already; the installer only runs this on PCs that don't.
WEBVIEW2 = "https://go.microsoft.com/fwlink/p/?LinkId=2124703"

sys.path.insert(0, str(ROOT))
from voicetype import __version__  # noqa: E402


def step(msg):
    print(f"\n==> {msg}", flush=True)


def run(cmd, cwd=None, **kw):
    cmd = [str(c) for c in cmd]
    print("  $ " + " ".join(cmd), flush=True)
    cmd[0] = shutil.which(cmd[0]) or cmd[0]  # finds npm.cmd and friends on Windows
    subprocess.run(cmd, cwd=cwd, check=True, **kw)


def check_versions():
    """Everything that carries a version number has to agree before anything gets built."""
    found = {
        "voicetype/__init__.py": __version__,
        "pyproject.toml": re.search(r'^version\s*=\s*"([^"]+)"', (ROOT / "pyproject.toml").read_text(), re.M)[1],
        "desktop/src-tauri/Cargo.toml": re.search(r'^version\s*=\s*"([^"]+)"', (SHELL / "Cargo.toml").read_text(), re.M)[1],
        "desktop/src-tauri/tauri.conf.json": json.loads((SHELL / "tauri.conf.json").read_text())["version"],
    }
    if len(set(found.values())) != 1:
        sys.exit("Version numbers don't match:\n" + "\n".join(f"  {k}: {v}" for k, v in found.items()))


# --- the speech engine -------------------------------------------------------------------

def engine():
    """The Python side, frozen into engine/voicetype-engine[.exe]. It's a console program: the
    app starts it with no window and talks to it over stdin/stdout."""
    import PyInstaller.__main__

    backend = "_win32" if WIN else "_darwin" if MAC else "_xorg"
    args = [
        str(HERE / "entry.py"),
        "--name", "voicetype-engine",
        "--noconfirm", "--clean", "--onedir", "--console",
        "--distpath", str(BUILD / "engine-dist"), "--workpath", str(BUILD / "pyi"), "--specpath", str(BUILD),
        "--paths", str(ROOT),
        "--collect-data", "voicetype",
        "--collect-data", "faster_whisper",
        "--collect-all", "ctranslate2",       # Whisper's engine and its DLLs
        "--hidden-import", f"pynput.keyboard.{backend}",
        "--hidden-import", f"pynput.mouse.{backend}",
    ]
    for module in ["tkinter", "matplotlib", "torch", "IPython", "pytest", "pandas", "PIL", "cryptography",
                   "scipy", "piper", "PySide6", "PyQt5", "PyQt6",
                   "av",        # only decodes audio files; the engine gets raw mic samples (~19 MB)
                   "hf_xet"]:   # optional download accelerator; plain HTTPS is fine (~11 MB)
        args += ["--exclude-module", module]
    if WIN:
        args += ["--icon", str(ICON), "--version-file", str(version_file())]
    PyInstaller.__main__.run(args)
    return BUILD / "engine-dist" / "voicetype-engine"


def version_file():
    nums = tuple(int(x) for x in __version__.split(".")) + (0,) * (4 - len(__version__.split(".")))
    path = BUILD / "version_info.txt"
    BUILD.mkdir(exist_ok=True)
    path.write_text(f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={nums}, prodvers={nums}, mask=0x3f, flags=0x0, OS=0x40004,
                    fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[StringFileInfo([StringTable('040904B0', [
      StringStruct('CompanyName', 's-rakim'),
      StringStruct('FileDescription', 'VoiceType speech engine'),
      StringStruct('FileVersion', '{__version__}'),
      StringStruct('InternalName', 'voicetype-engine'),
      StringStruct('OriginalFilename', 'voicetype-engine.exe'),
      StringStruct('ProductName', 'VoiceType'),
      StringStruct('ProductVersion', '{__version__}')])]),
        VarFileInfo([VarStruct('Translation', [1033, 1200])])]
)
""", encoding="utf-8")
    return path


# --- the app around it -------------------------------------------------------------------

def screens():
    """The bar and the settings windows (TypeScript), bundled into desktop/dist for the shell to embed."""
    if not (UI / "node_modules").is_dir():
        run(["npm", "ci", "--no-audit", "--no-fund"], cwd=UI)
    run(["npx", "tsc", "--noEmit", "-p", "."], cwd=UI)
    run(["node", "build.mjs", "desktop"], cwd=UI)


def shell():
    """VoiceType.exe itself (Rust, Tauri). The screens are compiled into it."""
    run(["cargo", "build", "--release", "--locked"], cwd=SHELL)
    return SHELL / "target" / "release" / f"voicetype{EXE}"


def assemble(shell_exe, engine_dir):
    if APP.exists():
        shutil.rmtree(APP)
    APP.mkdir(parents=True)
    shutil.copy2(shell_exe, APP / f"VoiceType{EXE}")
    shutil.copytree(engine_dir, APP / "engine")


def folder_mb(path):
    return sum(f.stat().st_size for f in Path(path).rglob("*") if f.is_file() and not f.is_symlink()) / 1e6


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


# --- the installer -----------------------------------------------------------------------

def webview2_bootstrapper():
    path = BUILD / "MicrosoftEdgeWebview2Setup.exe"
    if not path.is_file():
        with urllib.request.urlopen(WEBVIEW2, timeout=60) as r:
            path.write_bytes(r.read())
    return path


def find_iscc():
    for candidate in [shutil.which("iscc"), shutil.which("ISCC"),
                      r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe", r"C:\Program Files\Inno Setup 6\ISCC.exe"]:
        if candidate and Path(candidate).exists():
            return candidate
    return None


def installer(model):
    iscc = find_iscc()
    if not iscc:
        sys.exit("Inno Setup isn't installed. Get it from jrsoftware.org (or: choco install innosetup), then rerun.")
    run([iscc, f"/DAppVersion={__version__}", f"/DSourceDir={APP}", f"/DOutputDir={DIST}",
         f"/DIconFile={ICON}", f"/DModelName={model or 'none'}", f"/DWebView2={webview2_bootstrapper()}",
         HERE / "voicetype.iss"])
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

    check_versions()
    step(f"Building VoiceType {__version__}")
    step("Speech engine (Python)")
    engine_dir = engine()
    step("Screens (TypeScript)")
    screens()
    step("App (Rust)")
    shell_exe = shell()
    assemble(shell_exe, engine_dir)
    print(f"  {APP}: app {(APP / f'VoiceType{EXE}').stat().st_size / 1e6:.1f} MB, "
          f"engine {folder_mb(APP / 'engine'):.0f} MB")

    model = a.model
    env = dict(os.environ)
    if model:
        step(f"Bundling the '{model}' speech model so it works offline from the first run")
        print(f"  {fetch_model(model, APP / 'engine' / 'models' / model, a.model_from)}")
    else:
        # Nothing bundled: borrow a small model for the self-test only, kept outside the app.
        test_dir = BUILD / "testmodels"
        fetch_model(a.test_model, test_dir / a.test_model)
        env["VOICETYPE_BUNDLED_MODELS"] = str(test_dir)

    step("Checking the built engine works")
    report = BUILD / "selftest.json"
    cmd = [APP / "engine" / f"voicetype-engine{EXE}", "--self-test", report, "--model", model or a.test_model]
    code = subprocess.run([str(c) for c in cmd], env=env, timeout=900).returncode
    print(report.read_text() if report.exists() else "(no report written)")
    if code != 0 and not os.environ.get("VOICETYPE_ALLOW_SELFTEST_FAIL"):
        sys.exit(f"Self-test failed (exit {code}).")

    if WIN and not a.no_installer:
        step("Making the installer")
        out = installer(model)
        print(f"\nDone: {out}  ({out.stat().st_size / 1e6:.0f} MB)")
    else:
        print(f"\nDone: {APP}")


if __name__ == "__main__":
    main()
