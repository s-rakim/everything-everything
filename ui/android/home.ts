import { $, esc, h } from "../shared/dom";
import { icons } from "../shared/icons";
import {
  onEvent,
  parse,
  vt,
  type Dictionary,
  type Languages,
  type Learning,
  type Model,
  type Note,
  type PhoneAssistant,
  type PrivateApp,
  type Settings,
  type Status,
} from "./bridge";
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
  ["sw-KE", "Kiswahili (Kenya)"],
  ["sw-TZ", "Kiswahili (Tanzania)"],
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
  optional?: boolean;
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
  {
    id: "contacts",
    title: "Calls and contacts",
    why: "Optional. Lets you say “VoiceType, call Mom”: VoiceType looks Mom up and rings. Nothing leaves your phone.",
    done: (s) => !!s.contacts,
    optional: true,
    button: "Allow",
    ask: "contacts",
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
          h("small", null, step.id === "contacts" && done && !status.calls
            ? "Ready. Calls open the dialer for you to tap Call; allow Phone in App info to ring straight away."
            : why),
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
      li.classList.toggle("optional", !!step.optional && !done);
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
  speak: true,
  helper: "",
  assistant_app: "",
});
settings.helper ??= "";
settings.assistant_app ??= "";
const lang = $<HTMLSelectElement>("#lang");
const known = LANGUAGES.some(([code]) => code === settings.language);
for (const [code, name] of known ? LANGUAGES : [...LANGUAGES, [settings.language, settings.language] as [string, string]])
  lang.append(h("option", { value: code }, name));
lang.value = settings.language;
const toggles: [string, keyof Settings][] = [
  ["#punct", "spoken_punctuation"],
  ["#cmds-on", "commands"],
  ["#haptics", "haptics"],
  ["#speak", "speak"],
];
for (const [sel, key] of toggles) $<HTMLInputElement>(sel).checked = settings[key] as boolean;

function saveSettings(): void {
  settings.language = lang.value;
  for (const [sel, key] of toggles) (settings[key] as boolean) = $<HTMLInputElement>(sel).checked;
  vt.saveSettings(JSON.stringify(settings));
}
lang.addEventListener("change", () => {
  saveSettings();
  renderLanguages();
});
for (const [sel] of toggles) $(sel).addEventListener("change", saveSettings);

/** "VoiceType, be quiet" changes a setting from outside this page. */
function reloadSettings(): void {
  const s = parse<Partial<Settings>>(vt.settings(), {});
  if (typeof s.speak === "boolean") {
    settings.speak = s.speak;
    $<HTMLInputElement>("#speak").checked = s.speak;
  }
}

// ---- smarter understanding: the phone's assistant or the downloaded model ----------------------------
let assistants: PhoneAssistant[] = [];
let model: Model;

function renderHelper(): void {
  assistants = parse<PhoneAssistant[]>(vt.assistants(), []);
  model = parse<Model>(vt.model(), { state: "none", ram: 0, native: false, choices: [] });
  if (settings.assistant_app && !assistants.some((a) => a.pkg === settings.assistant_app)) settings.assistant_app = "";
  const picked = assistants.find((a) => a.pkg === settings.assistant_app) ?? assistants[0];
  const name = picked?.name ?? "your phone's assistant";
  const choose = (helper: Settings["helper"]): void => {
    settings.helper = helper;
    if (helper === "assistant" && picked) settings.assistant_app = picked.pkg;
    vt.saveSettings(JSON.stringify(settings));
    renderHelper();
  };
  const row = (value: Settings["helper"], title: string, why: string, enabled: boolean, extra?: HTMLElement | null) =>
    h(
      "label.choice",
      { class: `choice${enabled ? "" : " off"}` },
      h("input", {
        type: "radio",
        name: "helper",
        checked: settings.helper === value,
        disabled: !enabled,
        onchange: () => choose(value),
      }),
      h("span.label", null, h("b", null, title), h("small", null, why), extra ?? null),
    );
  const which =
    assistants.length > 1
      ? h(
          "select",
          {
            "aria-label": "Which assistant",
            onchange: (e: Event) => {
              settings.assistant_app = (e.target as HTMLSelectElement).value;
              vt.saveSettings(JSON.stringify(settings));
              renderHelper();
            },
          },
          ...assistants.map((a) => h("option", { value: a.pkg, selected: a.pkg === picked?.pkg }, a.name)),
        )
      : null;
  $("#helpers").replaceChildren(
    row("", "Nothing", "VoiceType says when it didn't understand.", true),
    row(
      "assistant",
      picked ? `Hand it to ${name}` : "Hand it to the phone's assistant",
      picked
        ? `${name} gets the request and does it its own way.${picked.text ? "" : ` It opens listening, so say it again for ${name}.`} ${name} may send what you say to its maker's servers. Requests about money or passwords are never passed on.`
        : "No assistant was found on this phone.",
      !!picked,
      which,
    ),
    row(
      "model",
      "Downloaded model",
      "Runs on this phone with nothing sent anywhere, learns how you use it, and asks before acting on a guess.",
      model.state === "ready",
    ),
  );
  renderModel();
  renderLearning();
}

