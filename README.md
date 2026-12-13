# VoiceType

Talk instead of typing. Say what you want written and the words show up wherever your cursor is: Google Docs, Microsoft Word, Notepad, WhatsApp, Gmail, Slack, a web form, anything.

It runs on **Windows** as a small floating bar, and on **Android** as a bubble that floats over your other apps. Speech recognition happens on your own computer or phone, so it works with no internet.

![The bar on Windows: ready, listening, paused](docs/bar.png)

![The app on Android: setup, the bubble showing your words as you talk, and its control panel](docs/android.png)

## Install

### Windows

Download **VoiceType-Setup** from the [latest release](https://github.com/s-rakim/everything-everything/releases/latest) and double-click it. It's about 50 MB and needs no Python and no admin rights.

The first time it opens, it downloads its speech model (about 480 MB, once, with a progress readout on the bar). From then on it works with no internet at all. Installing over an older version keeps the model you already have.

Windows may say "Windows protected your PC" the first time, because the installer isn't code-signed. Click **More info → Run anyway**.

### Android

1. On your phone, open the [latest release](https://github.com/s-rakim/everything-everything/releases/latest) and download **VoiceType-x.y.z.apk** (about 5 MB).
2. Open it. Android asks whether your browser may install apps: allow it, then tap **Install**.
3. Open VoiceType and work down the **Get set up** list:
   - **Microphone**: allow it.
   - **Show over other apps**: turn it on for VoiceType. This is what lets the bubble float.
   - **Typing**: turn on VoiceType under Accessibility. This is how it types into other apps' text boxes. If Android says it's a *restricted setting* (Android 13 and newer do this for apps installed outside the Play Store), open **App info**, tap **⋮ → Allow restricted settings**, and try again.
   - **Offline speech**: download your language's offline speech pack if it isn't on the phone yet.
4. Tap **Show the bubble**.

Android 8 or newer. The app has no internet permission at all.

### Mac, Linux, or Windows from source

You need Python 3.9 or newer ([python.org](https://www.python.org/downloads/)). For the floating bar you also need [Rust](https://rustup.rs) and [Node.js](https://nodejs.org); without them VoiceType still works, in a terminal window.

1. Download this repo (green **Code** button → **Download ZIP**) and unzip it, or `git clone` it.
2. Open a terminal in the folder and run:

   ```
   python install.py
   ```

   Add `--autostart` if you want VoiceType to open every time you log in.

3. Open **VoiceType** from your desktop (on a Mac it's in your Applications folder).

The installer downloads the speech model once (about 480 MB). After that you can unplug from the internet for good. On Linux the bar needs a few system libraries: `sudo apt install libwebkit2gtk-4.1-dev libayatana-appindicator3-dev librsvg2-dev`.

## Using it on Windows

1. Click into the place you want to write: a Google Doc, a Word document, a WhatsApp chat.
2. Press **Start** on the bar, or **Ctrl+Alt+Space**. The orb turns blue and pulses as you talk.
3. Talk normally. Your words show up on the bar as you speak, and every time you pause, that phrase gets written in.
4. **Pause** keeps your place: nothing is heard until you press **Resume**, and then it carries on right where you were. **Stop** ends the session. Ctrl+Alt+Space toggles between listening and stopped.

The bar never takes the keyboard away from your document, so clicking its buttons doesn't move your cursor. Drag it anywhere you like, or hide it with **–**. It keeps running in the system tray, and the shortcut still works.

## Using it on Android

The bubble sits at the edge of the screen over whatever app you're in. Tap into a text box (a WhatsApp chat, an email, a note), then:

- **Tap the bubble** to open its control panel: **Start**, **Pause**, **Resume**, **Stop**, and shortcuts to the command list and settings.
- **Press and hold** the bubble to start or pause without opening the panel.
- **Drag** it up or down, or to the other side. It tucks itself against the edge.

While it listens, the bubble pulses with your voice and shows the words it's hearing. Each time you pause they go into the text box. Say **"send it"** to press the app's Send button. Everything in the command list below works on the phone too, apart from keyboard shortcuts and bold/italic, which Android apps don't take from outside. The full phone list is under **Commands** in the bubble's panel.

Where the phone can recognise speech on the device itself (most phones on Android 12 or newer), VoiceType uses that, so nothing you say leaves the phone. If that recogniser doesn't have your language, VoiceType tries a close one you've downloaded (English US for English Nigeria, say), and failing that hands over to the phone's regular recogniser, asked to work offline. The same goes for phones with no on-device recogniser. Either way, download the offline pack for your language (VoiceType › Downloaded languages) so it doesn't fall back to an online service.

### Ask VoiceType (Android)

Start a sentence with **"VoiceType"** and it does something instead of typing. Leave it off and your words are typed as usual, so "call mom later" in a chat stays text. It reads out what it's doing (switch *Speak replies* off on the home screen, or say "VoiceType, be quiet"), and it waits a few seconds before a call so you can say **"stop"**. When it asks you something ("Which one?", "Delete for me or delete for everyone?"), just answer; no "VoiceType" needed.

- **Calls:** "VoiceType, call Mom", "call Mom on WhatsApp" (or Telegram, Signal, Viber, Instagram…), "open Telegram and call Mom", "video call Mom", "call 0712 345 678", "press 1" for menus during a call. Contacts saved with emoji are found too ("Mom ❤️" is Mom); give an emoji-only contact a nickname in Contacts and it's found by that. Calls go through the phone book unless you name an app ("call Mom on Telegram", or any app that makes calls) or you're already in one that can call, like a WhatsApp or Instagram chat, in which case it uses that app. "VoiceType, call" on its own presses the call button in the chat you're looking at.
- **Inside apps:** "like", "repost", "open comments", "reply", "follow", "save", "next video", "swipe up", "open chats", "open the chat with John", "send an image", "send a document", "pick the second photo", "download this", "open the document", "delete the last message", "delete the chat with John", "long press …", "search for cats on YouTube", "pause", "volume up". Anything else is taken as the name of a button on the screen: "VoiceType, Not now" taps *Not now*.
- **Getting around:** "open Instagram" (or TikTok, X, YouTube, Facebook, Snapchat…; the website if the app isn't installed), "go back", "go home", "recent apps", "notifications", "scroll down", "read the screen".
- **Notes and the rest:** "take a note buy milk", "read my notes", "delete the last note", "what time is it", "what's the date", "battery". Notes are kept on the home screen too.

Calling someone by name needs *Calls and contacts* in the setup list. Nothing is sent anywhere: the app still has no internet permission, and its log never holds what you said or who you called.

### Private apps

VoiceType stays out of banking, mobile money and payment apps (M-PESA, banks, wallets, PayPal and the like), password managers and authenticators, and the SIM menu and USSD codes where mobile money lives. It also stays off any screen showing a password box, a PIN, a card number, a one-time code or a money message such as an M-PESA balance, and off the lock screen. In those places it won't type, read the screen, tap, open the app by voice, learn, or hand anything to a model or another assistant. There's no switch to turn this off.

The *Private apps* card on the home screen shows which of your apps are kept private this way. You can add any other app there, or say "VoiceType, keep out of this app" while it's open ("VoiceType, you can use this app again" takes it back off; the built-in ones stay).

### Smarter understanding (optional)

VoiceType knows a set list of requests. For the rest, pick one of these on the home screen:

- **Your phone's assistant.** On OPPO, OnePlus and realme phones that's Breeno; on others, whichever app answers the assistant button. VoiceType passes it what you asked and it does it its own way. If the assistant doesn't take typed requests, it opens listening and VoiceType lets go of the microphone so you can say it again. The assistant may send what you say to its maker's servers. Requests about money or passwords are never passed on. Breeno doesn't let other apps use its language model, so this is a hand-over, not Breeno thinking for VoiceType.
- **A model on the phone.** Qwen2.5 1.5B (1.1 GB, phones with 4 GB of memory or more) or 3B (2.1 GB, 6 GB or more). VoiceType has no internet permission, so your browser downloads the file and you choose it on the home screen; it's checked against the published checksum before it's used. The model looks at the names of the buttons on the screen and suggests what to do, and VoiceType always asks first: "I think you want me to tap Attach, then Gallery. Say yes or no." The guesses you say yes to become examples for next time.

Once the model is in, it learns how you use the phone for three days (change it to a day or a week on the home screen, or say "VoiceType, learn my habits for a week"; "VoiceType, stop learning" stops it). It notes which apps you open and at what time of day, the buttons you tap, and who you talk to in which app, so "call her on the usual app" makes sense to it. It never notes what you type, notifications, numbers, or anything from private apps and screens. A notification is up the whole time it's learning, everything stays on the phone outside backups, and *Forget everything it learned* deletes it.

You can also teach it your own words: "VoiceType, when I say the boss, I mean Jane Wanjiru". After that "VoiceType, call the boss" calls Jane. "VoiceType, forget what the boss means" undoes it.

### Things you can say

Say a command on its own, with a short pause before and after. Punctuation and symbols also work in the middle of a sentence. The full list is in the app too: say "press help", or open it from the tray or Settings.

**Writing**

| Say | What happens |
|---|---|
| "new line" · "new paragraph" | line break / blank line |
| "send it" · "send message" | sends the message. On the phone it taps the app's Send button; on a computer it presses Enter, which sends in WhatsApp, Teams, Slack and most chat apps |
| "press enter" · "press tab" | presses the key. In a box that takes several lines (like WhatsApp's), Enter on the phone starts a new line |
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

**Kiswahili na Sheng**

Pick **Swahili** in Settings on Windows, or **Kiswahili (Kenya)** on the phone. No speech recogniser knows Sheng or street slang as a language of its own, but the Kenyan Swahili one copes with a lot of mixed Swahili, Sheng and English. Add the slang words you use to your dictionary so they're spelled your way.

| Sema | What happens |
|---|---|
| "tuma" · "tuma hiyo" · "sendi" · "send hio" | sends, like "send it" |
| "futa hiyo" · "futa hio" | removes what you just said, like "scratch that" |
| "mstari mpya" · "aya mpya" | new line / new paragraph |
| "alama ya kuuliza" · "alama ya mshangao" | ? ! |
| "nukta" · "koma" | . , (with everyday words as punctuation turned on) |
| "acha kusikiliza" | stops listening |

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
| "pause listening" · "stop listening" · "press settings" · "press help" | VoiceType itself |
| "add that to my dictionary" · "add McAllister to my dictionary" · "open dictionary" | your dictionary (below) |

### Your dictionary

Names, brands and jargon trip up any speech engine. Teach VoiceType yours once and it gets them right everywhere after that. Open it from the tray icon, from Settings → *Personal dictionary…*, or by saying "open dictionary".

- **Words**: things you want spelled your way, like *McAllister*, *Kubernetes*, *iPhone*. VoiceType listens out for them, and anything with unusual capitals is always written exactly as you saved it.
- **Swaps**: "when it hears this, type that". Use it for a name it keeps mishearing ("cooper netties" → *Kubernetes*) or for shortcuts ("my email" → your full address).

![dictionary](docs/dictionary.png)

Quickest way to add a word: fix it once by hand, select it, and say **"add that to my dictionary"**. Everything stays on your computer, in `~/.voicetype/config.json`. The phone app has its own dictionary on its home screen, and "add that to my dictionary" works there too.

### Settings

Click the gear on the bar. You can change:

- **Microphone**
- **Shortcut**: click the box and press the keys you want. Or switch to *hold to talk* so it only listens while the keys are down.
- **Language**: English plus about 90 others, or detect automatically
- **Accuracy**: Fast, Balanced, Accurate (default), Best. Bigger models are more accurate but slower on older PCs.
- **How text goes in**: paste (default, works almost everywhere) or type key by key, for the odd app that blocks pasting
- **Show my words while I'm still talking**: the live preview on the bar. On by default; it backs off by itself on slow computers, and you can switch it off if typing starts to lag
- **Downloaded models**, at the bottom: the speech models on your computer. Each language and accuracy needs its own model, so if you're about to switch language and go offline, download its model here first. You can delete ones you don't use. If you switch anyway with no internet, VoiceType uses the closest model you have and says so on the bar.

On Android the same kind of settings live on VoiceType's home screen: language, spoken punctuation, voice commands, vibration and your dictionary. At the bottom, **Downloaded languages** shows which languages your phone can recognise with no internet (Android 13 and newer) and lets you download more.

![settings](docs/settings.png)

## If something doesn't work

**Windows:** if the bar listens but nothing gets typed, look at the bar itself: it says what went wrong. "Your mic is sending pure silence" means Windows is blocking it. Go to Settings → Privacy & security → Microphone and turn on *Let desktop apps access your microphone*. VoiceType also can't type into programs started "as administrator" unless it runs as administrator too.

**Android:** if the bubble hears you but nothing appears, check **Typing** is still on in VoiceType's setup list (some phones switch accessibility apps off after an update or to save battery). A few apps, such as banking apps and password boxes, don't let other apps type into them; VoiceType says so on the bubble instead of guessing. If the bubble says the speech pack is missing, open VoiceType and tap **Offline speech**.

**Mac:** it needs two permissions. *Microphone* and *Accessibility* (the second lets it press keys for you). Go to System Settings → Privacy & Security, turn both on for VoiceType, then reopen it. The default shortcut uses Control+Option+Space, which macOS sometimes takes for switching keyboard languages. If nothing happens, pick another shortcut in Settings.

**Linux:** needs `libportaudio2` and `xclip` (`sudo apt install libportaudio2 xclip`). Works on X11. On Wayland, global shortcuts and typing into other apps are restricted, so log in with the "Xorg" session.

**Words come out wrong:** move to Accuracy → Best if your computer can handle it, speak a little closer to the mic, and check the right microphone is selected. For names and jargon, add them to your dictionary.

**It types in the wrong place:** text goes wherever your cursor is when each phrase finishes. Click where you want it before you start talking.

**NVIDIA graphics card:** VoiceType only uses the GPU if NVIDIA's CUDA 12 and cuDNN 9 libraries are installed, otherwise it runs on the CPU, which is plenty fast for dictation.

**Still stuck?** Right-click the tray icon → *Open log file*. It's at `%USERPROFILE%\.voicetype\voicetype.log` on Windows and `~/.voicetype/voicetype.log` elsewhere. It records errors and which mic was used, never what you said.

## Command line

The speech engine also runs on its own in a terminal, with the shortcut and voice commands but no bar:

```
voicetype --help
voicetype --mode hold --hotkey "<f9>"
voicetype --model small --language es
voicetype --list-devices
voicetype --download --model medium.en
```

## How it's put together

- **Speech engine** (`voicetype/`, Python): listens to the mic, cuts speech into phrases at pauses, runs OpenAI's Whisper model through faster-whisper, applies voice commands and your dictionary, and types into the focused window. The Windows app runs it in the background and talks to it in JSON lines over stdin/stdout.
- **Windows app** (`desktop/src-tauri/`, Rust with Tauri): the bar, the tray icon and the settings windows. It never takes keyboard focus, and if a click somehow does take it, it hands it straight back.
- **Screens** (`ui/`, TypeScript): the bar, settings, command list and dictionary on Windows; the bubble, its control panel and the home screen on Android.
- **Android app** (`android/`): the text engine in Rust (`android/core`: commands, punctuation, editing and undo, the same rules as the desktop engine, plus the assistant's rules, the private-app rules and the prompts for the optional model), and a thin layer of Kotlin for what Android only offers to Kotlin and Java: the floating window, the speech recogniser and the accessibility service that types. The optional model runs on [llama.cpp](https://github.com/ggml-org/llama.cpp), pinned to one version and built for phones by `android/llm/build.py`.

## Development

```
pip install -e ".[dev]" && pytest                        # speech engine
npm ci --prefix ui && npm run --prefix ui check            # screens
cargo test --manifest-path android/core/Cargo.toml          # phone text engine
```

Building the Windows app and installer (on Windows, with Rust, Node.js and [Inno Setup](https://jrsoftware.org/isinfo.php)):

```
pip install -e ".[build]"
python packaging/build.py                    # ~50 MB, model downloads on first run
python packaging/build.py --model small.en   # ~500 MB, model inside, offline from the start
```

Building the Android app needs the Android SDK and NDK, Rust with the Android targets, `cargo install cargo-ndk`, and CMake for the model runner (llama.cpp is downloaded once; set `LLAMA_CPP_DIR` to use a copy you have, or `VOICETYPE_SKIP_LLM=1` to leave the runner out):

```
cd android && ./gradlew assembleRelease
```

The workflows in `.github/workflows/` do all of this on every `v*` tag. The Windows one installs the result, has the installed copy download a model the way a new user's would, then opens Notepad and clicks Start, Pause, Resume and Stop on the bar with the real mouse, checking the words land in Notepad and that Notepad keeps the keyboard focus throughout. The Android one boots an emulator, dictates into a small chat app, says "scratch that" and "send it", and checks what ends up in the text box. It also checks that nothing gets typed into a password box or an app on the private list, and that the model runner loads a tiny model and writes with it. Both attach their builds to the release.

## License

MIT
