import { $, esc, h } from "../shared/dom";
import { icons } from "../shared/icons";
import { onEvent, parse, vt, type Dictionary, type Settings, type Status } from "./bridge";
import { blobSvg } from "./shape";

const LANGUAGES: [string, string][] = [
  ["", "Same as phone"],
  ["en-US", "English (US)"],
  ["en-GB", "English (UK)"],
  ["en-IN", "English (India)"],
  ["en-AU", "English (Australia)"],
  ["en-NG", "English (Nigeria)"],
  ["en-ZA", "English (South Africa)"],
  ["es-ES", "Español (España)"],
  ["es-US", "Español (EE. UU.)"],
  ["fr-FR", "Français"],
  ["de-DE", "Deutsch"],
  ["it-IT", "Italiano"],
  ["pt-BR", "Português (Brasil)"],
  ["nl-NL", "Nederlands"],
  ["pl-PL", "Polski"],
  ["tr-TR", "Türkçe"],
  ["ru-RU", "Русский"],
  ["hi-IN", "हिन्दी"],
  ["ja-JP", "日本語"],
  ["ko-KR", "한국어"],
  ["cmn-Hans-CN", "中文 (普通话)"],
];

$("#logo").innerHTML = blobSvg(72, "idle", "logo-g", `<g transform="translate(24 24)" fill="none" stroke="#fff" stroke-width="2.2" stroke-linecap="round"><rect x="9" y="3" width="6" height="11" rx="3" transform="scale(1)"/><path d="M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21"/></g>`);

// ---- setup ----------------------------------------------------------------------------------
let status: Status;

interface Step {
  id: string;
  title: string;
  why: string;
  done: (s: Status) => boolean;
  bad?: (s: Status) => string | null;
  button: string;
  ask: string;
}

const STEPS: Step[] = [
  {
    id: "mic",
    title: "Microphone",
    why: "So VoiceType can hear you.",
    done: (s) => s.mic,
    button: "Allow",
    ask: "mic",
  },
  {
    id: "overlay",
    title: "Show over other apps",
    why: "For the floating bubble.",
    done: (s) => s.overlay,
    button: "Allow",
    ask: "overlay",
  },
  {
    id: "typing",
    title: "Typing",
    why: "Lets VoiceType type into the text box you're using. Find VoiceType in the list and switch it on.",
    done: (s) => s.typing,
    button: "Turn on",
    ask: "typing",
  },
  {
    id: "speech",
    title: "Offline speech",
    why: "",
    done: (s) => s.speech && s.onDevice === true,
    bad: (s) =>
      !s.speech
        ? "This phone has no speech recogniser. Install the Google app or “Speech Recognition & Synthesis” from Play."
        : null,
    button: "Get it",
    ask: "speechpack",
  },
];

function speechWhy(s: Status): string {
  if (!s.speech) return "";
  if (s.onDevice === true) return "Ready. Speech is turned into text on this phone.";
  if (s.onDevice === false)
    return "Download the offline speech pack for your language so it works without internet.";
  return "Your phone's recogniser is set to work offline when it can. Download your language's offline pack to be sure.";
}

function renderSteps(): void {
  const list = $("#steps");
  list.replaceChildren(
    ...STEPS.map((step, i) => {
      const done = step.done(status);
      const bad = step.bad?.(status) ?? null;
      const why = step.id === "speech" ? bad ?? speechWhy(status) : step.why;
      const li = h(
        "li.step",
        { id: `step-${step.id}` },
        h("span.mark", { html: done ? icons.check : bad ? "!" : String(i + 1) }),
        h(
          "div",
          null,
          h("b", null, step.title),
          h("small", null, why),
          step.id === "typing" && !done && status.sdk >= 33
            ? h(
                "small.tip",
                null,
                "Android may call it a restricted setting. If so, open ",
                h("button.link", { onclick: () => vt.ask("appinfo") }, "App info"),
                ", tap ⋮ and choose “Allow restricted settings”, then try again.",
              )
            : null,
        ),
        h("button.btn", { onclick: () => vt.ask(step.ask) }, step.button),
      );
      li.classList.toggle("done", done);
      li.classList.toggle("bad", !!bad);
      return li;
    }),
  );
}

function renderBubble(): void {
  const btn = $<HTMLButtonElement>("#bubble");
  const ready = status.mic && status.overlay;
  btn.innerHTML = status.bubble ? `${icons.close}<span>Hide the bubble</span>` : `${icons.bubble}<span>Show the bubble</span>`;
  btn.classList.toggle("primary", !status.bubble);
  btn.disabled = !status.bubble && !ready;
  $("#bubble-hint").textContent = !ready
    ? "Allow the microphone and the bubble first (above)."
    : !status.typing
      ? "Turn on Typing above too, or the bubble can hear you but can't type."
      : status.bubble
        ? "The bubble is on. Tap it for controls, hold it to start or pause, drag it anywhere."
        : "Tap the bubble for controls. Hold it to start or pause. Drag it anywhere.";
}

function refresh(): void {
  status = parse<Status>(vt.status(), {
    mic: false,
    overlay: false,
    typing: false,
    bubble: false,
    onDevice: null,
    speech: true,
    sdk: 0,
    version: "",
    state: "idle",
  });
  renderSteps();
  renderBubble();
  $("#version").textContent = `VoiceType ${status.version} · made by s-rakim`;
}

$("#bubble").addEventListener("click", () => {
  vt.bubble(!status.bubble);
  setTimeout(refresh, 250);
});

