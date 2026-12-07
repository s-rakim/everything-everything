# VoiceType

Talk instead of typing. Press a shortcut, say what you want written, and the words show up wherever your cursor is: Google Docs, Microsoft Word, Notepad, WhatsApp, Gmail, Slack, a web form, anything.

Speech recognition runs on your own computer (OpenAI's Whisper model via faster-whisper), so it works with no internet and nothing you say leaves your machine.

![bar](docs/bar.png)

## Install

You need Python 3.9 or newer ([python.org](https://www.python.org/downloads/); on Windows tick "Add python.exe to PATH" during setup).

1. Download this repo (green **Code** button → **Download ZIP**) and unzip it, or `git clone` it.
2. Open a terminal in the folder and run:

   ```
   python install.py
   ```

   Add `--autostart` if you want VoiceType to open every time you log in.

3. Open **VoiceType** from your desktop (on a Mac it's in your Applications folder).

The installer downloads the speech model once (about 480 MB). After that you can unplug from the internet for good.

## Using it

1. Click into the place you want to write: a Google Doc, a Word document, a WhatsApp chat.
2. Press **Ctrl+Alt+Space** (the bar turns red and starts listening).
3. Talk normally. Every time you pause, that phrase gets written in.
4. Press **Ctrl+Alt+Space** again to stop.

The little bar at the top of the screen shows what's going on. It never takes focus away from your document, so you can leave it there. Drag it anywhere you like, or hide it with **–**. It keeps running in the system tray and the shortcut still works.

### Things you can say

| Say | What happens |
|---|---|
| "new line" | starts a new line |
| "new paragraph" | blank line, new paragraph |
| "scratch that" / "delete that" | removes the last phrase you said |
| "press enter" / "send message" | presses Enter, handy for sending a WhatsApp message |

Punctuation is added automatically. If you'd rather say "comma" and "period" out loud, turn that on in Settings.

### Settings

Click the sliders icon on the bar. You can change:

- **Microphone**
- **Shortcut**: click the box and press the keys you want. Or switch to *hold to talk* so it only listens while the keys are down.
- **Language**: English plus about 90 others, or detect automatically
- **Accuracy**: Fast, Balanced, Accurate (default), Best. Bigger models are more accurate but slower on older PCs.
- **How text goes in**: paste (default, works almost everywhere) or type key by key, for the odd app that blocks pasting

## If something doesn't work

**Mac:** it needs two permissions. *Microphone* and *Accessibility* (the second lets it press keys for you). Go to System Settings → Privacy & Security, turn both on for VoiceType (or for Python / Terminal), then reopen it. The default shortcut uses Control+Option+Space, which macOS sometimes takes for switching keyboard languages. If nothing happens, pick another shortcut in Settings.

**Windows:** it can't type into programs that were started "as administrator" unless VoiceType is too. Everything else is fine.

**Linux:** needs `libportaudio2` and `xclip` (`sudo apt install libportaudio2 xclip`). Works on X11. On Wayland, global shortcuts and typing into other apps are restricted, so log in with the "Xorg" session.

**Words come out wrong:** move to Accuracy → Best if your computer can handle it, speak a little closer to the mic, and check the right microphone is selected. Names and jargon come out better if you run it with `--prompt "Kowalski, Nguyen, Acme Corp"`.

**It types in the wrong place:** text goes wherever your cursor is when each phrase finishes. Click where you want it before you start talking.

**Picks up background noise:** raise `--threshold` (default 0.012) a bit, e.g. `--threshold 0.03`.

Logs are in `~/.voicetype/voicetype.log`.

## Command line

Everything in Settings can also be set when launching it:

```
voicetype --help
voicetype --no-ui                 # no bar, just the console
voicetype --mode hold --hotkey "<f9>"
voicetype --model small --language es
voicetype --list-devices
voicetype --download --model medium.en
```

## Development

```
pip install -e ".[dev]"
pytest
```

The code is small. `voicetype/audio.py` splits mic audio into phrases at pauses, `engine.py` runs Whisper, `formatting.py` handles spacing, capitals and voice commands, `output.py` pastes into the focused window, `overlay.py` is the bar, settings and tray.

## License

MIT
