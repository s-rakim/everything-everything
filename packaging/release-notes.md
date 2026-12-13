## Download

**Windows:** get **VoiceType-Setup** from *Assets* below (about 50 MB). Double-click it, tick the options you want, done. No Python, no admin rights. Windows 10 or 11, 64-bit.

**Android:** get **VoiceType-x.y.z.apk** on your phone (about 26 MB), open it and allow your browser to install it. Then open VoiceType and follow its *Get set up* list. Android 8 or newer.

The first time the Windows app opens it downloads its speech model, about 480 MB, once. After that it never needs the internet again, and installing over an earlier version keeps the model you already have. On the phone, speech is recognised by the phone itself, set to work offline (on most Android 12+ phones it never leaves the device), and the Android app has no internet permission at all.

## First time you run it

Windows may show **"Windows protected your PC"**. That's because the installer isn't code-signed (signing certificates cost money every year), not because anything is wrong. Click **More info → Run anyway**.

On Android 13 and newer, turning on *Typing* may be blocked as a "restricted setting" because the app didn't come from the Play Store. Open **App info**, tap **⋮ → Allow restricted settings**, and switch it on again.

## What's new in 0.6.3

- **Faster on slower PCs (Windows).** Your words are written out sooner after you stop talking. With the Accurate model and up, the speech model no longer runs its slower search on the processor, which gave the same words in our tests for about a third more time. Fast and Balanced keep it: it costs them little and they need it. The live preview on the bar no longer starts as you finish a phrase, and switches itself off on a PC where it would hold your words up. If a PC is still slow with the model you've picked, the bar says so once and suggests a faster one.
- **Typing never waits on a stuck key.** VoiceType holds back while you're pressing Ctrl, Alt or Shift, so a paste can't turn into a different shortcut. If it missed you letting go of a key, every phrase could wait up to 10 seconds. It now asks Windows directly.
- The log shows how long each phrase took to write out.

## In 0.6.2

- **Windows types again.** VoiceType listened, the level moved, and then nothing was typed. The engine was keeping a reference to each slice of microphone audio instead of copying it, and the sound driver reuses that memory for the next slice, so by the time the speech model read a phrase it had been overwritten with silence. Every phrase now keeps its own copy. The log also shows how loud each phrase was, so a quiet mic is easy to spot.
- **Android:** the on-phone model no longer takes "how much charge do I have" for the time.

## In 0.6.1

- **Choosing the downloaded model works better (Android).** The file picker now opens on Downloads, where the model is, instead of Recent, which doesn't show it. If a file can't be used, VoiceType now says why: it hadn't finished downloading (and how much of it had arrived), it got damaged on the way, or it isn't one of the two models.
- The *Private apps* card calls the SIM Toolkit app "SIM menu" instead of showing your carrier's name, so it's clear why it's there.

## In 0.6.0

- **Banks, money and passwords are off limits (Android).** VoiceType won't type into, read, tap, open, or learn from banking and mobile money apps (M-PESA included), payment apps, password managers and authenticators, or the SIM menu and USSD codes. The same goes for any screen with a password box, a PIN, a card number, a one-time code or a money message, and for the lock screen. This can't be switched off. The new *Private apps* card shows which of your apps are covered, and you can add others, or say "VoiceType, keep out of this app".
- **Hand requests to Breeno, or your phone's own assistant.** Under *Smarter understanding*, choose your phone's assistant and anything VoiceType doesn't understand goes to it: Breeno on OPPO, OnePlus and realme, or whatever answers the assistant button on other phones. Requests about money or passwords are never passed on.
- **Or a model that runs on the phone.** Download Qwen2.5 (1.1 GB or 2.1 GB) in your browser and choose the file in VoiceType; it's checked before use. It reads the buttons on the screen, suggests what to do, and asks before doing it: "I think you want me to tap Attach, then Gallery. Say yes or no."
- **It learns how you use your phone.** For three days after the model arrives (or a day, or a week), it notes which apps you open and when, the buttons you tap and who you talk to where. Never what you type, notifications, or anything private. There's a notification while it learns, and a button to forget it all.
- **Your own words.** "VoiceType, when I say the boss, I mean Jane Wanjiru", then "VoiceType, call the boss".
- The app is bigger (about 26 MB) because it now carries the model runner. The model itself is a separate download, and only if you want it.

