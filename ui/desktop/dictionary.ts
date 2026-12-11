import { $, h } from "../shared/dom";
import { icons } from "../shared/icons";
import { closeThisWindow, engine, onEngine, type DictionaryData } from "./tauri";

$("#logo").innerHTML = icons.book;
$("#add-word").innerHTML = `${icons.plus}<span>Add</span>`;
$("#add-swap").innerHTML = `${icons.plus}<span>Add a swap</span>`;

const wordInput = $<HTMLInputElement>("#word");
const chips = $("#chips");
const swapsBox = $("#swaps");
const status = $("#status");
let words: string[] = [];
let edited = false;

function renderWords() {
  chips.replaceChildren(
    ...words.map((w, i) =>
      h(
        "span.chip",
        null,
        w,
        h("button", {
          title: `Remove ${w}`,
          html: icons.close,
          onclick: () => {
            words.splice(i, 1);
            edited = true;
            renderWords();
          },
        }),
      ),
    ),
  );
  if (!words.length) chips.append(h("span.sub", null, "No words yet."));
}

function addWord() {
  const w = wordInput.value.split(/\s+/).join(" ").trim();
  if (w && !words.some((x) => x.toLowerCase() === w.toLowerCase())) {
    words.push(w);
    edited = true;
  }
  wordInput.value = "";
  renderWords();
}

function swapRow(heard = "", typed = "") {
  const row = h(
    "div.swap",
    null,
    h("input", { type: "text", value: heard, placeholder: "e.g. my email", oninput: () => (edited = true) }),
    h("span.to", { html: icons.arrow }),
    h("input", { type: "text", value: typed, placeholder: "e.g. sam@example.com", oninput: () => (edited = true) }),
    h("button", { title: "Remove", html: icons.close, onclick: () => (row.remove(), (edited = true)) }),
  );
  swapsBox.append(row);
  return row;
}

function fill(d: DictionaryData) {
  words = [...d.words];
  renderWords();
  swapsBox.replaceChildren();
  for (const [heard, typed] of d.swaps) swapRow(heard, typed);
  edited = false;
}

const load = () =>
  engine<DictionaryData>("get_dictionary")
    .then(fill)
    .catch((err) => (status.textContent = String(err)));

for (const tab of document.querySelectorAll<HTMLButtonElement>("#tabs button"))
  tab.addEventListener("click", () => {
    for (const t of document.querySelectorAll<HTMLButtonElement>("#tabs button"))
      t.setAttribute("aria-pressed", String(t === tab));
    $("#words-tab").hidden = tab.dataset.tab !== "words";
    $("#swaps-tab").hidden = tab.dataset.tab !== "swaps";
  });

$("#add-word").addEventListener("click", addWord);
wordInput.addEventListener("keydown", (e) => e.key === "Enter" && addWord());
$("#add-swap").addEventListener("click", () => (swapRow().querySelector("input") as HTMLInputElement).focus());
$("#cancel").addEventListener("click", () => closeThisWindow());
$("#save").addEventListener("click", async () => {
  addWord(); // something typed but not added yet still counts
  const swaps = [...swapsBox.querySelectorAll(".swap")]
    .map((row) => [...row.querySelectorAll("input")].map((i) => i.value.trim()))
    .filter(([heard, typed]) => heard && typed);
  try {
    await engine("set_dictionary", { words, swaps });
    await closeThisWindow();
  } catch (err) {
    status.textContent = String(err);
  }
});

// "add that to my dictionary" while this window is open: show the new word
onEngine((msg) => {
  if (msg.event === "ui" && msg.name === "dictionary-changed" && !edited) load();
});
load();
