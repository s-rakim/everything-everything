import { $, esc, h } from "../shared/dom";
import { icons } from "../shared/icons";
import { closeThisWindow, engine, invoke, openWindow, prettyHotkey, shortcutFrom, snapshot, type Settings } from "./tauri";

$("#logo").innerHTML = icons.mic;
for (const [id, icon] of [["#h-listen", icons.mic], ["#h-lang", icons.globe], ["#h-type", icons.type], ["#h-more", icons.list]])
  $(id).insertAdjacentHTML("afterbegin", icon);
$("#open-dictionary").innerHTML = `${icons.book}<span>Personal dictionary</span>`;
$("#open-commands").innerHTML = `${icons.list}<span>Voice commands</span>`;
$("#open-log").innerHTML = `${icons.file}<span>Open log file</span>`;

const mic = $<HTMLSelectElement>("#mic");
const language = $<HTMLSelectElement>("#language");
const accuracy = $<HTMLSelectElement>("#accuracy");
const insert = $<HTMLSelectElement>("#insert");
const live = $<HTMLInputElement>("#live");
const punct = $<HTMLInputElement>("#punct");
const beep = $<HTMLInputElement>("#beep");
const capture = $("#capture");
const keyProblem = $("#key-problem");
const status = $("#status");
const modeButtons = [...document.querySelectorAll<HTMLButtonElement>("#mode button")];

let hotkey = "<ctrl>+<alt>+<space>";
let defaultHotkey = hotkey;
let mode = "toggle";
let listening = false;

function options(select: HTMLSelectElement, items: [string, string | null][], value: string | null) {
  select.replaceChildren(...items.map(([label, v]) => h("option", { value: v ?? "" }, label)));
  select.value = value ?? "";
  if (select.selectedIndex < 0) select.selectedIndex = 0;
}

function showKey() {
  capture.classList.toggle("listening", listening);
  if (listening) {
    capture.innerHTML = `<span class="placeholder">Press the keys you want to use…</span>`;
    return;
  }
  capture.innerHTML = prettyHotkey(hotkey)
    .split("+")
    .map((k) => `<kbd>${esc(k)}</kbd>`)
    .join("<span>+</span>");
}

function setMode(value: string) {
  mode = value;
  for (const b of modeButtons) b.setAttribute("aria-pressed", String(b.dataset.value === value));
}

function fill(s: Settings) {
  const v = s.values;
  options(mic, [["System default", null], ...s.devices.map((d): [string, string] => [d, d])], v.input_device);
  if (v.input_device && mic.value !== v.input_device) {
    mic.append(h("option", { value: v.input_device }, `${v.input_device} (not plugged in)`));
    mic.value = v.input_device;
  }
  options(language, s.languages.map(([label, code]) => [label, code]), v.language);
  options(accuracy, s.accuracy.map(([label, size]) => [label, size]), v.accuracy);
  insert.value = v.insert;
  live.checked = v.live_preview;
  punct.checked = v.spoken_punctuation;
  beep.checked = v.beep;
  hotkey = v.hotkey;
  defaultHotkey = s.default_hotkey;
  setMode(v.mode);
  showKey();
  $("#version").textContent = `Version ${s.version}`;
}

capture.addEventListener("click", () => {
  listening = true;
  keyProblem.hidden = true;
  showKey();
  capture.focus();
});
capture.addEventListener("blur", () => {
  listening = false;
  showKey();
});
window.addEventListener("keydown", (e) => {
  if (!listening) return;
  e.preventDefault();
  if (e.key === "Escape" && !e.ctrlKey && !e.altKey) {
    listening = false;
    showKey();
    return;
  }
  const got = shortcutFrom(e);
  if (!got) {
    const held = [e.ctrlKey && "Ctrl", e.altKey && "Alt", e.shiftKey && "Shift", e.metaKey && "Win"].filter(Boolean);
    capture.innerHTML = held.map((k) => `<kbd>${k}</kbd>`).join("<span>+</span>") + `<span class="placeholder">+ …</span>`;
    return;
  }
  if ("problem" in got) {
    keyProblem.textContent = got.problem;
    keyProblem.hidden = false;
    return;
  }
  hotkey = got.hotkey;
  listening = false;
  keyProblem.hidden = true;
  showKey();
});
$("#key-reset").addEventListener("click", () => {
  hotkey = defaultHotkey;
  keyProblem.hidden = true;
  showKey();
});
for (const b of modeButtons) b.addEventListener("click", () => setMode(b.dataset.value!));

$("#open-dictionary").addEventListener("click", () => openWindow("dictionary"));
$("#open-commands").addEventListener("click", () => openWindow("commands"));
$("#open-log").addEventListener("click", () => invoke("open_log"));
$("#quit").addEventListener("click", () => invoke("quit"));
$("#cancel").addEventListener("click", () => closeThisWindow());
$("#save").addEventListener("click", async () => {
  const save = $<HTMLButtonElement>("#save");
  save.disabled = true;
  status.textContent = "";
  try {
    await engine("set_settings", {
      values: {
        input_device: mic.value || null,
        hotkey,
        mode,
        language: language.value,
        accuracy: accuracy.value,
        insert: insert.value,
        live_preview: live.checked,
        spoken_punctuation: punct.checked,
        beep: beep.checked,
      },
    });
    await closeThisWindow();
  } catch (err) {
    status.textContent = String(err);
    save.disabled = false;
  }
});

engine<Settings>("get_settings")
  .then(fill)
  .catch(async (err) => {
    const snap = await snapshot();
    if (snap.settings) fill(snap.settings);
    else status.textContent = `${err}`;
  });
