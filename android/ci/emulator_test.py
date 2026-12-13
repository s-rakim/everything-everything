"""Tries VoiceType on an Android emulator. CI runs this once the emulator has booted.

The emulator has no microphone worth talking to, so phrases are handed to the bubble as
if they'd been heard (the bubble service isn't exported: only VoiceType itself, or adb
running as root like here, can do that). A small chat app stands in for WhatsApp, and
its text box reports every change to the log, which is how the checks read it.

CI emulators are slow, so every step waits for the thing it needs (the typing service
connected, the bubble on screen, the chat box focused) rather than for a fixed time.
They're also flaky just after boot: the launcher or System UI can stop responding, and
the "isn't responding" dialog then sits on top of everything and keeps the focus. The
script turns those dialogs off and, if one got in first, closes the stuck app.

    python3 android/ci/emulator_test.py --apk app-release.apk --pad testpad-debug.apk --out shots
"""

import argparse
import json
import re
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
    look = time.time() + 5
    while True:
        value = fn()
        if value:
            return value
        if time.time() > end:
            raise Failed(f"Gave up waiting for {what} after {timeout} s")
        if time.time() > look:
            clear_stuck_dialog()
            look = time.time() + 5
        time.sleep(0.5)


def stuck_dialog():
    """The process whose "isn't responding" or "keeps stopping" dialog has the focus, if any."""
    for line in sh("dumpsys window", check=False).splitlines():
        line = line.strip()
        if line.startswith("mCurrentFocus="):
            for title in ("Application Not Responding: ", "Application Error: "):
                if title in line:
                    return line.split(title, 1)[1].rstrip("}").strip()
    return None


def clear_stuck_dialog():
    """Kill the emulator's own stuck app; the system closes its dialog when the process dies.
    Our two apps get no such help: if one of them is stuck, that's a real failure."""
    name = stuck_dialog()
    if not name:
        return
    if name.split(":")[0] in (PKG, PAD):
        raise Failed(f"{name} stopped responding")
    print(f"    ({name} stopped responding and its dialog took the focus, closing it)", flush=True)
    sh(f"kill -9 $(pidof {shlex.quote(name)})", check=False)


def shot(name):
    (OUT / f"{name}.png").write_bytes(adb("exec-out", "screencap", "-p", binary=True))


def check(name, ok, detail=""):
    results.append({"check": name, "ok": bool(ok), "detail": detail})
    print(f"  [{'ok' if ok else 'FAIL'}] {name}{': ' + detail if detail else ''}", flush=True)
    if not ok:
        raise Failed(f"{name}: {detail}")


def log(tag):
    """Everything logged under this tag so far, oldest first."""
    return adb("logcat", "-d", "-v", "raw", "-s", f"{tag}:I", check=False).splitlines()


def pad_log():
    """What the chat app has reported: ('box', text), ('sent', text), ('focus', ...), ('window', ...)."""
    out = []
    for line in log("VTPad"):
        kind, sep, rest = line.partition(":")
        if sep and kind in ("box", "sent", "focus", "window"):
            out.append((kind, rest[1:].replace("\\n", "\n") if rest.startswith(" ") else rest))
    return out


def box_text():
    boxes = [text for kind, text in pad_log() if kind == "box"]
    return boxes[-1] if boxes else None


def said(text):
    return any(line.strip() == text for line in log("VoiceType"))


def say(phrase):
    """Hand VoiceType a phrase as if the recogniser had just heard it."""
    sh(f"am start-foreground-service -n {PKG}/.BubbleService --es say {shlex.quote(phrase)}")


def say_and_expect(phrase, expected, what, tries=1):
    for attempt in range(tries):
        before = log("VoiceType").count("no text box has the cursor")
        say(phrase)
        try:
            wait(lambda: box_text() == expected or log("VoiceType").count("no text box has the cursor") > before,
                 20, f"{expected!r} in the text box")
        except Failed:
            break
        if box_text() == expected or attempt == tries - 1:
            break
        print("    (the chat box didn't have the cursor yet, trying again)", flush=True)
        time.sleep(3)
    check(what, box_text() == expected, f"said {phrase!r}, the box holds {box_text()!r}")


def add_contact(name, number, nickname=None):
    """Saves a contact on the emulator, the way the Contacts app would."""
    sh("content insert --uri content://com.android.contacts/raw_contacts "
       "--bind account_type:n: --bind account_name:n:")
    ids = [int(x) for x in re.findall(r"_id=(\d+)", sh(
        "content query --uri content://com.android.contacts/raw_contacts --projection _id"))]
    raw = max(ids)

    def row(mime, *binds):
        extra = " ".join(f"--bind {shlex.quote(b)}" for b in binds)
        sh(f"content insert --uri content://com.android.contacts/data --bind raw_contact_id:i:{raw} "
           f"--bind mimetype:s:vnd.android.cursor.item/{mime} {extra}")

    row("name", f"data1:s:{name}")
    row("phone_v2", f"data1:s:{number}", "data2:i:2")
    if nickname:
        row("nickname", f"data1:s:{nickname}")


