import { $, tail } from "../shared/dom";
import { icons } from "../shared/icons";
import { onEvent, parse, vt, type Side, type Snapshot, type State } from "./bridge";
import { blobPath } from "./shape";

const stage = $("#stage");
const blob = $<HTMLButtonElement>("#blob");
const body = $("#body");
const glyph = $("#glyph");
const chip = $("#chip");
const panel = $("#panel");
const heard = $("#heard");
const mainBtn = $<HTMLButtonElement>("#main");
const stopBtn = $<HTMLButtonElement>("#stop");

const alert =
  '<svg class="i" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round"><path d="M12 6v8M12 18.5h.01"/></svg>';

const LOOK: Record<State, { title: string; hint: string; glyph: string }> = {
  idle: { title: "Ready", hint: "Tap Start, then talk", glyph: icons.mic },
  listening: { title: "Listening", hint: "It types wherever your cursor is", glyph: icons.mic },
  paused: { title: "Paused", hint: "Your place is kept", glyph: icons.pause },
  error: { title: "Needs attention", hint: "", glyph: alert },
};

let state: State = "idle";
let detail = "";
let open = false;

// ---- the wobble --------------------------------------------------------------------------
let target = 0;
let lvl = 0;
let phase = 0;
let running = false;
let last = 0;

function frame(now: number): void {
  const dt = Math.min(0.05, (now - (last || now)) / 1000);
  last = now;
  lvl += (target - lvl) * (target > lvl ? 0.32 : 0.09);
  phase += dt * (0.7 + lvl * 2.6);
  const amp = state === "listening" ? 0.014 + lvl * 0.11 : lvl * 0.11;
  body.setAttribute("d", blobPath(42, 42, 27, phase, amp));
  stage.style.setProperty("--lvl", lvl.toFixed(3));
  if (state === "listening" || lvl > 0.004) {
    requestAnimationFrame(frame);
  } else {
    running = false;
    lvl = 0;
    stage.style.setProperty("--lvl", "0");
    body.setAttribute("d", blobPath(42, 42, 27));
  }
}

function animate(): void {
  if (running) return;
  running = true;
  last = 0;
  requestAnimationFrame(frame);
}

// ---- size of the window ---------------------------------------------------------------------
let sized = "";
function fit(): void {
  requestAnimationFrame(() => {
    const w = Math.ceil(stage.offsetWidth);
    const h = Math.ceil(stage.offsetHeight);
    const key = `${w}x${h}`;
    if (key !== sized) {
      sized = key;
      vt.resize(w, h);
    }
  });
}

// ---- what it heard ----------------------------------------------------------------------------
let chipTimer = 0;
let lastText = "";
let lastKind = "text";

function say(kind: string, text: string): void {
  lastText = text;
  lastKind = kind;
  const shown = tail(text, kind === "partial" ? 90 : 120);
  heard.textContent = shown;
  heard.dataset.kind = kind;
  heard.hidden = !shown;
  clearTimeout(chipTimer);
  if (!open) {
    chip.textContent = shown;
    chip.dataset.kind = kind;
    chip.hidden = !shown;
    const ms = { partial: 2600, text: 3800, cmd: 3200, warn: 7000 }[kind] ?? 3500;
    chipTimer = window.setTimeout(() => {
      chip.hidden = true;
      fit();
    }, ms);
  }
  fit();
}

// ---- state ------------------------------------------------------------------------------------
function show(next: State, why = ""): void {
  const was = state;
  state = next;
  detail = why;
  stage.dataset.state = next;
  body.setAttribute("fill", `url(#g-${next})`);
  const look = LOOK[next];
  glyph.innerHTML = look.glyph;
  $("#title").textContent = look.title;
  $("#hint").textContent = next === "error" ? "VoiceType stopped listening" : look.hint;
  mainBtn.innerHTML = {
    idle: `${icons.mic}<span>Start</span>`,
    listening: `${icons.pause}<span>Pause</span>`,
    paused: `${icons.play}<span>Resume</span>`,
    error: `${icons.retry}<span>Try again</span>`,
  }[next];
  stopBtn.hidden = !(next === "listening" || next === "paused");
  blob.setAttribute("aria-label", `VoiceType: ${look.title}. Tap for controls. Hold to ${next === "listening" ? "pause" : "start"}.`);
  if (next === "listening") animate();
  else target = 0;
  if (next === "error" && why && was !== "error") say("warn", why);
  fit();
}

function setOpen(on: boolean): void {
  open = on;
  panel.hidden = !on;
  if (on) {
    chip.hidden = true;
    clearTimeout(chipTimer);
    heard.textContent = tail(lastText, 120);
    heard.dataset.kind = lastKind;
    heard.hidden = !lastText;
  }
  fit();
}

function side(s: Side): void {
  stage.dataset.side = s;
  fit();
}

// ---- touch ------------------------------------------------------------------------------------
// Tap: controls. Hold: start / pause / resume without opening them. Dragging is handled
// natively (the window moves under your finger), which cancels the tap.
let holdTimer = 0;
let held = false;
blob.addEventListener("pointerdown", () => {
  held = false;
  clearTimeout(holdTimer);
  holdTimer = window.setTimeout(() => {
    held = true;
    vt.haptic();
    vt.control("toggle");
  }, 480);
});
const cancelHold = (): void => clearTimeout(holdTimer);
blob.addEventListener("pointerup", cancelHold);
blob.addEventListener("pointercancel", cancelHold);
blob.addEventListener("pointerleave", cancelHold);
blob.addEventListener("contextmenu", (e) => e.preventDefault());
blob.addEventListener("click", () => {
  if (held) {
    held = false;
    return;
  }
  setOpen(!open);
});

mainBtn.addEventListener("click", () => {
  vt.haptic();
  vt.control({ idle: "start", listening: "pause", paused: "resume", error: "start" }[state]);
});
stopBtn.innerHTML = `${icons.stop}<span>Stop</span>`;
stopBtn.addEventListener("click", () => {
  vt.haptic();
  vt.control("stop");
});

const tool = (id: string, icon: string, label: string, act: () => void): void => {
  const b = $<HTMLButtonElement>(id);
  b.innerHTML = `${icon}<span>${label}</span>`;
  b.addEventListener("click", act);
};
tool("#cmds", icons.list, "Commands", () => {
  setOpen(false);
  vt.open("commands");
});
tool("#opts", icons.gear, "Settings", () => {
  setOpen(false);
  vt.open("settings");
});
tool("#hide", icons.close, "Hide", () => vt.hide());

// ---- events from the app --------------------------------------------------------------------
onEvent((e) => {
  switch (e.type) {
    case "state":
      show(e.state, e.detail ?? "");
      break;
    case "level":
      target = Math.max(0, Math.min(1, e.value));
      if (state === "listening") animate();
      break;
    case "text":
      say(e.kind, e.text);
      break;
    case "side":
      side(e.side);
      break;
    case "outside":
      if (open) setOpen(false);
      break;
    case "panel":
      setOpen(e.open);
      break;
  }
});

const snap = parse<Snapshot>(vt.snapshot(), { state: "idle", detail: "", side: "left", last: "" });
side(snap.side);
if (snap.last) lastText = snap.last;
show(snap.state, snap.detail);
body.setAttribute("d", blobPath(42, 42, 27));
const q = new URLSearchParams(location.search);
if (q.get("panel") === "1") setOpen(true);
if (q.get("chip")) say(q.get("kind") ?? "text", q.get("chip")!);
void detail;
