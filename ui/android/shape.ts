// The blob: a circle whose edge wobbles. At rest it has the same gentle lumps as the
// app icon; when you talk the lumps grow and drift with your voice.

export function blobPath(cx: number, cy: number, r: number, t = 0, amp = 0, points = 72): string {
  let d = "";
  for (let i = 0; i < points; i++) {
    const a = (i / points) * Math.PI * 2;
    const rest = 0.03 * Math.sin(2 * a + 0.7) + 0.02 * Math.sin(3 * a + 2.2);
    const live =
      0.5 * Math.sin(2 * a + t * 1.6 + 0.7) + 0.32 * Math.sin(3 * a - t * 2.2 + 2.2) + 0.2 * Math.sin(5 * a + t * 3.3 + 1.3);
    const k = 1 + rest + amp * live;
    d += (i ? "L" : "M") + (cx + r * k * Math.cos(a)).toFixed(2) + " " + (cy + r * k * Math.sin(a)).toFixed(2);
  }
  return d + "Z";
}

/** Gradient stops for each look: [highlight, light, middle, deep]. */
export const palettes = {
  idle: ["#ffffff", "#cbd9ec", "#6489bd", "#3a5785"],
  listening: ["#f2f7ff", "#8fb5ee", "#3f76cc", "#2b5598"],
  paused: ["#ffffff", "#d6dee9", "#9aa8bc", "#77869c"],
  error: ["#fff6f5", "#f2b3af", "#d9534f", "#a93a36"],
} as const;

export function blobSvg(size: number, look: keyof typeof palettes, id: string, extra = ""): string {
  const [a, b, c, d] = palettes[look];
  const r = size * 0.4;
  return `<svg viewBox="0 0 ${size} ${size}" width="${size}" height="${size}" aria-hidden="true">
  <defs><radialGradient id="${id}" cx="34%" cy="27%" r="80%">
    <stop offset="0" stop-color="${a}"/><stop offset=".3" stop-color="${b}"/>
    <stop offset=".74" stop-color="${c}"/><stop offset="1" stop-color="${d}"/></radialGradient></defs>
  <path d="${blobPath(size / 2, size / 2, r)}" fill="url(#${id})" stroke="rgba(255,255,255,.35)" stroke-width="1"/>${extra}
</svg>`;
}
