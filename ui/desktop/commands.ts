import { $, esc } from "../shared/dom";
import { icons } from "../shared/icons";
import { engine, type HelpGroup } from "./tauri";

$("#logo").innerHTML = icons.list;
$("#search-box").insertAdjacentHTML("afterbegin", icons.search);
const search = $<HTMLInputElement>("#search");
const list = $("#list");
let groups: HelpGroup[] = [];

function mark(text: string, q: string): string {
  if (!q) return esc(text);
  const i = text.toLowerCase().indexOf(q);
  if (i < 0) return esc(text);
  return esc(text.slice(0, i)) + `<mark>${esc(text.slice(i, i + q.length))}</mark>` + esc(text.slice(i + q.length));
}

function render() {
  const q = search.value.trim().toLowerCase();
  const html = groups
    .map(([group, rows]) => {
      const hits = rows.filter(([say, does]) => !q || `${group} ${say} ${does}`.toLowerCase().includes(q));
      if (!hits.length) return "";
      return `<section class="card group"><h2>${esc(group)}</h2>${hits
        .map(([say, does]) => `<div class="cmd"><div class="say">${mark(say, q)}</div><div class="does">${mark(does, q)}</div></div>`)
        .join("")}</section>`;
    })
    .join("");
  list.innerHTML = html || `<div class="empty">No commands match “${esc(search.value)}”.</div>`;
}

search.addEventListener("input", render);
engine<HelpGroup[]>("help")
  .then((g) => {
    groups = g;
    render();
  })
  .catch((err) => {
    list.innerHTML = `<div class="empty">${esc(String(err))}</div>`;
  });
