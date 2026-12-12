// Typed access to the Tauri runtime (window.__TAURI__, enabled by withGlobalTauri)
// and to the speech engine behind it.

export type Session = "loading" | "idle" | "listening" | "paused" | "error";

export interface StateEvent {
  event: "state";
  state: Session;
  busy: boolean;
  detail: string;
}
export interface TextEvent {
  event: "text";
  kind: "text" | "cmd" | "warn" | "partial";
  text: string;
}
export interface LevelEvent {
  event: "level";
  value: number;
}
export interface UiEvent {
  event: "ui";
  name: string;
}
export interface SettingsValues {
  input_device: string | null;
  hotkey: string;
  mode: "toggle" | "hold";
  language: string;
  accuracy: string;
  insert: "paste" | "type";
  beep: boolean;
  spoken_punctuation: boolean;
  live_preview: boolean;
}
export interface Settings {
  values: SettingsValues;
  hotkey_label: string;
  default_hotkey: string;
  devices: string[];
  languages: [string, string][];
  accuracy: [string, string][];
  model: string;
  version: string;
  log_path: string;
}
export interface ModelInfo {
  name: string;
  label: string;
  mb: number;
  bundled: boolean;
  active: boolean;
}
export interface ModelsData {
  models: ModelInfo[];
  active: string | null;
  wanted: { name: string; label: string; mb: number | null; downloaded: boolean };
  downloading: { name: string; progress: string } | null;
}
export type EngineEvent =
  | { event: "models"; downloading?: { name: string; progress: string }; done?: string; failed?: string; error?: string }
  | StateEvent
  | TextEvent
  | LevelEvent
  | UiEvent
  | ({ event: "settings" } & Settings)
  | { event: "hello"; version: string };

export interface Snapshot {
  state: StateEvent;
  settings: ({ event: "settings" } & Settings) | null;
  version: string;
}

export type HelpGroup = [string, [string, string][]];
export interface DictionaryData {
  words: string[];
  swaps: [string, string][];
}

interface TauriGlobal {
  core: { invoke<T>(cmd: string, args?: Record<string, unknown>): Promise<T> };
  event: { listen<T>(event: string, cb: (e: { payload: T }) => void): Promise<() => void> };
  window: {
    getCurrentWindow(): { close(): Promise<void>; hide(): Promise<void>; label: string };
  };
}

declare global {
  interface Window {
    __TAURI__: TauriGlobal;
  }
}

const tauri = () => window.__TAURI__;

export const invoke = <T = unknown>(cmd: string, args?: Record<string, unknown>) => tauri().core.invoke<T>(cmd, args);

/** Ask the engine something; rejects with a message the window can show as is. */
export const engine = <T = unknown>(cmd: string, args: Record<string, unknown> = {}) =>
  invoke<T>("engine", { cmd, args });

export const onEngine = (cb: (msg: EngineEvent) => void) => tauri().event.listen<EngineEvent>("engine", (e) => cb(e.payload));

export const snapshot = () => invoke<Snapshot>("snapshot");
export const openWindow = (name: "settings" | "commands" | "dictionary") => invoke("open_window", { name });
export const closeThisWindow = () => tauri().window.getCurrentWindow().close();

export function prettyHotkey(hotkey: string): string {
  const names: Record<string, string> = {
    ctrl: "Ctrl", alt: "Alt", shift: "Shift", cmd: "Win", space: "Space", page_up: "Page Up",
    page_down: "Page Down", scroll_lock: "Scroll Lock",
  };
  return hotkey
    .replace(/[<>]/g, "")
    .split("+")
    .map((p) => names[p] ?? (p.length <= 3 ? p.toUpperCase() : p[0].toUpperCase() + p.slice(1)))
    .join("+");
}

const SPECIAL_KEYS: Record<string, string> = {
  Space: "<space>", Tab: "<tab>", Insert: "<insert>", Home: "<home>", End: "<end>", PageUp: "<page_up>",
  PageDown: "<page_down>", Pause: "<pause>", ScrollLock: "<scroll_lock>", ContextMenu: "<menu>",
};

/** A key press in a window -> the engine's shortcut format. null while only modifiers are down. */
export function shortcutFrom(e: KeyboardEvent): { hotkey: string } | { problem: string } | null {
  const code = e.code;
  let key: string | null = null;
  if (/^Key[A-Z]$/.test(code)) key = code.slice(3).toLowerCase();
  else if (/^Digit\d$/.test(code)) key = code.slice(5);
  else if (/^F\d{1,2}$/.test(code)) key = `<${code.toLowerCase()}>`;
  else key = SPECIAL_KEYS[code] ?? null;
  const mods = [e.ctrlKey && "<ctrl>", e.altKey && "<alt>", e.shiftKey && "<shift>", e.metaKey && "<cmd>"].filter(
    Boolean,
  ) as string[];
  if (!key) {
    if (/^(Control|Alt|Shift|Meta|OS)/.test(code)) return null;
    return { problem: "That key can't be used. Try a letter, a number, Space or an F-key." };
  }
  const standalone = /^<(f\d+|pause|scroll_lock|insert)>$/.test(key);
  if (!mods.length && !standalone) return { problem: "Hold Ctrl, Alt or Shift too, or use an F-key on its own." };
  return { hotkey: [...mods, key].join("+") };
}