function renderModel(): void {
  const box = $("#model-box");
  if (!model.native) {
    box.replaceChildren(h("p.empty", null, "The model can't run on this phone: it needs a 64-bit phone."));
    return;
  }
  if (model.state === "ready") {
    box.replaceChildren(
      h(
        "div.model-ready",
        null,
        h("span", { html: icons.check }),
        h("span.label", null, h("b", null, model.name ?? "Model"), h("small", null, `${model.size ?? ""} · on this phone`)),
        h(
          "button.btn",
          {
            onclick: () => {
              if (settings.helper === "model") choose("");
              vt.modelDelete();
            },
          },
          "Delete",
        ),
      ),
    );
    return;
  }
  if (model.state === "importing") {
    const pct = Math.round((model.progress ?? 0) * 100);
    box.replaceChildren(
      h("p", null, `Copying and checking the model… ${pct}%`),
      h("div.bar", null, h("span", { style: `width:${pct}%` })),
    );
    return;
  }
  const tooSmall = (ram: number): boolean => model.ram > 0 && model.ram < ram;
  box.replaceChildren(
    h("h3", null, "Get the model"),
    h(
      "p.muted",
      null,
      "VoiceType can't download it itself: it has no internet permission. Your browser downloads the file, then you choose it here. It's checked before use.",
    ),
    ...(model.state === "bad" ? [h("p.warn", null, model.error ?? "That file isn't one of the models VoiceType knows.")] : []),
    ...model.choices.map((c) =>
      h(
        "div.model-choice",
        null,
        h(
          "span.label",
          null,
          h("b", null, `${c.name} · ${c.size}`),
          h(
            "small",
            null,
            tooSmall(c.ram) ? `Needs ${c.ram} GB of memory; this phone has about ${model.ram} GB.` : `For phones with ${c.ram} GB of memory or more.`,
          ),
        ),
        h("button.btn", { onclick: () => vt.modelDownload(c.id), disabled: tooSmall(c.ram) }, "Download"),
      ),
    ),
    h("button.btn.primary", { onclick: () => vt.modelImport() }, "I've downloaded it: choose the file"),
    h(
      "p.muted",
      null,
      "Wait until your browser says the download is complete. Then tap the button and pick the file ending in .gguf from Downloads (open ☰ and tap Downloads if it shows Recent).",
    ),
  );
  function choose(v: Settings["helper"]): void {
    settings.helper = v;
    vt.saveSettings(JSON.stringify(settings));
  }
}

function renderLearning(): void {
  const box = $("#learn-box");
  if (model.state !== "ready") {
    box.replaceChildren();
    return;
  }
  const l = parse<Learning>(vt.learning(), { on: false, until: 0, lines: [], words: [] });
  const until = (): string => {
    try {
      return new Date(l.until).toLocaleString(undefined, { weekday: "long", hour: "numeric", minute: "2-digit" });
    } catch {
      return "";
    }
  };
  box.replaceChildren(
    h("h3", null, "Learning how you use your phone"),
    h(
      "p.muted",
      null,
      "While it learns, the model notes which apps you open and when, the buttons you tap and who you call or message, so it understands you better. It never notes what you type, notifications, or anything from private apps and screens. It all stays on this phone.",
    ),
    l.on
      ? h(
          "div.learn-on",
          null,
          h("span", null, `Learning until ${until()}.`),
          h("button.btn", { onclick: () => vt.learn(0) }, "Stop"),
        )
      : h(
          "div.learn-start",
          null,
          h("span", null, "Learn for"),
          h("button.btn", { onclick: () => vt.learn(1) }, "1 day"),
          h("button.btn", { onclick: () => vt.learn(3) }, "3 days"),
          h("button.btn", { onclick: () => vt.learn(7) }, "A week"),
        ),
    ...(l.lines.length
      ? [
          h("div.learned", null, ...l.lines.map((t) => h("p", null, t))),
          h("button.btn", { onclick: () => vt.forget() }, "Forget everything it learned"),
        ]
      : []),
    h("h3", null, "Your words"),
    h("p.muted", null, "Say “VoiceType, when I say the boss, I mean Jane Wanjiru”, and “the boss” works in any request."),
    h(
      "div.chips",
      null,
      ...(l.words.length
        ? l.words.map((w) =>
            h(
              "span.chip",
              null,
              `${w.say} → ${w.mean}`,
              h("button.x", { "aria-label": `Forget ${w.say}`, html: icons.close, onclick: () => vt.unteach(w.say) }),
            ),
          )
        : [h("span.empty", null, "None yet.")]),
    ),
  );
}

