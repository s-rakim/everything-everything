"""One-time setup for VoiceType from source (Mac, Linux, or Windows without the installer).

    python install.py              # set up, download the speech model, add a desktop icon
    python install.py --autostart  # same, and start VoiceType when you log in

It sets up the speech engine (Python) and, if Rust and Node.js are installed, builds the
app around it: the floating bar, the tray icon and the settings windows. Without them
VoiceType still works from a terminal window.

Needs internet this one time. After that VoiceType works fully offline.
"""

import argparse
import ctypes.util
import os
import shutil
import subprocess
import sys
import textwrap
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV = ROOT / ".venv"
SHELL = ROOT / "desktop" / "src-tauri"
WIN = sys.platform == "win32"
MAC = sys.platform == "darwin"


def step(msg):
    print(f"\n==> {msg}")


def venv_python(gui=False):
    if WIN:
        return VENV / "Scripts" / ("pythonw.exe" if gui else "python.exe")
    return VENV / "bin" / "python"


def run(*cmd, cwd=None):
    cmd = [str(c) for c in cmd]
    cmd[0] = shutil.which(cmd[0]) or cmd[0]  # npm is npm.cmd on Windows
    subprocess.run(cmd, check=True, cwd=cwd)


def check_python():
    if sys.version_info < (3, 9):
        sys.exit(f"VoiceType needs Python 3.9 or newer. You have {sys.version.split()[0]}.")


def check_linux_tools():
    if sys.platform != "linux":
        return
    missing = []
    if not ctypes.util.find_library("portaudio"):
        missing.append("libportaudio2")
    if not (shutil.which("xclip") or shutil.which("xsel") or shutil.which("wl-copy")):
        missing.append("xclip")
    if missing:
        print("  Missing system packages: " + " ".join(missing))
        print("  On Ubuntu/Debian/Mint:  sudo apt install " + " ".join(missing))
    if os.environ.get("XDG_SESSION_TYPE") == "wayland":
        print("  Heads up: you're on Wayland. Global shortcuts and typing into other apps only work")
        print("  in X11 apps there. Pick 'Ubuntu on Xorg' (or similar) on the login screen for full support.")


def install_packages():
    if not venv_python().exists():
        step("Creating a private Python environment in .venv")
        venv.create(VENV, with_pip=True)
    step("Installing VoiceType and its parts (a few minutes the first time)")
    run(venv_python(), "-m", "pip", "install", "--upgrade", "pip", "-q")
    run(venv_python(), "-m", "pip", "install", "-e", ROOT, "-q")


def download_model(model):
    step(f"Downloading the speech model '{model}' so it works offline")
    run(venv_python(), "-m", "voicetype", "--download", "--model", model)
    if model != "small.en":
        import json

        cfg = Path.home() / ".voicetype" / "config.json"
        data = json.loads(cfg.read_text()) if cfg.exists() else {}
        data["model"] = model
        cfg.parent.mkdir(parents=True, exist_ok=True)
        cfg.write_text(json.dumps(data, indent=2))


def build_app():
    """The bar, tray and settings windows: Rust + TypeScript. Returns the program, or None."""
    missing = [tool for tool in ("cargo", "node", "npm") if not shutil.which(tool)]
    if missing:
        print(f"\n  Skipping the floating bar: it needs Rust (rustup.rs) and Node.js (nodejs.org),"
              f" and {', '.join(missing)} isn't installed. Install them and run this again to get it.")
        return None
    step("Building the VoiceType app: the bar, tray icon and settings (a few minutes the first time)")
    try:
        run("npm", "ci", "--no-audit", "--no-fund", cwd=ROOT / "ui")
        run("node", "build.mjs", "desktop", cwd=ROOT / "ui")
        run("cargo", "build", "--release", "--locked", cwd=SHELL)
    except subprocess.CalledProcessError:
        print("\n  Couldn't build the floating bar (see above). VoiceType still works from a terminal.")
        if sys.platform == "linux":
            print("  On Ubuntu/Debian it needs: sudo apt install libwebkit2gtk-4.1-dev "
                  "libayatana-appindicator3-dev librsvg2-dev")
        return None
    return SHELL / "target" / "release" / ("voicetype.exe" if WIN else "voicetype")


def desktop_dir():
    if WIN:
        try:
            out = subprocess.run(["powershell", "-NoProfile", "-Command",
                                  "[Environment]::GetFolderPath('Desktop')"],
                                 capture_output=True, text=True, check=True).stdout.strip()
            if out:
                return Path(out)
        except Exception:
            pass
    return Path.home() / "Desktop"


def windows_shortcut(path, app):
    target, args = (app, "") if app else (venv_python(), "-m voicetype")
    ps = (
        "$s=(New-Object -ComObject WScript.Shell).CreateShortcut('{lnk}');"
        "$s.TargetPath='{target}';$s.Arguments='{args}';"
        "$s.WorkingDirectory='{cwd}';$s.Description='VoiceType offline dictation';$s.Save()"
    ).format(lnk=str(path).replace("'", "''"), target=str(target).replace("'", "''"), args=args,
             cwd=str(ROOT).replace("'", "''"))
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=True)


