## Download

Get **VoiceType-Setup** from *Assets* below (about 60 MB). Double-click it, tick the options you want, done. No Python, no admin rights.

The first time VoiceType opens it downloads its speech model, about 480 MB, once. The bar shows the progress. After that it never needs the internet again. Installing over an earlier version keeps the model you already have, so there's nothing to download.

Windows 10 or 11, 64-bit.

## First time you run it

Windows may show **"Windows protected your PC"**. That's because the installer isn't code-signed (signing certificates cost money every year), not because anything is wrong. Click **More info → Run anyway**.

Then click into Google Docs, Word, Notepad or WhatsApp, press **Ctrl+Alt+Space** and talk. Say "press help" to see every voice command.

## What's new in 0.3.0

- **Your own dictionary.** Teach it names, brands and jargon once (McAllister, Kubernetes, iPhone) and they come out right everywhere. Add *swaps* too: "when it hears this, type that", for a name it keeps mishearing or "my email" → your full address. Fastest way in: select a word anywhere and say "add that to my dictionary". Tray icon → *Personal dictionary…* to edit.
- **See your words as you talk.** The bar shows what it's hearing while you're still mid-sentence, then types it in when you pause. It slows itself down on older computers, and Settings has a switch to turn it off.
- Still 100% offline. Nothing you say leaves your computer.

## Fixed in 0.2.1

- Talking typed nothing on PCs with an NVIDIA graphics card. It now uses the CPU unless the GPU libraries are really there.
- Problems show on the bar instead of failing quietly (blocked or muted mic, mic too quiet, errors).
- Quieter mics work, and the installer went from 536 MB to about 60 MB.

## What's in it

- Offline speech-to-text that types into any app
- Floating bar that never steals focus, tray icon, settings window
- Voice commands: punctuation and symbols, scratch/restore/undo, select and replace, bold/italic/underline, case changes, spelling, any key or shortcut, opening apps and websites