// ---- private apps -------------------------------------------------------------------------------------
let installed: PrivateApp[] | null = null;

function renderPrivate(): void {
  const p = parse<{ mine: PrivateApp[]; found: PrivateApp[] }>(vt.privateApps(), { mine: [], found: [] });
  $("#auto-private").replaceChildren(
    ...(p.found.length
      ? p.found.map((a) => h("span.chip.locked", { title: a.why === "passwords" ? "Passwords" : "Money" }, a.name))
      : [h("span.empty", null, "No banking, money or password apps found. They'd be kept private as soon as they're installed.")]),
  );
  $("#my-private").replaceChildren(
    ...(p.mine.length
      ? p.mine.map((a) =>
          h(
            "span.chip",
            null,
            a.name,
            h("button.x", {
              "aria-label": `Let VoiceType use ${a.name} again`,
              html: icons.close,
              onclick: () => {
                vt.setPrivate(a.pkg, a.name, false);
                renderPrivate();
              },
            }),
          ),
        )
      : [h("span.empty", null, "None.")]),
  );
  if (!$("#picker").hidden) renderPicker(p.mine);
}

function renderPicker(mine: PrivateApp[]): void {
  installed ??= parse<PrivateApp[]>(vt.installedApps(), []);
  const q = $<HTMLInputElement>("#picker-find").value.trim().toLowerCase();
  const chosen = new Set(mine.map((a) => a.pkg));
  $("#picker-list").replaceChildren(
    ...installed
      .filter((a) => !q || a.name.toLowerCase().includes(q))
      .map((a) =>
        h(
          "label.pick",
          null,
          h("span", null, a.name),
          a.auto
            ? h("small", null, "Always private")
            : h("input", {
                type: "checkbox",
                class: "switch",
                checked: chosen.has(a.pkg),
                onchange: (e: Event) => {
                  vt.setPrivate(a.pkg, a.name, (e.target as HTMLInputElement).checked);
                  renderPrivate();
                },
              }),
        ),
      ),
  );
}

$("#add-private").addEventListener("click", () => {
  const picker = $("#picker");
  picker.hidden = !picker.hidden;
  $("#add-private").textContent = picker.hidden ? "Choose apps" : "Done";
  renderPrivate();
});
$("#picker-find").addEventListener("input", () => renderPrivate());

// ---- notes -----------------------------------------------------------------------------------------
function renderNotes(): void {
  const notes = parse<Note[]>(vt.notes(), []);
  const when = (at: number): string => {
    try {
      return new Date(at).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
    } catch {
      return "";
    }
  };
  $("#notes").replaceChildren(
    ...(notes.length
      ? notes
          .map((n, i) =>
            h(
              "div.note",
              null,
              h("div", null, h("p", null, n.text), h("small", null, when(n.at))),
              h(
                "button.x",
                {
                  title: "Delete this note",
                  "aria-label": "Delete this note",
                  html: icons.close,
                  onclick: () => {
                    vt.deleteNote(i);
                    renderNotes();
                  },
                },
              ),
            ),
          )
          .reverse()
      : [h("p.empty", null, "No notes yet.")]),
  );
}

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

// ---- downloaded languages --------------------------------------------------------------------------
let langs: Languages | null = null;
let names: Intl.DisplayNames | null = null;
try {
  names = new Intl.DisplayNames([navigator.language], { type: "language" });
} catch {
  names = null;
}

function langName(tag: string): string {
  const listed = LANGUAGES.find(([code]) => code.toLowerCase() === tag.toLowerCase());
  if (listed) return listed[1];
  try {
    const name = names?.of(tag);
    if (name) return name[0].toUpperCase() + name.slice(1);
  } catch {
    /* not a tag Intl knows */
  }
  return tag;
}

