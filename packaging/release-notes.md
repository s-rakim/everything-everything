## Download

Get **VoiceType-Setup** from *Assets* below (about 50 MB). Double-click it, tick the options you want, done. No Python, no admin rights.

The first time VoiceType opens it downloads its speech model, about 480 MB, once. The bar shows the progress. After that it never needs the internet again. If you installed 0.2.0 before, install this one over it and the model you already have gets reused.

Windows 10 or 11, 64-bit.

## First time you run it

Windows may show **"Windows protected your PC"**. That's because the installer isn't code-signed (signing certificates cost money every year), not because anything is wrong. Click **More info → Run anyway**.

Then click into Google Docs, Word, Notepad or WhatsApp, press **Ctrl+Alt+Space** and talk. Say "press help" to see every voice command.

## What changed in 0.2.1

- **Fixed: talking typed nothing on some PCs.** On computers with an NVIDIA graphics card, VoiceType tried to use the GPU without the libraries it needs, and every phrase failed without a word on screen. It now checks first, uses the CPU otherwise, and switches over by itself if the GPU fails mid-sentence.
- **Problems show up on the bar** instead of failing quietly: a muted or blocked mic (with the exact Windows setting to change), a mic too quiet to hear, or any error while writing.
- **Quieter mics work.** The level that counts as speech is lower, and the meter now moves for soft voices too.
- **Installer is 10 times smaller**, about 50 MB instead of 536 MB. The model downloads on first run instead of being packed inside.
- Tray menu has *Open log file*, for when you need to see what happened.

## What's in it

- Offline speech-to-text that types into any app
- Floating bar that never steals focus, tray icon, settings window
- Voice commands: punctuation and symbols, scratch/restore/undo, select and replace, bold/italic/underline, case changes, spelling, any key or shortcut, opening apps and websites