def make_launchers(autostart, app):
    step("Adding a VoiceType icon")
    made = []
    if WIN:
        appdata = Path(os.environ["APPDATA"])
        start_menu = appdata / "Microsoft" / "Windows" / "Start Menu" / "Programs"
        for folder in [desktop_dir(), start_menu] + ([start_menu / "Startup"] if autostart else []):
            folder.mkdir(parents=True, exist_ok=True)
            lnk = folder / "VoiceType.lnk"
            try:
                windows_shortcut(lnk, app)
                made.append(lnk)
            except Exception as exc:
                print(f"  Couldn't create {lnk}: {exc}")
        if not made:  # PowerShell blocked: fall back to a batch file
            bat = desktop_dir() / "VoiceType.bat"
            bat.write_text(f'@start "" "{app}"\n' if app else f'@"{venv_python()}" -m voicetype\n')
            made.append(bat)

    elif MAC and not app:
        # no bar built: a double-clickable file that runs VoiceType in a Terminal window
        command = desktop_dir() / "VoiceType.command"
        command.write_text(f'#!/bin/bash\ncd "{ROOT}"\nexec "{venv_python()}" -m voicetype\n')
        command.chmod(0o755)
        made.append(command)

    elif MAC:
        bundle = Path.home() / "Applications" / "VoiceType.app"
        macos = bundle / "Contents" / "MacOS"
        macos.mkdir(parents=True, exist_ok=True)
        launcher = macos / "VoiceType"
        launcher.write_text(f'#!/bin/bash\ncd "{ROOT}"\nexec "{app}"\n')
        launcher.chmod(0o755)
        (bundle / "Contents" / "Info.plist").write_text(textwrap.dedent("""\
            <?xml version="1.0" encoding="UTF-8"?>
            <!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
            <plist version="1.0"><dict>
              <key>CFBundleName</key><string>VoiceType</string>
              <key>CFBundleIdentifier</key><string>local.voicetype</string>
              <key>CFBundleExecutable</key><string>VoiceType</string>
              <key>CFBundlePackageType</key><string>APPL</string>
              <key>LSUIElement</key><true/>
              <key>NSMicrophoneUsageDescription</key><string>VoiceType turns your speech into text on this Mac.</string>
            </dict></plist>
            """))
        made.append(bundle)
        if autostart:
            agent = Path.home() / "Library" / "LaunchAgents" / "local.voicetype.plist"
            agent.parent.mkdir(parents=True, exist_ok=True)
            agent.write_text(textwrap.dedent(f"""\
                <?xml version="1.0" encoding="UTF-8"?>
                <!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
                <plist version="1.0"><dict>
                  <key>Label</key><string>local.voicetype</string>
                  <key>ProgramArguments</key><array><string>/usr/bin/open</string><string>{bundle}</string></array>
                  <key>RunAtLoad</key><true/>
                </dict></plist>
                """))
            made.append(agent)

    else:
        entry = textwrap.dedent(f"""\
            [Desktop Entry]
            Type=Application
            Name=VoiceType
            Comment=Offline dictation into any app
            Exec={f'"{app}"' if app else f'"{venv_python()}" -m voicetype'}
            Path={ROOT}
            Icon={SHELL / "icons" / "icon.png"}
            Terminal={"false" if app else "true"}
            Categories=Utility;Accessibility;
            """)
        targets = [Path.home() / ".local" / "share" / "applications" / "voicetype.desktop"]
        if desktop_dir().is_dir():
            targets.append(desktop_dir() / "voicetype.desktop")
        if autostart:
            targets.append(Path.home() / ".config" / "autostart" / "voicetype.desktop")
        for t in targets:
            t.parent.mkdir(parents=True, exist_ok=True)
            t.write_text(entry)
            t.chmod(0o755)
            made.append(t)

    for m in made:
        print(f"  {m}")


def main():
    p = argparse.ArgumentParser(description="Set up VoiceType on this computer.")
    p.add_argument("--model", default="small.en",
                   help="tiny.en, base.en, small.en (default), medium.en; drop '.en' for other languages")
    p.add_argument("--autostart", action="store_true", help="start VoiceType when you log in")
    p.add_argument("--no-shortcut", action="store_true", help="don't add desktop/menu icons")
    args = p.parse_args()

    check_python()
    check_linux_tools()
    install_packages()
    download_model(args.model)
    app = build_app()
    if not args.no_shortcut:
        make_launchers(args.autostart, app)

    print("\nAll set. Open VoiceType from the icon on your desktop"
          + (" (or Applications on a Mac)" if MAC else "") + ".")
    print("Click into Google Docs, Word, Notepad or WhatsApp, press Ctrl+Alt+Space and talk.")
    if MAC:
        print("\nmacOS will ask for Microphone and Accessibility permission the first time. Say yes to both,")
        print("then reopen VoiceType. (System Settings > Privacy & Security if you missed the prompts.)")


if __name__ == "__main__":
    main()
