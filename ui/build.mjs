// Bundles each screen into one plain script (no modules: Android loads them from
// file:// where ES modules are blocked) and copies the pages next to them.
//   node build.mjs            both apps
//   node build.mjs desktop    the Windows app's pages -> desktop/dist
//   node build.mjs android    the Android app's pages -> android/app/src/main/assets/ui
import * as esbuild from "esbuild";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.dirname(fileURLToPath(import.meta.url));
const apps = {
  desktop: { out: "../desktop/dist", pages: ["bar", "settings", "commands", "dictionary"] },
  android: { out: "../android/app/src/main/assets/ui", pages: ["blob", "home"] },
};

const only = process.argv[2];
for (const [name, app] of Object.entries(apps)) {
  if (only && only !== name) continue;
  const out = path.resolve(root, app.out);
  fs.rmSync(out, { recursive: true, force: true });
  fs.mkdirSync(out, { recursive: true });
  await esbuild.build({
    entryPoints: app.pages.map((p) => path.join(root, name, `${p}.ts`)),
    outdir: out,
    bundle: true,
    format: "iife",
    target: ["chrome90", "safari15"],
    minify: true,
    legalComments: "none",
    logLevel: "warning",
  });
  for (const file of fs.readdirSync(path.join(root, name)))
    if (/\.(html|css|svg|png)$/.test(file)) fs.copyFileSync(path.join(root, name, file), path.join(out, file));
  fs.copyFileSync(path.join(root, "shared", "theme.css"), path.join(out, "theme.css"));
  console.log(`${name}: ${app.pages.length} pages -> ${path.relative(path.resolve(root, ".."), out)}`);
}