def count(text):
    return sum(1 for line in log("VoiceType") if line.strip() == text)


def count_in(text):
    return sum(1 for line in log("VoiceType") if text in line)


def prefs_file():
    return sh(f"cat /data/data/{PKG}/shared_prefs/voicetype.xml", check=False)


def bubble(action):
    sh(f"am start-foreground-service -n {PKG}/.BubbleService --es do {action}")


def resumed():
    lines = sh("dumpsys activity activities", check=False).splitlines()
    return " ".join(line.strip() for line in lines if "ResumedActivity" in line)


def start_activity(component, what):
    print(f"    {sh(f'am start -W -n {component}').strip().replace(chr(10), ' | ')}", flush=True)
    try:
        wait(lambda: component in resumed(), 30, what)
    except Failed:
        print(f"    resumed now: {resumed()}")
        raise


def main():
    global OUT
    ap = argparse.ArgumentParser()
    ap.add_argument("--apk", required=True)
    ap.add_argument("--pad", required=True)
    ap.add_argument("--out", default="shots")
    ap.add_argument("--tiny", help="a tiny model file, to check the model runner works on the phone")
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
        # An app that stops responding gets closed quietly instead of covering the screen
        # with a dialog. The log still records it, and it's printed at the end.
        sh("settings put global hide_error_dialogs 1", check=False)
        adb("logcat", "-G", "16M", check=False)
        adb("logcat", "-c", check=False)
        print(f"Android {sh('getprop ro.build.version.release').strip()}, "
              f"{sh('wm size').strip().split(': ')[-1]}", flush=True)

        print("Installing", flush=True)
        adb("install", "-r", "-g", a.apk, timeout=300)
        adb("install", "-r", a.pad, timeout=300)
        sh(f"appops set {PKG} SYSTEM_ALERT_WINDOW allow")
        sh(f"settings put secure enabled_accessibility_services {PKG}/{PKG}.TypingService")
        sh("settings put secure accessibility_enabled 1")
        wait(lambda: said("typing service connected"), 60, "VoiceType's typing service to connect")
        check("Typing switches on", True)

        print("Home screen", flush=True)
        start_activity(f"{PKG}/.MainActivity", "VoiceType's home screen")
        time.sleep(4)  # its page draws in a WebView
        shot("1-home")
        check("VoiceType's home screen opens", PKG + "/.MainActivity" in resumed())
        sh(f"am start -n {PKG}/.MainActivity --es section languages")
        time.sleep(4)  # the phone answers which languages it has, then the page scrolls to them
        shot("1b-languages")

        print("The bubble, over a chat app", flush=True)
        sh(f"am start-foreground-service -n {PKG}/.BubbleService")
        wait(lambda: said("bubble shown"), 30, "the bubble")
        start_activity(f"{PAD}/.PadActivity", "the chat app")
        wait(lambda: ("focus", "true") in pad_log() and ("window", "true") in pad_log(), 30,
             "the chat box to get the cursor")
        time.sleep(3)
        shot("2-bubble")

        say_and_expect("hello from the emulator", "Hello from the emulator", "Dictating types into the chat box",
                       tries=3)
        time.sleep(1)
        shot("3-typed")

        say_and_expect("scratch that", "", "\"Scratch that\" takes it back out")
        say_and_expect("is it working question mark", "Is it working?", "Spoken punctuation")
        say("send it")
        wait(lambda: ("sent", "Is it working?") in pad_log(), 20, "the message to be sent")
        check("\"Send it\" presses Send", box_text() == "", f"box holds {box_text()!r} afterwards")
        time.sleep(1)
        shot("4-sent")

        print("Asking VoiceType", flush=True)
        # dictation that sounds like an instruction stays dictation without "VoiceType" in front
        say_and_expect("call mom later", "Call mom later", "\"call mom later\" is typed, not obeyed")
        say_and_expect("scratch that", "", "and scratched again")

        say("voicetype take a note buy milk and eggs")
        wait(lambda: "buy milk and eggs" in prefs_file(), 20, "the note to be saved")
        check("\"VoiceType, take a note…\" saves a note, \"and\" included", True)
        check("Notes stay out of the chat box", box_text() == "", f"box holds {box_text()!r}")

        # any button by its name: the chat app's Send
        say_and_expect("tapped by name", "Tapped by name", "Typed a message to send")
        say("voicetype send")
        wait(lambda: ("sent", "Tapped by name") in pad_log(), 20, "Send to be tapped by name")
        check("\"VoiceType, send\" taps the Send button by its name", True)

        print("Private apps and screens", flush=True)
        # a password box: nothing is typed, whatever is said
        focused = pad_log().count(("focus", "true"))
        sh(f"am start -W -S -n {PAD}/.PadActivity --ez password true")
        wait(lambda: pad_log().count(("focus", "true")) > focused, 30, "the password box to get the cursor")
        time.sleep(2)
        kept = count_in("kept out of a private box")
        boxes = len([1 for kind, _ in pad_log() if kind == "box"])
        say("one two three four")
        wait(lambda: count_in("kept out of a private box") > kept, 20, "VoiceType to keep out of the password box")
        time.sleep(1)
        check("Nothing is typed into a password box",
              len([1 for kind, _ in pad_log() if kind == "box"]) == boxes, "the box changed")
        shot("9-password")

        # "VoiceType, keep out of this app": the chat app joins the private list
        focused = pad_log().count(("focus", "true"))
        sh(f"am start -W -S -n {PAD}/.PadActivity")
        wait(lambda: pad_log().count(("focus", "true")) > focused, 30, "the chat box to get the cursor")
        time.sleep(2)
        say("voicetype keep out of this app")
        wait(lambda: PAD in prefs_file(), 20, "the chat app to be made private")
        check("\"VoiceType, keep out of this app\" makes the app private", True)
        kept = count_in("kept out of a private box")
        say("this should not appear")
        wait(lambda: count_in("kept out of a private box") > kept, 20, "VoiceType to keep out of the private app")
        check("Nothing is typed into an app on the private list", box_text() in (None, ""), f"box holds {box_text()!r}")
        say("voicetype you can use this app again")
        wait(lambda: PAD not in prefs_file(), 20, "the chat app to come off the private list")
        say_and_expect("allowed again", "Allowed again", "Typing works again once it's off the list", tries=2)
        say_and_expect("scratch that", "", "and scratched")

        if a.tiny and Path(a.tiny).exists():
            print("The model runner", flush=True)
            uid = sh(f"stat -c %u /data/data/{PKG}").strip()
            adb("push", a.tiny, "/data/local/tmp/tiny.gguf")
            dest = f"/data/data/{PKG}/no_backup/tiny.gguf"
            sh(f"mkdir -p /data/data/{PKG}/no_backup && cp /data/local/tmp/tiny.gguf {dest} && "
               f"chown {uid}:{uid} {dest} && chmod 600 {dest} && restorecon -F {dest}")
            sh(f"am start-foreground-service -n {PKG}/.BubbleService --es llmtest {dest}")
            wait(lambda: said("model runner ok") or said("model runner failed"), 120, "the model runner")
            check("The model runner loads a model and writes with it", said("model runner ok"))
            sh(f"rm -f {dest}")
        else:
            print("    (no tiny model to check the model runner with)", flush=True)

        # contacts saved with emoji: the heart is ignored, and an emoji-only name is found by nickname
        add_contact("Mom \u2764\ufe0f", "0712345678")
        add_contact("\U0001f495\U0001f495", "0722000111", nickname="Babe")
        add_contact("John Kamau", "0733000222")

        placed = count("phone call placed")
        say("voicetype call mom")
        wait(lambda: count("phone call placed") > placed, 40, "the call to Mom")
        check("\"VoiceType, call Mom\" finds \"Mom \u2764\ufe0f\" and calls", True)
        time.sleep(3)
        shot("7-calling")
        sh("input keyevent KEYCODE_ENDCALL", check=False)
        time.sleep(3)

        placed = count("phone call placed")
        asked = count("assistant: call")
        say("voicetype call babe")
        wait(lambda: count("assistant: call") > asked, 20, "VoiceType to take the call request")
        say("stop")
        time.sleep(10)
        check("\"Stop\" during the countdown cancels the call", count("phone call placed") == placed)

        say("voicetype ring babe")
        wait(lambda: count("phone call placed") > placed, 40, "the call to Babe")
        check("An emoji-only contact is found by its nickname", True)
        sh("input keyevent KEYCODE_ENDCALL", check=False)
        time.sleep(3)

        sh(f"am start -n {PKG}/.MainActivity --es section assistant")
        time.sleep(4)
        shot("8-notes")
        sh(f"am start -n {PKG}/.MainActivity --es section helper")
        time.sleep(3)
        shot("10-understanding")
        sh(f"am start -n {PKG}/.MainActivity --es section private")
        time.sleep(3)
        shot("11-private-apps")

        print("The control panel", flush=True)
        bubble("panel")
        time.sleep(3)
        shot("5-panel")

        bubble("start")  # no recogniser on the emulator image, so this shows the bubble's error state
        time.sleep(4)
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
            full = adb("logcat", "-d", "-v", "time", check=False)
            (OUT / "logcat.txt").write_text(full, encoding="utf-8")
            print("\nVoiceType's log:\n  " + "\n  ".join(log("VoiceType")[-40:]))
            print("Chat app's log:\n  " + "\n  ".join(log("VTPad")[-20:]))
            stuck = [line for line in full.splitlines() if " ANR in " in line]
            if stuck:
                print("Apps that stopped responding:\n  " + "\n  ".join(stuck))
            crashes = adb("logcat", "-d", "-b", "crash", check=False).strip()
            if crashes:
                print("Crashes:\n" + crashes[-4000:])
        except Exception as err:
            print(f"(couldn't read the log: {err})")
        (OUT / "emulator.json").write_text(json.dumps({"ok": ok, "checks": results}, indent=2), encoding="utf-8")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
