// Talking to the Kotlin side. It exposes `window.VT` and calls `window.vtEvent(json)`.
// Opened in a normal browser (for design work) a stand-in answers instead.

export type State = "idle" | "listening" | "paused" | "error";
export type Side = "left" | "right";

export type VtEvent =
  | { type: "state"; state: State; detail?: string }
  | { type: "level"; value: number }
  | { type: "text"; kind: "partial" | "text" | "cmd" | "warn"; text: string }
  | { type: "side"; side: Side }
  | { type: "outside" }
  | { type: "panel"; open: boolean }
  | { type: "status" }
  | { type: "show"; section: string }
  | { type: "dictionary-changed" }
  | { type: "notes-changed" }
  | Languages;

/** What the phone can recognise offline. Android only says from version 13. */
export type Languages =
  | { type: "languages"; ok: true; installed: string[]; pending: string[]; available: string[] }
  | { type: "languages"; ok: false; reason: "old" | "none" | "error" };

export interface Status {
  mic: boolean;
  overlay: boolean;
  typing: boolean;
  bubble: boolean;
  contacts?: boolean; // can find people for "VoiceType, call Mom"
  calls?: boolean; // can ring straight away instead of opening the dialer
  onDevice: boolean | null; // null: can't tell on this Android version
  speech: boolean;
  sdk: number;
  version: string;
  state: State;
}

export interface Settings {
  language: string; // "" = the phone's language
  spoken_punctuation: boolean;
  commands: boolean;
  haptics: boolean;
  speak: boolean; // read replies aloud
}

export interface Note {
  text: string;
  at: number;
}

export interface Dictionary {
  words: string[];
  swaps: [string, string][];
}

export interface Snapshot {
  state: State;
  detail: string;
  side: Side;
  last: string;
}

interface Native {
  // bubble
  control(cmd: string): void;
  resize(w: number, h: number): void;
  open(section: string): void;
  hide(): void;
  haptic(): void;
  snapshot(): string;
  // app
  status(): string;
  ask(what: string): void;
  bubble(show: boolean): void;
  settings(): string;
  saveSettings(json: string): void;
  dictionary(): string;
  saveDictionary(json: string): void;
  commands(): string;
  notes(): string;
  deleteNote(index: number): void;
  languages(): void; // answers with a "languages" event
  download(language: string): void;
}

declare global {
  interface Window {
    VT?: Native;
    vtEvent?: (json: string) => void;
  }
}

const listeners: ((e: VtEvent) => void)[] = [];
window.vtEvent = (json: string) => {
  let e: VtEvent;
  try {
    e = JSON.parse(json) as VtEvent;
  } catch {
    return;
  }
  for (const fn of listeners) fn(e);
};

export const onEvent = (fn: (e: VtEvent) => void): void => {
  listeners.push(fn);
};

const emit = (e: VtEvent): void => window.vtEvent?.(JSON.stringify(e));

// ---- stand-in for previews ------------------------------------------------------------------

function standIn(): Native {
  const q = new URLSearchParams(location.search);
  let state = (q.get("state") as State) || "idle";
  const store = (k: string, v?: string): string | null => {
    if (v !== undefined) localStorage.setItem("vt-" + k, v);
    return localStorage.getItem("vt-" + k);
  };
  let timer = 0;
  const talk = (): void => {
    clearInterval(timer);
    if (state !== "listening") return;
    let t = 0;
    timer = window.setInterval(() => {
      t += 1;
      const v = Math.max(0, Math.sin(t / 4) * 0.5 + Math.sin(t / 1.7) * 0.3 + 0.25);
      emit({ type: "level", value: v });
    }, 50);
  };
  const set = (s: State, detail = ""): void => {
    state = s;
    emit({ type: "state", state: s, detail });
    talk();
  };
  setTimeout(talk, 50);
  return {
    control(cmd) {
      if (cmd === "start" || cmd === "resume") set("listening");
      else if (cmd === "pause") set("paused");
      else if (cmd === "stop") set("idle");
      else if (cmd === "toggle") set(state === "listening" ? "paused" : "listening");
    },
    resize() {},
    open(section) {
      console.log("open", section);
    },
    hide() {
      console.log("hide");
    },
    haptic() {},
    snapshot: () =>
      JSON.stringify({
        state,
        detail: q.get("detail") ?? "",
        side: q.get("side") ?? "left",
        last: q.get("last") ?? "",
      }),
    status: () =>
      JSON.stringify({
        mic: q.get("mic") !== "0",
        overlay: q.get("overlay") !== "0",
        typing: q.get("typing") !== "0",
        bubble: q.get("bubble") === "1",
        contacts: q.get("contacts") === "1",
        calls: q.get("contacts") === "1",
        onDevice: true,
        speech: true,
        sdk: 35,
        version: "0.4.0",
        state,
      }),
    ask(what) {
      console.log("ask", what);
    },
    bubble(show) {
      console.log("bubble", show);
    },
    settings: () =>
      store("settings") ?? JSON.stringify({ language: "", spoken_punctuation: true, commands: true, haptics: true, speak: true }),
    saveSettings: (json) => void store("settings", json),
    dictionary: () =>
      store("dictionary") ??
      JSON.stringify({ words: ["McAllister", "Nguyen", "VoiceType"], swaps: [["my email", "sam@example.com"]] }),
    saveDictionary: (json) => void store("dictionary", json),
    notes: () =>
      store("notes") ??
      JSON.stringify([
        { text: "Buy milk and bread", at: Date.now() - 86400000 },
        { text: "Doctor on Thursday at ten", at: Date.now() - 3600000 },
      ]),
    deleteNote(i) {
      const n = JSON.parse(this.notes());
      n.splice(i, 1);
      store("notes", JSON.stringify(n));
    },
    languages() {
      const langs = JSON.parse(store("langs") ?? '{"installed":["en-US"],"pending":[],"available":["en-GB","fr-FR","de-DE","es-ES","hi-IN","ja-JP"]}');
      setTimeout(() => emit({ type: "languages", ok: true, ...langs }), 200);
    },
    download(language) {
      const langs = JSON.parse(store("langs") ?? '{"installed":["en-US"],"pending":[],"available":["en-GB","fr-FR","de-DE","es-ES","hi-IN","ja-JP"]}');
      langs.pending.push(language);
      langs.available = langs.available.filter((l: string) => l !== language);
      store("langs", JSON.stringify(langs));
      this.languages();
    },
    commands: () =>
      JSON.stringify([
        { title: "Writing", rows: [["new line  ·  new paragraph", "line break / blank line"], ["send  ·  send it", "taps the app's Send button"]] },
        { title: "Fixing mistakes", rows: [["scratch that", "removes what you just said"], ["undo that  ·  redo that", ""]] },
      ]),
  };
}

export const vt: Native = window.VT ?? standIn();

export const parse = <T>(json: string, fallback: T): T => {
  try {
    return JSON.parse(json) as T;
  } catch {
    return fallback;
  }
};
