// Timeline, subtitles and page config of the long "15 secrets" video, built from the narration (data/long_eggs.json),
// the on-screen texts (data/easter_eggs.json) and the length of each recorded sentence.
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { localize } from "./subtitles.mjs";

const read = (f) => JSON.parse(fs.readFileSync(new URL(`../data/${f}`, import.meta.url), "utf8"));
const UI = {
  en: { kicker: "GTA 6", head: "secrets and easter eggs", label: "What you find", reward: "Reward", maptag: "Schematic map, not to scale. Not the game's map.",
    ill: "Our own illustration, not gameplay", closeBig: "Which one will you try first?", closeSmall: "Tell us in the comments" },
  es: { kicker: "GTA 6", head: "secretos y easter eggs", label: "Qué se encuentra", reward: "Recompensa", maptag: "Mapa esquemático, sin escala. No es el mapa del juego.",
    ill: "Ilustración propia, no es gameplay", closeBig: "¿Cuál será el primero en tu partida?", closeSmall: "Te leemos en los comentarios" },
};
const PART = 0.7;

// Seconds of a 16-bit mono WAV, and its samples.
export function wav(file) {
  const b = fs.readFileSync(file), i = b.indexOf("data") + 8;
  if (b.readUInt32LE(24) !== 48000 || b.readUInt16LE(22) !== 1) throw new Error(`${file}: expected 48 kHz mono`);
  return new Int16Array(b.buffer.slice(b.byteOffset + i, b.byteOffset + b.length - ((b.length - i) % 2)));
}

export function build(lang, dur) {   // dur(key) -> seconds of that sentence
  const GAP = lang === "en" ? 0.55 : 0.35;   // the English voice is faster: more time to read the steps, and past 8 minutes
  const N = read("long_eggs.json")[lang], cat = read("easter_eggs.json").eggs, lines = [], T = { eggs: [] };
  let t = 0;
  const say = (key, text, gap = GAP) => { const at = t, d = dur(key); lines.push({ key, text, at, end: at + d }); t += d + gap; return at; };
  t = 0.25; say("open", N.open, PART); T.open = [0, t]; say("note", N.note, PART); T.note = [T.open[1], t];
  const eggs = N.eggs.map(([id, a, b, c]) => {
    const e = {}, s = t; t += 0.3; say(`${id}-a`, a, PART); e.card = [s, t];
    e.steps = b.map((x, i) => say(`${id}-b${i}`, x, i === b.length - 1 ? PART : GAP + 0.15)); e.steps[0] -= 0.2; e.map = [e.card[1], t];
    say(`${id}-c`, c, 1.3); e.find = [e.map[1], t]; T.eggs.push(e);
    const egg = localize(cat.find((x) => x.id === id), lang);
    if (egg.steps.length !== b.length) throw new Error(`${id}: ${egg.steps.length} steps on screen, ${b.length} spoken`);
    return egg;
  });
  const s = t; t += 0.3; say("close", N.close, 0); T.close = [s, t + 6];   // six seconds free for the end screen
  return { lang, T, lines, duration: t + 6, title: N.title, eggs, ui: { ...UI[lang], note: N.note, thumb: N.thumb.join("<br>").replace(/^15 /, "") } };
}

// Spoken spellings back to how they are written.
const WRITE = [[/S O S|ese o ese/g, "SOS"], [/U F O/g, "UFO"], [/V F 5/g, "VF5"], [/two thousand and two|dos mil dos/g, "2002"],
  [/zero, one, zero, three, one, seven|cero, uno, cero, tres, uno, siete/g, "010317"], [/zero, eight, five, three, five, five|cero, ocho, cinco, tres, cinco, cinco/g, "085355"],
  [/zero, zero, seven, two|cero, cero, siete, dos/g, "0072"], [/zero, two, one, two|cero, dos, uno, dos/g, "0212"], [/three, six, one, two|tres, seis, uno, dos/g, "3612"],
  [/thirty-five dollars/g, "$35"], [/treinta y cinco dólares/g, "$35"], [/five thousand dollars/g, "$5,000"], [/cinco mil dólares/g, "$5.000"], [/word: truth/g, "word: TRUTH"], [/inglés: truth/g, "inglés: TRUTH"]];
const stamp = (t) => { const ms = Math.round(t * 1000), p = (n, w = 2) => String(n).padStart(w, "0"); return `${p(Math.floor(ms / 3600000))}:${p(Math.floor(ms / 60000) % 60)}:${p(Math.floor(ms / 1000) % 60)},${p(ms % 1000, 3)}`; };

export function srt(lines) {
  const cues = [];
  for (const l of lines) {
    const text = WRITE.reduce((s, [a, b]) => s.replace(a, b), l.text), parts = [];
    let cur = "";
    for (const w of text.split(" ")) {   // a cue ends at a sentence, or when it is full
      if (cur && (cur.length + w.length > 78 || (/[.?!]$/.test(cur) && cur.length > 24))) { parts.push(cur); cur = w; } else cur += (cur ? " " : "") + w;
    }
    if (cur.length < 14 && parts.length) parts[parts.length - 1] += ` ${cur}`; else parts.push(cur);
    const total = parts.reduce((n, p) => n + p.length, 0); let at = l.at;
    for (const p of parts) { const end = at + (l.end - l.at) * p.length / total; cues.push([at, end, p]); at = end; }
  }
  const two = (s) => { if (s.length <= 42) return s; const mid = s.length / 2, sp = [...s.matchAll(/ /g)].map((m) => m.index).sort((a, b) => Math.abs(a - mid) - Math.abs(b - mid))[0]; return `${s.slice(0, sp)}\n${s.slice(sp + 1)}`; };
  return cues.map(([a, b, s], i) => `${i + 1}\n${stamp(a)} --> ${stamp(b)}\n${two(s)}\n`).join("\n");
}

export const chapters = (v) => [["00:00", v.lang === "es" ? "Introducción" : "Intro"], ...v.eggs.map((e, i) => { const s = Math.floor(v.T.eggs[i].card[0]);
  return [`${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`, `${15 - i}. ${e.name}`]; })].map((x) => x.join(" ")).join("\n");

// node renderer/timeline.mjs: writes out/preview.<lang>.json with guessed lengths, to look at the page without voices.
if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  fs.mkdirSync("out", { recursive: true });
  for (const l of ["en", "es"]) { const v = build(l, () => 4); fs.writeFileSync(`out/preview.${l}.json`, JSON.stringify(v)); console.log(l, v.duration.toFixed(0), "s"); }
}