// ---- settings --------------------------------------------------------------------------------
const settings = parse<Settings>(vt.settings(), {
  language: "",
  spoken_punctuation: true,
  commands: true,
  haptics: true,
});
const lang = $<HTMLSelectElement>("#lang");
const known = LANGUAGES.some(([code]) => code === settings.language);
for (const [code, name] of known ? LANGUAGES : [...LANGUAGES, [settings.language, settings.language] as [string, string]])
  lang.append(h("option", { value: code }, name));
lang.value = settings.language;
const toggles: [string, keyof Settings][] = [
  ["#punct", "spoken_punctuation"],
  ["#cmds-on", "commands"],
  ["#haptics", "haptics"],
];
for (const [sel, key] of toggles) $<HTMLInputElement>(sel).checked = settings[key] as boolean;

function saveSettings(): void {
  settings.language = lang.value;
  for (const [sel, key] of toggles) (settings[key] as boolean) = $<HTMLInputElement>(sel).checked;
  vt.saveSettings(JSON.stringify(settings));
}
lang.addEventListener("change", saveSettings);
for (const [sel] of toggles) $(sel).addEventListener("change", saveSettings);

// ---- dictionary ----------------------------------------------------------------------------------
let dict: Dictionary = { words: [], swaps: [] };

function loadDict(): void {
  const d = parse<Dictionary>(vt.dictionary(), { words: [], swaps: [] });
  dict = { words: d.words ?? [], swaps: d.swaps ?? [] };
  renderDict();
}

function saveDict(): void {
  vt.saveDictionary(JSON.stringify(dict));
  renderDict();
}

function renderDict(): void {
  const words = $("#words");
  words.replaceChildren(
    ...(dict.words.length
      ? dict.words.map((w, i) =>
          h(
            "span.chip",
            null,
            w,
            h("button.x", {
              "aria-label": `Remove ${w}`,
              html: icons.close,
              onclick: () => {
                dict.words.splice(i, 1);
                saveDict();
              },
            }),
          ),
        )
      : [h("span.empty", null, "None yet. Say “add McAllister to my dictionary”, or type one below.")]),
  );
  const swaps = $("#swaps");
  swaps.replaceChildren(
    ...(dict.swaps.length
      ? dict.swaps.map(([heard, typed], i) =>
          h(
            "div.swap",
            null,
            h("span", null, heard),
            h("span.to", { html: icons.arrow }),
            h("span", null, typed),
            h("button.x", {
              "aria-label": `Remove ${heard}`,
              html: icons.close,
              onclick: () => {
                dict.swaps.splice(i, 1);
                saveDict();
              },
            }),
          ),
        )
      : [h("span.empty", null, "None yet.")]),
  );
}

$("#add-word").addEventListener("submit", (e) => {
  e.preventDefault();
  const input = $<HTMLInputElement>("#word");
  const word = input.value.split(/\s+/).join(" ").trim();
  if (!word) return;
  if (!dict.words.some((w) => w.toLowerCase() === word.toLowerCase())) dict.words.push(word);
  input.value = "";
  saveDict();
});

$("#add-swap").addEventListener("submit", (e) => {
  e.preventDefault();
  const heard = $<HTMLInputElement>("#heard");
  const typed = $<HTMLInputElement>("#typed");
  const a = heard.value.split(/\s+/).join(" ").trim();
  const b = typed.value.trim();
  if (!a || !b) {
    (a ? typed : heard).focus();
    return;
  }
  dict.swaps = dict.swaps.filter(([x]) => x.toLowerCase() !== a.toLowerCase());
  dict.swaps.push([a, b]);
  heard.value = typed.value = "";
  saveDict();
});

// ---- commands ----------------------------------------------------------------------------------------
type Section = { title: string; rows: [string, string][] };
const sections = parse<Section[]>(vt.commands(), []);

function mark(text: string, q: string): string {
  if (!q) return esc(text);
  const i = text.toLowerCase().indexOf(q);
  if (i < 0) return esc(text);
  return esc(text.slice(0, i)) + "<mark>" + esc(text.slice(i, i + q.length)) + "</mark>" + esc(text.slice(i + q.length));
}

function renderCommands(): void {
  const q = $<HTMLInputElement>("#find").value.trim().toLowerCase();
  const out: HTMLElement[] = [];
  for (const s of sections) {
    const rows = s.rows.filter(([say, does]) => !q || say.toLowerCase().includes(q) || does.toLowerCase().includes(q));
    if (!rows.length) continue;
    out.push(
      h(
        "div.cmd-section",
        null,
        h("h3", null, s.title),
        ...rows.map(([say, does]) =>
          h("div.cmd", null, h("b", { html: mark(say, q) }), does ? h("small", { html: mark(does, q) }) : null),
        ),
      ),
    );
  }
  $("#cmd-list").replaceChildren(...(out.length ? out : [h("p.empty", null, "No command matches that.")]));
}
$("#find").addEventListener("input", renderCommands);

// ---- going to a section ------------------------------------------------------------------------------
function goTo(section: string): void {
  const card = document.getElementById(section === "help" ? "commands" : section);
  if (!card) return;
  card.scrollIntoView({ behavior: "smooth", block: "start" });
  card.classList.remove("flash");
  void card.offsetWidth;
  card.classList.add("flash");
}

onEvent((e) => {
  if (e.type === "status") refresh();
  else if (e.type === "dictionary-changed") loadDict();
  else if (e.type === "show") goTo(e.section);
});

refresh();
loadDict();
renderCommands();
const start = new URLSearchParams(location.search).get("section");
if (start) setTimeout(() => goTo(start), 60);
