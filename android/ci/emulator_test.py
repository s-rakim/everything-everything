"""Tries VoiceType on an Android emulator. CI runs this once the emulator has booted.

The emulator has no microphone worth talking to, so phrases are handed to the bubble as
if they'd been heard (the bubble service isn't exported: only VoiceType itself, or adb
running as root like here, can do that). A small chat app stands in for WhatsApp, and
its text box reports every change to the log, which is how the checks read it.

    python3 android/ci/emulator_test.py --apk app-release.apk --pad testpad-debug.apk --out shots
"""

import argparse
import json
import shlex
import subprocess
import sys
import time
from pathlib import Path

PKG = "io.github.srakim.voicetype"
PAD = "io.github.srakim.voicetype.testpad"
OUT = Path("shots")
results = []


class Failed(Exception):
    pass


def adb(*args, check=True, timeout=120, binary=False):
    r = subprocess.run(["adb", *args], capture_output=True, timeout=timeout)
    if check and r.returncode != 0:
        raise Failed(f"adb {' '.join(args)}: {(r.stderr or r.stdout).decode(errors='replace').strip()}")
    return r.stdout if binary else r.stdout.decode(errors="replace")


def sh(cmd, check=True):
    return adb("shell", cmd, check=check)


def wait(fn, timeout, what):
    end = time.time() + timeout
    while True:
        value = fn()
        if value:
            return value
        if time.time() > end:
            raise Failed(f"Gave up waiting for {what} after {timeout} s")
        time.sleep(0.5)


def shot(name):
    (OUT / f"{name}.png").write_bytes(adb("exec-out", "screencap", "-p", binary=True))


def check(name, ok, detail=""):
    results.append({"check": name, "ok": bool(ok), "detail": detail})
    print(f"  [{'ok' if ok else 'FAIL'}] {name}{': ' + detail if detail else ''}", flush=True)
    if not ok:
        raise Failed(f"{name}: {detail}")


def pad_log():
    """What the chat app has reported, oldest first: ('box', text) and ('sent', text)."""
    out = []
    for line in adb("logcat", "-d", "-v", "raw", "-s", "VTPad:I").splitlines():
        for kind in ("box", "sent"):
            if line.startswith(f"{kind}: ") or line == f"{kind}:":
                out.append((kind, line[len(kind) + 2:].replace("\\n", "\n")))
    return out


def box_text():
    boxes = [text for kind, text in pad_log() if kind == "box"]
    return boxes[-1] if boxes else None


def say(phrase):
    """Hand VoiceType a phrase as if the recogniser had just heard it."""
    sh(f"am start-foreground-service -n {PKG}/.BubbleService --es say {shlex.quote(phrase)}")


def say_and_expect(phrase, expected, what):
    say(phrase)
    try:
        wait(lambda: box_text() == expected, 15, f"{expected!r} in the text box")
    finally:
        check(what, box_text() == expected, f"said {phrase!r}, the box holds {box_text()!r}")


def bubble(action):
    sh(f"am start-foreground-service -n {PKG}/.BubbleService --es do {action}")


def main():
    global OUT
    ap = argparse.ArgumentParser()
    ap.add_argument("--apk", required=True)
    ap.add_argument("--pad", required=True)
    ap.add_argument("--out", default="shots")
    a = ap.parse_args()
    OUT = Path(a.out)
    OUT.mkdir(parents=True, exist_ok=True)

    ok = False
    try:
        adb("wait-for-device")
        wait(lambda: sh("getprop sys.boot_completed", check=False).strip() == "1", 300, "the emulator to boot")
        adb("root")
        time.sleep(2)
        adb("wait-for-device")
        wait(lambda: sh("id -u", check=False).strip() == "0", 60, "adb to run as root")
        print(f"Android {sh('getprop ro.build.version.release').strip()}, "
              f"{sh('wm size').strip().split(': ')[-1]}", flush=True)

        print("Installing", flush=True)
        adb("install", "-r", "-g", a.apk, timeout=300)
        adb("install", "-r", a.pad, timeout=300)
        sh(f"appops set {PKG} SYSTEM_ALERT_WINDOW allow")
        sh(f"settings put secure enabled_accessibility_services {PKG}/{PKG}.TypingService")
        sh("settings put secure accessibility_enabled 1")
        wait(lambda: "TypingService" in sh("dumpsys accessibility", check=False), 30, "typing to switch on")

        print("Home screen", flush=True)
        sh(f"am start -W -n {PKG}/.MainActivity")
        time.sleep(4)
        shot("1-home")

        print("The bubble, over a chat app", flush=True)
        sh(f"am start-foreground-service -n {PKG}/.BubbleService")
        time.sleep(2)
        sh(f"am start -W -n {PAD}/.PadActivity")
        time.sleep(3)
        adb("logcat", "-c")
        shot("2-bubble")

        say_and_expect("hello from the emulator", "Hello from the emulator", "Dictating types into the chat box")
        time.sleep(1)
        shot("3-typed")

        say_and_expect("scratch that", "", "\"Scratch that\" takes it back out")
        say_and_expect("is it working question mark", "Is it working?", "Spoken punctuation")
        say("send it")
        wait(lambda: ("sent", "Is it working?") in pad_log(), 15, "the message to be sent")
        check("\"Send it\" presses Send", box_text() == "", f"box holds {box_text()!r} afterwards")
        time.sleep(1)
        shot("4-sent")

        print("The control panel", flush=True)
        bubble("panel")
        time.sleep(2)
        shot("5-panel")

        bubble("start")  # no recogniser on the emulator image, so this shows the bubble's error state
        time.sleep(3)
        shot("6-start")
        ok = True
    except Exception as exc:
        print(f"\nFAILED: {type(exc).__name__}: {exc}", flush=True)
        try:
            shot("failed")
        except Exception:
            pass
    finally:
        try:
            log = adb("logcat", "-d", "-v", "time", check=False)
            (OUT / "logcat.txt").write_text(log, encoding="utf-8")
            mine = [line for line in log.splitlines() if "voicetype" in line.lower() or "VTPad" in line]
            print("\nFrom the log:\n  " + "\n  ".join(mine[-60:]))
        except Exception as err:
            print(f"(couldn't read the log: {err})")
        (OUT / "emulator.json").write_text(json.dumps({"ok": ok, "checks": results}, indent=2), encoding="utf-8")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