const sameLang = (a: string, b: string): boolean => a.toLowerCase().replace(/_/g, "-") === b.toLowerCase().replace(/_/g, "-");
const inUse = (): string => settings.language || navigator.language;

function useLanguage(tag: string): void {
  if (![...lang.options].some((o) => o.value === tag)) lang.append(h("option", { value: tag }, langName(tag)));
  lang.value = tag;
  saveSettings();
  renderLanguages();
}

function langRow(tag: string, action: HTMLElement | null): HTMLElement {
  return h("div.lang", null, h("span.label", null, h("b", null, langName(tag)), h("small", null, tag)), action);
}

function renderLanguages(): void {
  const list = $("#lang-list");
  if (!langs) return;
  if (!langs.ok) {
    const why =
      langs.reason === "old"
        ? "This version of Android doesn't tell apps which languages are downloaded. You can see them, and download more, in your phone's speech settings."
        : langs.reason === "none"
          ? "This phone can't recognise speech on the device itself, so it has no languages to download here. VoiceType still asks its recogniser to work offline when it can."
          : "Your phone's recogniser didn't answer.";
    list.replaceChildren(
      h("p.empty", null, why),
      langs.reason === "error"
        ? h("button.btn", { onclick: () => vt.languages() }, "Try again")
        : h("button.btn", { onclick: () => vt.ask("speechpack") }, "Open speech settings"),
    );
    return;
  }
  const installed = [...new Set(langs.installed)];
  const pending = langs.pending.filter((t) => !installed.some((i) => sameLang(i, t)));
  const available = langs.available.filter((t) => ![...installed, ...pending].some((i) => sameLang(i, t)));
  const current = inUse();
  const out: HTMLElement[] = [];

  // "Same as phone" counts any variant of the phone's language; a language picked by hand must match exactly
  const base = (t: string): string => t.split(/[-_]/)[0].toLowerCase();
  const active =
    installed.find((t) => sameLang(t, current)) ??
    (settings.language ? undefined : installed.find((t) => base(t) === base(current)));
  if (!active) {
    const canGet = available.find((t) => sameLang(t, current));
    const coming = pending.some((t) => sameLang(t, current));
    out.push(
      h(
        coming ? "div.lang-warn.soft" : "div.lang-warn",
        null,
        h("span", null, coming ? `${langName(current)} is downloading.` : `${langName(current)} isn't downloaded, so dictating in it may not work offline.`),
        canGet ? h("button.btn", { onclick: () => vt.download(canGet) }, "Download") : null,
      ),
    );
  }

  out.push(
    ...(installed.length
      ? installed.map((t) =>
          langRow(
            t,
            t === active
              ? h("span.badge", null, "In use")
              : h("button.btn", { onclick: () => useLanguage(t) }, "Use"),
          ),
        )
      : [h("p.empty", null, "None downloaded yet.")]),
    ...pending.map((t) => langRow(t, h("span.badge.soft", null, "Downloading…"))),
  );

  if (!installed.length && !pending.length && !available.length) {
    out.push(
      h("p.empty", null, "Your phone didn't offer any to download here. Its speech settings may have more."),
      h("button.btn", { onclick: () => vt.ask("speechpack") }, "Open speech settings"),
    );
  }
  if (available.length) {
    const more = h(
      "details.more",
      null,
      h("summary", null, `Download another language (${available.length})`),
      ...available
        .sort((a, b) => langName(a).localeCompare(langName(b)))
        .map((t) => langRow(t, h("button.btn", { onclick: () => vt.download(t) }, "Download"))),
    );
    out.push(more);
  }
  list.replaceChildren(...out);
}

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
  if (e.type === "status") {
    refresh();
    reloadSettings();
    renderPrivate();
  } else if (e.type === "notes-changed") renderNotes();
  else if (e.type === "model") renderHelper();
  else if (e.type === "learning") renderLearning();
  else if (e.type === "dictionary-changed") loadDict();
  else if (e.type === "show") goTo(e.section);
  else if (e.type === "languages") {
    langs = e;
    renderLanguages();
  }
  if (e.type === "status") vt.languages(); // back from the phone's settings, maybe with a new download
});

refresh();
renderHelper();
renderPrivate();
renderNotes();
loadDict();
renderCommands();
vt.languages();
const start = new URLSearchParams(location.search).get("section");
if (start) setTimeout(() => goTo(start), 60);
