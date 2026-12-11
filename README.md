# VoiceType

Talk instead of typing. Press a shortcut, say what you want written, and the words show up wherever your cursor is: Google Docs, Microsoft Word, Notepad, WhatsApp, Gmail, Slack, a web form, anything.

Speech recognition runs on your own computer (OpenAI's Whisper model via faster-whisper), so it works with no internet and nothing you say leaves your machine.

![bar](docs/bar.png)

## Install

### Windows: one click

Download **VoiceType-Setup.exe** from the [latest release](https://github.com/s-rakim/everything-everything/releases/latest) and double-click it. It's about 60 MB, needs no Python and no admin rights.

The first time it opens, it downloads its speech model (about 480 MB, once, with a progress readout on the bar). From then on it works with no internet at all. Already had 0.2.0 installed? Installing over it keeps the model that came with it, so there's nothing to download.

Windows may say "Windows protected your PC" the first time, because the installer isn't code-signed. Click **More info → Run anyway**.

### Mac, Linux, or Windows from source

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
3. Talk normally. Your words show up on the bar as you speak, and every time you pause, that phrase gets written in.
4. Press **Ctrl+Alt+Space** again to stop.

The little bar at the top of the screen shows what's going on. It never takes focus away from your document, so you can leave it there. Drag it anywhere you like, or hide it with **–**. It keeps running in the system tray and the shortcut still works.

### Things you can say

Say a command on its own, with a short pause before and after. Punctuation and symbols also work in the middle of a sentence. The full list is in the app too: say "press help", or open it from the tray or Settings.

**Writing**

| Say | What happens |
|---|---|
| "new line" · "new paragraph" | line break / blank line |
| "press enter" · "press tab" | presses the key. Enter sends a WhatsApp message |
| "spell bravo oscar bravo" · "spell capital b o b" | types the letters exactly: "bob", "Bob" |
| "uppercase john" · "all caps nasa" | types one word in that case: "John", "NASA" |
| "caps lock on" / "off" · "title lock on" / "off" | everything in CAPITALS / Every Word Capitalised until you turn it off |
| "add space" | one space |

**Punctuation and symbols**

| Say | Get |
|---|---|
| "question mark" · "exclamation mark" · "semicolon" · "press colon" | ? ! ; : |
| "open quote" … "close quote" (also single quote) | " " |
| "open paren" … "close paren" · bracket · brace · angle bracket | ( ) [ ] { } < > |
| "em dash" · "press hyphen" · "underscore" | — - _ |
| "forward slash" · "back slash" · "press pipe" | / \ \| |
| "at sign" · "hash symbol" · "dollar sign" · "percent sign" | @ # $ % |
| "ampersand" · "plus sign" · "equals sign" · "press asterisk" | & + = * |
| "press tilde" · "press caret" · "apostrophe" · "ellipsis" | ~ ^ ' ... |

Whisper already punctuates as you talk, so everyday words like "comma", "period", "colon", "dash", "dot", "hashtag" and maths between numbers ("2 plus 2 equals 4") are left as words unless you turn on **Treat everyday words as punctuation** in Settings. That way "a short period of time" stays as it is.

**Fixing mistakes**

| Say | What happens |
|---|---|
| "scratch that" · "delete that" | removes what you just said, or the selected text |
| "scratch that twice" | removes the last two phrases |
| "restore that" | puts back what you last scratched |
| "undo that" | reverses VoiceType's last change ("press undo" is the app's own undo) |
| "delete last word" · "delete last 3 words" | removes words before the cursor |
| "backspace" · "backspace 5 times" | presses Backspace |
| "delete line" · "select line" | the line the cursor is on |

**Selecting and formatting**

| Say | What happens |
|---|---|
| "select that" | selects what you just said |
| "select sentence" · "select previous sentence" | say it again to keep going back |
| "select paragraph" · "select previous paragraph" | same for paragraphs |
| "select quarterly report" | selects those words. Then just talk to replace them |
| "bold that" · "italicize that" · "underline that" · "unbold that" | formats the selection, or what you just said |
| "bold quarterly report" | finds and formats those words |
| "uppercase that" · "lowercase that" · "capitalize that" · "title case that" | changes case |
| "select all" | selects everything |

Selecting works on what you've dictated since you started talking. VoiceType doesn't read your document, so if you click somewhere or type yourself it lets go of that and won't guess. Case and format commands then work on whatever you've selected with the mouse.

**Keys, shortcuts, apps**

| Say | What happens |
|---|---|
| "press copy" · "paste" · "cut" · "undo" · "redo" · "save" · "find" · "print" · "new tab" | the usual shortcut (Ctrl on Windows/Linux, Cmd on Mac) |
| "press control shift t" · "press alt f4" · "press command c" | any key combination |
| "press escape" · "home" · "end" · "page up" · "left" · "f5" | single keys |
| "press emoji" | the emoji picker (Windows, Mac) |
| "open google" · "youtube" · "gmail" · "google docs" · "new doc" | opens the site |
| "open bbc dot co dot uk" | any website |
| "press word" · "excel" · "powerpoint" · "outlook" · "notepad" · "whatsapp" | opens the app |
| "press settings" · "press help" · "stop listening" | VoiceType itself |
| "add that to my dictionary" · "add McAllister to my dictionary" · "open dictionary" | your dictionary (below) |

### Your dictionary

Names, brands and jargon trip up any speech engine. Teach VoiceType yours once and it gets them right everywhere after that. Open it from the tray icon, from Settings → *Personal dictionary…*, or by saying "open dictionary".

- **Words**: things you want spelled your way, like *McAllister*, *Kubernetes*, *iPhone*. VoiceType listens out for them, and anything with unusual capitals is always written exactly as you saved it.
- **Swaps**: "when it hears this, type that". Use it for a name it keeps mishearing ("cooper netties" → *Kubernetes*) or for shortcuts ("my email" → your full address).

![dictionary](docs/dictionary.png)

Quickest way to add a word: fix it once by hand, select it, and say **"add that to my dictionary"**. Everything stays on your computer, in `~/.voicetype/config.json`.

### Settings

Click the sliders icon on the bar. You can change:

- **Microphone**
- **Shortcut**: click the box and press the keys you want. Or switch to *hold to talk* so it only listens while the keys are down.
- **Language**: English plus about 90 others, or detect automatically
- **Accuracy**: Fast, Balanced, Accurate (default), Best. Bigger models are more accurate but slower on older PCs.
- **How text goes in**: paste (default, works almost everywhere) or type key by key, for the odd app that blocks pasting
- **Show my words while I'm still talking**: the live preview on the bar. On by default; it backs off by itself on slow computers, and you can switch it off if typing starts to lag

## If something doesn't work

**Mac:** it needs two permissions. *Microphone* and *Accessibility* (the second lets it press keys for you). Go to System Settings → Privacy & Security, turn both on for VoiceType (or for Python / Terminal), then reopen it. The default shortcut uses Control+Option+Space, which macOS sometimes takes for switching keyboard languages. If nothing happens, pick another shortcut in Settings.

**Windows:** if the bar listens but nothing gets typed, look at the bar itself: it now says what went wrong. "Your mic is sending pure silence" means Windows is blocking it. Go to Settings → Privacy & security → Microphone and turn on *Let desktop apps access your microphone*. VoiceType also can't type into programs started "as administrator" unless it runs as administrator too.

**Linux:** needs `libportaudio2` and `xclip` (`sudo apt install libportaudio2 xclip`). Works on X11. On Wayland, global shortcuts and typing into other apps are restricted, so log in with the "Xorg" session.

**Words come out wrong:** move to Accuracy → Best if your computer can handle it, speak a little closer to the mic, and check the right microphone is selected. Names and jargon come out better if you run it with `--prompt "Kowalski, Nguyen, Acme Corp"`.

**It types in the wrong place:** text goes wherever your cursor is when each phrase finishes. Click where you want it before you start talking.

**Picks up background noise:** raise `--threshold` (default 0.006) a bit, e.g. `--threshold 0.02`.

**NVIDIA graphics card:** VoiceType only uses the GPU if NVIDIA's CUDA 12 and cuDNN 9 libraries are installed, otherwise it runs on the CPU, which is plenty fast for dictation.

**Still stuck?** Right-click the tray icon → *Open log file*. It's at `%USERPROFILE%\.voicetype\voicetype.log` on Windows and `~/.voicetype/voicetype.log` elsewhere. It records errors and which mic was used, never what you said.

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

Building the Windows installer yourself (on Windows, with [Inno Setup](https://jrsoftware.org/isinfo.php) installed):

```
pip install -e ".[build]"
python packaging/build.py                    # ~60 MB, model downloads on first run
python packaging/build.py --model small.en   # ~500 MB, model inside, offline from the start
```

That gives `dist/VoiceType-Setup-<version>.exe`. The GitHub Actions workflow in `.github/workflows/windows.yml` does the same on every `v*` tag, installs the result, has the installed copy download a model the way a new user's would, runs a self-test on it and attaches the installer to a release.

The code is small. `voicetype/audio.py` splits mic audio into phrases at pauses, `engine.py` runs Whisper, `formatting.py` handles spacing, capitals and voice commands, `output.py` pastes into the focused window, `overlay.py` is the bar, settings and tray.

## License

MIT
