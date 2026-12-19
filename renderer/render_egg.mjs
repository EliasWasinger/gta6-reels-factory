// Render GTA 6 easter egg Shorts (renderer/egg.html) to MP4, one per egg that has art.
// Frames come from Playwright screenshots piped into x264; the music is synthesized here
// (a slow synthwave chord loop), so the audio is ours too and carries no Content ID risk.
//
// Every egg is rendered once per language (English first, then Spanish), each with its own subtitles.
//
// Usage: node renderer/render_egg.mjs [id ...] [--out out/eggs] [--langs en,es]
// Output: <out>/reels/<id>.<lang>.mp4 + .srt and <out>/manifest.json (same shape as the Kaggle notebooks).
import fs from "node:fs";
import path from "node:path";
import http from "node:http";
import { spawn } from "node:child_process";
import { chromium } from "playwright";

const args = process.argv.slice(2);
const opt = (name, def) => { const i = args.indexOf(`--${name}`); return i >= 0 ? args[i + 1] : def; };
const outDir = path.resolve(opt("out", "out/eggs"));
const ids = args.filter((a, i) => !a.startsWith("--") && !["--out", "--langs"].includes(args[i - 1]));
const LANGS = opt("langs", "en,es").split(",");
const fps = Number(process.env.RENDER_FPS || 25);
const catalog = JSON.parse(fs.readFileSync("data/easter_eggs.json", "utf8"));
const eggs = catalog.eggs.filter((e) => e.art && fs.existsSync(`renderer/art/${e.art}.svg`) && (!ids.length || ids.includes(e.id)));
if (!eggs.length) throw new Error("no egg with art to render");

function run(cmd, argv) {
  return new Promise((resolve, reject) => {
    const p = spawn(cmd, argv, { stdio: ["ignore", "inherit", "inherit"] });
    p.on("error", reject);
    p.on("close", (code) => (code === 0 ? resolve() : reject(new Error(`${cmd} exited with ${code}`))));
  });
}

const root = path.resolve(".");
const types = { ".html": "text/html; charset=utf-8", ".svg": "image/svg+xml", ".json": "application/json" };
const server = http.createServer((req, res) => {
  const file = path.join(root, decodeURIComponent(new URL(req.url, "http://x").pathname));
  if (!file.startsWith(root)) { res.writeHead(403); return res.end(); }
  fs.readFile(file, (err, data) => {
    if (err) { res.writeHead(404); return res.end(); }
    res.writeHead(200, { "Content-Type": types[path.extname(file)] || "application/octet-stream" });
    res.end(data);
  });
});
await new Promise((r) => server.listen(0, "127.0.0.1", r));
const url = `http://127.0.0.1:${server.address().port}/renderer/egg.html?render=1`;

// Am - F - C - G, 2 s per chord: soft detuned pad plus a plucked arpeggio, faded in and out.
function musicExpr(d) {
  const chord = (n) => `if(eq(mod(floor(t/2),4),0),${n[0]},if(eq(mod(floor(t/2),4),1),${n[1]},if(eq(mod(floor(t/2),4),2),${n[2]},${n[3]})))`;
  const root = chord([110, 87.31, 130.81, 98]), third = chord([130.81, 110, 164.81, 123.47]), fifth = chord([164.81, 130.81, 196, 146.83]);
  const pad = `0.10*(sin(2*PI*${root}*t)+sin(2*PI*${root}*1.003*t)+0.7*sin(2*PI*${third}*2*t)+0.6*sin(2*PI*${fifth}*2*t))`;
  const step = "mod(floor(t*4),4)";
  const arpF = `if(eq(${step},0),${root}*4,if(eq(${step},1),${third}*4,if(eq(${step},2),${fifth}*4,${third}*4)))`;
  const arp = `0.07*sin(2*PI*${arpF}*t)*exp(-9*mod(t,0.25))`;
  const env = `min(1,t/1.5)*min(1,(${d}-t)/1.5)`;
  return `(${pad}+${arp})*${env}`;
}

