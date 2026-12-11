// Draws VoiceType's icons (app, tray states, Android launcher) as SVG and renders them
// to PNG with Chromium. Run: node icons/render.cjs   (needs Playwright's Chromium)
const fs = require("fs");
const path = require("path");
const { chromium } = require("playwright");

const OUT = path.join(__dirname, "out");

// A soft blob rather than a perfect circle: the same shape that floats over apps on Android.
// The radius drifts with two slow waves, so it reads as one organic shape, not a polygon.
function blob(cx, cy, r, n = 72) {
  const pts = [];
  for (let i = 0; i < n; i++) {
    const a = (i / n) * Math.PI * 2;
    const k = 1 + 0.03 * Math.sin(2 * a + 0.7) + 0.02 * Math.sin(3 * a + 2.2);
    pts.push([cx + Math.cos(a) * r * k, cy + Math.sin(a) * r * k]);
  }
  let d = `M${pts[0][0].toFixed(1)} ${pts[0][1].toFixed(1)}`;
  for (let i = 0; i < n; i++) {
    const p0 = pts[(i - 1 + n) % n], p1 = pts[i], p2 = pts[(i + 1) % n], p3 = pts[(i + 2) % n];
    const c1 = [p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6];
    const c2 = [p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6];
    d += ` C${c1.map((v) => v.toFixed(1)).join(" ")} ${c2.map((v) => v.toFixed(1)).join(" ")} ${p2.map((v) => v.toFixed(1)).join(" ")}`;
  }
  return d + "Z";
}

const PALETTES = {
  idle: ["#F7FAFE", "#A9C0DE", "#6489BD", "#45679A"],
  listening: ["#EEF5FF", "#7FA8E6", "#3F76CC", "#2B5598"],
  paused: ["#F7F9FC", "#C3CDDA", "#8E9BB0", "#6F7C91"],
  error: ["#FFF4F3", "#EE9C97", "#D9534F", "#A93A36"],
};

function mic(scale = 1, stroke = 56) {
  const s = (v) => v * scale;
  return `<rect x="${s(436)}" y="${s(232)}" width="${s(152)}" height="${s(300)}" rx="${s(76)}" fill="#fff"/>
  <g fill="none" stroke="#fff" stroke-width="${s(stroke)}" stroke-linecap="round">
    <path d="M${s(332)} ${s(476)} a${s(180)} ${s(180)} 0 0 0 ${s(360)} 0"/>
    <path d="M${s(512)} ${s(658)} v${s(104)}"/>
    <path d="M${s(410)} ${s(772)} h${s(204)}"/>
  </g>`;
}

function glyph(kind, scale) {
  const s = (v) => v * scale;
  if (kind === "paused")
    return `<rect x="${s(380)}" y="${s(300)}" width="${s(96)}" height="${s(424)}" rx="${s(40)}" fill="#fff"/>
            <rect x="${s(548)}" y="${s(300)}" width="${s(96)}" height="${s(424)}" rx="${s(40)}" fill="#fff"/>`;
  if (kind === "error")
    return `<rect x="${s(458)}" y="${s(250)}" width="${s(108)}" height="${s(340)}" rx="${s(54)}" fill="#fff"/>
            <circle cx="${s(512)}" cy="${s(720)}" r="${s(62)}" fill="#fff"/>`;
  return mic(scale, kind === "tray" ? 76 : 56);
}

function icon({ size = 1024, state = "idle", pad = 0.05, tray = false }) {
  const [hi, light, mid, deep] = PALETTES[state];
  const scale = size / 1024;
  const r = 512 * (1 - pad) * scale / 1.05; // leave room for the wobble
  const c = 512 * scale;
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${size}" height="${size}" viewBox="0 0 ${size} ${size}">
  <defs>
    <radialGradient id="body" cx="32%" cy="24%" r="86%">
      <stop offset="0" stop-color="${hi}"/>
      <stop offset="0.3" stop-color="${light}"/>
      <stop offset="0.72" stop-color="${mid}"/>
      <stop offset="1" stop-color="${deep}"/>
    </radialGradient>
    <linearGradient id="gloss" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="#fff" stop-opacity="0.85"/>
      <stop offset="1" stop-color="#fff" stop-opacity="0"/>
    </linearGradient>
  </defs>
  <path d="${blob(c, c, r)}" fill="url(#body)"/>
  ${tray ? "" : `<path d="${blob(c, c, r)}" fill="none" stroke="#fff" stroke-opacity="0.35" stroke-width="${10 * scale}"/>`}
  <g opacity="0.97">${glyph(tray && state !== "paused" && state !== "error" ? "tray" : state, scale)}</g>
</svg>`;
}

async function render(page, svg, file, size) {
  await page.setViewportSize({ width: size, height: size });
  await page.setContent(`<html><body style="margin:0;background:transparent">${svg}</body></html>`);
  await page.screenshot({ path: file, omitBackground: true, clip: { x: 0, y: 0, width: size, height: size } });
}

(async () => {
  fs.mkdirSync(OUT, { recursive: true });
  const browser = await chromium.launch();
  const page = await browser.newPage({ deviceScaleFactor: 1 });
  await render(page, icon({ size: 1024 }), path.join(OUT, "app-1024.png"), 1024);
  fs.writeFileSync(path.join(OUT, "app.svg"), icon({ size: 1024 }));
  for (const state of Object.keys(PALETTES))
    await render(page, icon({ size: 32, state, pad: 0.02, tray: true }), path.join(OUT, `tray-${state}.png`), 32);
  await browser.close();
  console.log("icons in", OUT);
})();