## In 0.5.0

- **Ask VoiceType (Android).** Start with "VoiceType" and it does things for you: "VoiceType, call Mom", "open WhatsApp and call Mom", "read the screen", "take a note buy milk", "go back", "what time is it". Without "VoiceType" in front your words are typed as before, so dictating "call mom later" into a chat stays text. Built for anyone who finds the screen hard to use: people with low vision, limited hand movement, or who'd simply rather talk.
- **It talks back.** VoiceType reads out what it's doing and waits a few seconds before calling, so you can say "stop". Switch it off with *Speak replies* or "VoiceType, be quiet".
- **Calls through the phone or any calling app.** The phone book by default; the app you name ("call Mom on Telegram"); or the app you're in, if it can call. "Press 1" works for menus during a call. Contacts saved with emoji are found ("Mom ❤️" is Mom), and an emoji-only contact is found by its nickname.
- **Works inside your apps.** Like, repost, open comments, reply, follow, next video, send an image or a document, pick a photo, download, delete a message or a chat, search, pause, volume. Any button can be tapped by saying its name. When an app asks a question, like "Delete for everyone?", VoiceType reads the choices out and you answer by voice.
- **Open Instagram, TikTok, X, YouTube, Facebook** and more by voice. If the app isn't installed you get its website.
- **Notes,** taken and read back by voice, and listed on the home screen.

## In 0.4.2

- **Kiswahili na Sheng.** Pick Kiswahili (Kenya) or Kiswahili (Tanzania) on the phone, or Swahili on Windows. Commands work in Swahili and Sheng too: "tuma" or "sendi" to send, "futa hiyo" to take back what you said, "mstari mpya" for a new line, "alama ya kuuliza" for a question mark. No recogniser knows Sheng as a language of its own, but the Kenyan Swahili one copes with a lot of mixed Swahili, Sheng and English.
- **A send command on Windows.** "Send it" or "tuma" presses Enter, which sends in WhatsApp, Teams, Slack and most chat apps.
- **Fixed "Message" being typed in front of your words in WhatsApp** on Android. WhatsApp reports its grey placeholder as real text, and VoiceType now knows to ignore it.
- **"Press enter" makes a new line in WhatsApp** on Android, like the Enter key on your keyboard. Before, it did nothing there. To send, say "send it" or "tuma".

## In 0.4.1

- **Downloaded languages on Android.** At the bottom of VoiceType's home screen you can now see which languages your phone can recognise with no internet, download more, and switch between them. If the language you dictate in isn't downloaded, it tells you.
- **Fixed "can't recognise this language offline" on Android.** Some phones' offline recognisers turned down the phone's own language (English Nigeria, say). VoiceType now uses a close language you've downloaded, like English US, and only stops if nothing fits.
- **Downloaded models on Windows.** Settings now lists the speech models on your computer, lets you download the one for a new language before you go offline, and delete ones you don't need.
- **Windows keeps working offline after you switch language.** If the model for your new choice isn't downloaded and there's no internet, VoiceType uses the closest model you already have and tells you on the bar, instead of stopping.
- **Android updates install over each other from now on.** The app is now signed with a permanent key. If you installed 0.4.0, uninstall it once before installing this one.

## In 0.4.0

- **VoiceType for Android.** A bubble floats over your apps and pulses as you talk. Tap it for the controls, hold it to start or pause, drag it anywhere. Your words go straight into WhatsApp, Gmail, Messages or any other text box, and "send it" presses Send for you. The voice commands from Windows work on the phone too: scratch that, undo, select, punctuation, your dictionary.
- **Start, Pause, Resume and Stop** on both the Windows bar and the phone's bubble. Pause keeps your place, so Resume carries on exactly where you left off.
- **A new look.** Light silver-blue and white, with an orb that follows your voice.
- **A faster, lighter Windows app.** The bar and windows are rebuilt in Rust and TypeScript, with the speech engine running quietly behind them. Still 100% offline.

## Earlier

- 0.3.0: your own dictionary (words and swaps), and your words on the bar while you're still talking.
- 0.2.1: fixed typing nothing on PCs with an NVIDIA card; problems show on the bar; installer down from 536 MB to about 60 MB.