// Subtitles: the same text and timing as the on-screen animation (renderer/egg.html, T and step reveal).
const srtTime = (t) => { const ms = Math.round(t * 1000), h = Math.floor(ms / 3600000), m = Math.floor(ms / 60000) % 60, sec = Math.floor(ms / 1000) % 60;
  return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}:${String(sec).padStart(2, "0")},${String(ms % 1000).padStart(3, "0")}`; };
export function subtitles(egg, ui, T = { hook: [0, 3.5], map: [3.5, 15.5], art: [15.5, 24], outro: [24, 27] }) {
  const cues = [[T.hook[0], T.hook[1], `${egg.hook}\n${ui.sub.replace(" ↓", "")}`]];
  const n = egg.steps.length, span = T.map[1] - T.map[0];
  const at = (i) => T.map[0] + span * (0.12 + i * (0.7 / n));
  cues.push([T.map[0], at(0), egg.region]);
  egg.steps.forEach((st, i) => cues.push([at(i), i + 1 < n ? at(i + 1) : T.map[1], `${i + 1}. ${st}`]));
  cues.push([T.art[0], T.art[0] + (T.art[1] - T.art[0]) / 2, egg.see]);
  if (egg.reward) cues.push([T.art[0] + (T.art[1] - T.art[0]) / 2, T.art[1], `${ui.reward}: ${egg.reward}`]);
  cues.push([T.outro[0], T.outro[1], `${ui.outro}\n${ui.follow}`]);
  return cues.map(([a, b, txt], k) => `${k + 1}\n${srtTime(a)} --> ${srtTime(b)}\n${txt.replace(/\s*\p{Extended_Pictographic}\uFE0F?/gu, "")}\n`).join("\n");
}

fs.mkdirSync(path.join(outDir, "reels"), { recursive: true });
const browser = await chromium.launch({ headless: true });
const manifest = { config: { mode: "eggs" }, videos: [{ source: "data/easter_eggs.json", reels: [] }] };
try {
  for (const base of eggs) for (const lang of LANGS) {
    const t0 = Date.now();
    const page = await browser.newPage({ viewport: { width: 1080, height: 1920 }, deviceScaleFactor: 1 });
    page.on("pageerror", (e) => console.error(`[page ${egg.id}] ${e.message}`));
    await page.goto(url, { waitUntil: "networkidle" });
    const egg = await page.evaluate(([e, l]) => window.localize(e, l), [base, lang]);
    const ui = await page.evaluate((l) => window.EGG_UI[l] || window.EGG_UI.en, lang);
    await page.evaluate((c) => window.initScene(c), egg);
    const duration = await page.evaluate("window.SCENE_DURATION");
    const stem = `${egg.id}.${lang}`;
    const silent = path.join(outDir, `${stem}.video.mp4`), music = path.join(outDir, `${stem}.wav`);
    const ff = spawn("ffmpeg", ["-y", "-loglevel", "error", "-f", "image2pipe", "-vcodec", "mjpeg", "-r", String(fps), "-i", "-",
      "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "faster", "-crf", "20", "-tune", "animation", "-an", silent],
      { stdio: ["pipe", "inherit", "inherit"] });
    const done = new Promise((res, rej) => { ff.on("error", rej); ff.on("close", (c) => (c === 0 ? res() : rej(new Error(`ffmpeg ${c}`)))); });
    for (let f = 0; f < Math.round(duration * fps); f++) {
      await page.evaluate((t) => window.renderAtTime(t), f / fps);
      const buf = await page.screenshot({ type: "jpeg", quality: 92 });
      if (!ff.stdin.write(buf)) await new Promise((r) => ff.stdin.once("drain", r));
    }
    ff.stdin.end();
    await done;
    await page.close();
    await run("ffmpeg", ["-y", "-loglevel", "error", "-f", "lavfi", "-i", `aevalsrc='${musicExpr(duration)}':s=48000:d=${duration}`,
      "-af", "loudnorm=I=-16:TP=-1.5", "-ac", "2", music]);
    const file = `reels/${stem}.mp4`, captions = `reels/${stem}.srt`;
    fs.writeFileSync(path.join(outDir, captions), subtitles(egg, ui));
    await run("ffmpeg", ["-y", "-loglevel", "error", "-i", silent, "-i", music, "-map", "0:v", "-map", "1:a", "-c:v", "copy",
      "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", path.join(outDir, file)]);
    fs.rmSync(silent); fs.rmSync(music);
    manifest.videos[0].reels.push({ file, captions, lang, twin: lang === LANGS[0] ? null : `reels/${egg.id}.${LANGS[0]}.mp4`,
      egg: egg.id, label: egg.name, crash_at: 0, start: 0, end: duration,
      score: egg.confidence === "both" ? 2 : 1, region: egg.region, steps: egg.steps, see: egg.see, reward: egg.reward });
    console.log(`[render] ${stem}: ${duration}s in ${((Date.now() - t0) / 1000).toFixed(0)} s -> ${file}`);
  }
} finally {
  await browser.close();
  server.close();
}
fs.writeFileSync(path.join(outDir, "manifest.json"), JSON.stringify(manifest, null, 2));
console.log(`[render] ${manifest.videos[0].reels.length} egg Shorts -> ${outDir}`);
