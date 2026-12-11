// The floating control bar: start, pause, resume and stop dictation, see what you
// said, and watch the orb pulse with your voice. It never takes keyboard focus.
import { $, esc, tail } from "../shared/dom";
import { icons } from "../shared/icons";
import { engine, invoke, onEngine, openWindow, snapshot, type Session, type Settings, type StateEvent } from "./tauri";

const bar = $("#bar");
const orb = $("#orb");
const glyph = $("#glyph");
const title = $("#title");
const hint = $("#hint");
const badge = $("#badge");
const note = $("#note");
const mainBtn = $<HTMLButtonElement>("#main");
const stopBtn = $<HTMLButtonElement>("#stop");

$("#settings").innerHTML = icons.gear;
$("#hide").innerHTML = icons.minus;
stopBtn.innerHTML = `${icons.stop}<span>Stop</span>`;

let state: StateEvent = { event: "state", state: "loading", busy: false, detail: "" };
let settings: Settings | null = null;
let dictated = false;
let flash: { kind: string; html: string; oneLine: boolean } | null = null;
let flashTimer = 0;

const WIDTH = 520;

type Action = { cmd: string; label: string; icon: string; primary: boolean };
const ACTIONS: Record<Session, Action> = {
  loading: { cmd: "start", label: "Start", icon: icons.mic, primary: true },
  idle: { cmd: "start", label: "Start", icon: icons.mic, primary: true },
  listening: { cmd: "pause", label: "Pause", icon: icons.pause, primary: false },
  paused: { cmd: "resume", label: "Resume", icon: icons.play, primary: true },
  error: { cmd: "start", label: "Try again", icon: icons.retry, primary: true },
};

function words(): { title: string; hint: string } {
  const key = settings?.hotkey_label ?? "Ctrl+Alt+Space";
  const hold = settings?.values.mode === "hold";
  switch (state.state) {
    case "loading":
      return { title: "Getting ready…", hint: "Loading the speech model" };
    case "idle":
      return { title: "Ready", hint: hold ? `Hold ${key} and talk` : `Press ${key}` };
    case "listening":
      return { title: "Listening", hint: state.busy ? "Writing what you said…" : "Talk naturally" };
    case "paused":
      return { title: "Paused", hint: "Your place is kept" };
    case "error":
      return { title: "Needs attention", hint: "Details below" };
  }
}

/** The note that belongs to the state itself (tips, progress, problems), shown when nothing else is. */
function standingNote(): { kind: string; html: string; oneLine: boolean } | null {
  const key = esc(settings?.hotkey_label ?? "Ctrl+Alt+Space");
  if (state.state === "error") return { kind: "error", html: esc(state.detail || "Something went wrong."), oneLine: false };
  if (state.state === "loading" && state.detail) return { kind: "info", html: esc(state.detail), oneLine: false };
  if (dictated) return null;
  if (state.state === "idle")
    return {
      kind: "info",
      html: `Click where you want the words (Docs, Word, Notepad, WhatsApp…), then press <b>Start</b> or ${key}.`,
      oneLine: false,
    };
  if (state.state === "listening")
    return { kind: "info", html: "Each time you pause, your words appear where your cursor is.", oneLine: false };
  return null;
}

function render() {
  const s = state.state;
  bar.dataset.state = s;
  bar.classList.toggle("busy", state.busy);
  const w = words();
  title.textContent = w.title;
  hint.textContent = w.hint;

  glyph.innerHTML = s === "paused" ? icons.pause : s === "error" ? icons.retry : icons.mic;

  const a = ACTIONS[s];
  mainBtn.innerHTML = `${a.icon}<span>${a.label}</span>`;
  mainBtn.className = `btn${a.primary ? " primary" : ""}`;
  mainBtn.disabled = s === "loading";
  mainBtn.title = s === "listening" ? "Stop listening for now; resume where you left off" : "";
  stopBtn.hidden = !(s === "listening" || s === "paused");
  stopBtn.title = "End this dictation session";

  const shown = flash ?? standingNote();
  note.hidden = !shown;
  if (shown) {
    note.className = `note ${shown.kind}${shown.oneLine ? " one-line" : ""}`;
    note.innerHTML = shown.html;
  }
  fit();
}

let lastHeight = 0;
function fit() {
  const height = Math.ceil(bar.getBoundingClientRect().height) + 26;
  if (height !== lastHeight) {
    lastHeight = height;
    invoke("resize_bar", { width: WIDTH, height }).catch(() => {});
  }
}

function showFlash(kind: string, html: string, ms: number, oneLine = false) {
  flash = { kind, html, oneLine };
  clearTimeout(flashTimer);
  flashTimer = window.setTimeout(() => {
    flash = null;
    render();
  }, ms);
  render();
}

function onText(kind: string, text: string) {
  const flat = text.split(/\s+/).join(" ").trim();
  if (kind === "partial") {
    if (state.state === "listening") showFlash("partial", `${esc(tail(flat, 90))} …`, 4000, true);
    return;
  }
  dictated = true;
  if (kind === "text") showFlash("text", `<span class="quote">“</span>${esc(tail(flat, 110))}<span class="quote">”</span>`, 8000, true);
  else if (kind === "cmd") showFlash("cmd", `› ${esc(flat)}`, 8000, true);
  else showFlash("warn", esc(flat), 15000);
}

// --- the orb follows your voice ------------------------------------------------------
let level = 0;
let target = 0;
function animate() {
  target *= 0.93;
  level += (target - level) * (target > level ? 0.5 : 0.14);
  const shown = state.state === "listening" ? level : 0;
  orb.style.setProperty("--lvl", shown.toFixed(3));
  requestAnimationFrame(animate);
}
requestAnimationFrame(animate);

// --- buttons -----------------------------------------------------------------------------
async function send(cmd: string) {
  try {
    await engine(cmd);
  } catch (err) {
    showFlash("warn", esc(String(err)), 6000);
  } finally {
    invoke("give_focus_back").catch(() => {});
  }
}

mainBtn.addEventListener("click", () => send(ACTIONS[state.state].cmd));
stopBtn.addEventListener("click", () => send("stop"));
$("#settings").addEventListener("click", () => openWindow("settings"));
$("#hide").addEventListener("click", () => invoke("hide_bar"));

// --- engine events ---------------------------------------------------------------------
const WINDOWS: Record<string, "settings" | "commands" | "dictionary"> = {
  settings: "settings",
  help: "commands",
  dictionary: "dictionary",
};

onEngine((msg) => {
  switch (msg.event) {
    case "state":
      if (msg.state !== state.state && flash?.kind === "partial") flash = null;
      state = msg;
      render();
      break;
    case "level":
      target = Math.max(target, msg.value);
      break;
    case "text":
      onText(msg.kind, msg.text);
      break;
    case "settings":
      settings = msg;
      render();
      break;
    case "ui":
      if (WINDOWS[msg.name]) openWindow(WINDOWS[msg.name]);
      else if (msg.name.startsWith("mode:")) {
        const mode = msg.name.slice(5);
        badge.hidden = mode === "none";
        badge.textContent = mode === "caps" ? "All caps" : mode === "title" ? "Title Case" : "";
        fit();
      }
      break;
  }
});

snapshot().then((snap) => {
  state = snap.state;
  if (snap.settings) settings = snap.settings;
  render();
});
render();
