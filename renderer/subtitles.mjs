// Egg text per language and the SRT subtitles built from it, with the same timing as renderer/egg.html.
// No browser needed: `node renderer/subtitles.mjs [--out out/eggs]` writes reels/<id>.<lang>.srt for every egg with art.
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

export const UI = JSON.parse(fs.readFileSync(new URL("../data/egg_ui.json", import.meta.url), "utf8"));
export const LANGS = ["en", "es"];   // English first, then Spanish
export const T = { hook: [0, 3.5], map: [3.5, 15.5], art: [15.5, 24], outro: [24, 27] };   // keep in step with egg.html

// The egg in one language: its "es" block overrides the English fields.
export const localize = (egg, lang) => (lang === "en" || !egg[lang] ? { ...egg, lang: "en" } : { ...egg, ...egg[lang], lang });

const srtTime = (t) => {
  const ms = Math.round(t * 1000), p = (n, w = 2) => String(n).padStart(w, "0");
  return `${p(Math.floor(ms / 3600000))}:${p(Math.floor(ms / 60000) % 60)}:${p(Math.floor(ms / 1000) % 60)},${p(ms % 1000, 3)}`;
};

export function subtitles(egg, ui = UI[egg.lang] || UI.en) {
  const cues = [[T.hook[0], T.hook[1], `${egg.hook}\n${ui.sub.replace(" ↓", "")}`]];
  const n = egg.steps.length, span = T.map[1] - T.map[0];
  const at = (i) => T.map[0] + span * (0.12 + i * (0.7 / n));   // when step i appears in egg.html
  cues.push([T.map[0], at(0), egg.region]);
  egg.steps.forEach((st, i) => cues.push([at(i), i + 1 < n ? at(i + 1) : T.map[1], `${i + 1}. ${st}`]));
  const mid = T.art[0] + (T.art[1] - T.art[0]) / 2;
  cues.push([T.art[0], egg.reward ? mid : T.art[1], egg.see]);
  if (egg.reward) cues.push([mid, T.art[1], `${ui.reward}: ${egg.reward}`]);
  cues.push([T.outro[0], T.outro[1], `${ui.outro}\n${ui.follow}`]);
  const clean = (s) => s.replace(/\s*\p{Extended_Pictographic}\uFE0F?/gu, "");
  return cues.map(([a, b, txt], k) => `${k + 1}\n${srtTime(a)} --> ${srtTime(b)}\n${clean(txt)}\n`).join("\n");
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const i = process.argv.indexOf("--out"), out = path.resolve(i > 0 ? process.argv[i + 1] : "out/eggs");
  const eggs = JSON.parse(fs.readFileSync("data/easter_eggs.json", "utf8")).eggs.filter((e) => e.art);
  fs.mkdirSync(path.join(out, "reels"), { recursive: true });
  for (const e of eggs) for (const l of LANGS) fs.writeFileSync(path.join(out, "reels", `${e.id}.${l}.srt`), subtitles(localize(e, l)));
  console.log(`[subtitles] ${eggs.length * LANGS.length} SRT files -> ${out}/reels`);
}
