// Render the long 16:9 "15 secrets" video: node renderer/render_long.mjs --lang en --voices <dir> [--out out/long] [--frames 12.5,60]
// <dir>/<key>.wav holds one recorded sentence each. --frames only saves stills at those seconds (no video).
import fs from "node:fs";
import path from "node:path";
import http from "node:http";
import { spawn } from "node:child_process";
import { chromium } from "playwright";
import { build, chapters, srt, wav } from "./timeline.mjs";

const args = process.argv.slice(2), opt = (n, d) => { const i = args.indexOf(`--${n}`); return i >= 0 ? args[i + 1] : d; };
const lang = opt("lang", "en"), voices = opt("voices"), out = path.resolve(opt("out", "out/long")), FPS = 25, WORKERS = Number(opt("workers", "4")), SR = 48000;
fs.mkdirSync(out, { recursive: true });
const pcm = {}, sound = (k) => (pcm[k] ??= wav(path.join(voices, `${k}.wav`)));
const v = build(lang, (k) => sound(k).length / SR), stem = path.join(out, `secrets-15.${lang}`);
const run = (a, input) => new Promise((ok, bad) => { const p = spawn("ffmpeg", ["-y", "-loglevel", "error", ...a], { stdio: [input ? "pipe" : "ignore", "inherit", "inherit"] }); p.on("error", bad); p.on("close", (c) => (c ? bad(new Error(`ffmpeg ${c}`)) : ok())); });

const types = { ".html": "text/html; charset=utf-8", ".js": "text/javascript", ".svg": "image/svg+xml", ".jpg": "image/jpeg" }, root = path.resolve(".");
const server = http.createServer((q, r) => { const f = path.join(root, decodeURIComponent(new URL(q.url, "http://x").pathname)); if (!f.startsWith(root)) { r.writeHead(403); return r.end(); }
  fs.readFile(f, (e, d) => { r.writeHead(e ? 404 : 200, { "Content-Type": types[path.extname(f)] || "application/octet-stream" }); r.end(e ? "" : d); }); });
await new Promise((r) => server.listen(0, "127.0.0.1", r));
const browser = await chromium.launch({ headless: true });
async function open() {
  const page = await browser.newPage({ viewport: { width: 1920, height: 1080 } });
  page.on("pageerror", (e) => { console.error("[page]", e.message); process.exitCode = 1; });
  await page.goto(`http://127.0.0.1:${server.address().port}/renderer/long.html`, { waitUntil: "networkidle" });
  await page.evaluate((c) => window.initLong(c), v); return page;
}
const still = async (page, t, file) => { await page.evaluate((x) => window.renderAtTime(x), t); await page.screenshot({ path: file, type: "jpeg", quality: 90 }); };

const first = await open(), bad = await first.evaluate(() => window.overflows());
if (bad.length) { console.error("[text does not fit]\n" + bad.join("\n")); process.exit(1); }
await still(first, -1, `${stem}.thumb.big.jpg`);
await run(["-i", `${stem}.thumb.big.jpg`, "-vf", "scale=1280:720:flags=lanczos", "-q:v", "2", `${stem}.jpg`]); fs.rmSync(`${stem}.thumb.big.jpg`);
if (opt("frames")) { for (const t of opt("frames").split(",").map(Number)) await still(first, t, `${stem}.${t}.jpg`); await browser.close(); server.close(); process.exit(); }

// Music: a soft pad and arpeggio of our own. Each secret has its own key and fades out before the next one.
function music(n) {
  const L = new Float32Array(n), PROG = [[110, 130.81, 164.81], [87.31, 110, 130.81], [130.81, 164.81, 196], [98, 123.47, 146.83]], KEYS = [0, 3, -2, 5, 1];
  const parts = [[0, v.T.note[1]], ...v.T.eggs.map((e) => [e.card[0], e.find[1]]), [v.T.close[0], v.duration]];
  parts.forEach(([a, b], k) => { const mul = 2 ** (KEYS[k % KEYS.length] / 12), W = 2 * Math.PI;
    for (let i = Math.floor(a * SR), e = Math.min(n, Math.floor(b * SR)); i < e; i++) {
      const t = Math.max(0, i / SR - a), ch = PROG[Math.floor(t / 4) % 4], x = t % 4, swell = Math.min(1, x / .5, (4 - x) / .5), step = Math.floor(t * 2), f = ch[[0, 2, 1, 2][step % 4]] * 4 * mul, y = t % .5;
      const pad = ch.reduce((s, h, j) => s + Math.sin(W * h * mul * t) + .4 * Math.sin(W * h * 2.004 * mul * t + j), 0) * .07 * swell;
      L[i] = (pad + .06 * Math.sin(W * f * t) * Math.min(1, y / .01) * Math.exp(-6 * y)) * Math.min(1, t / .8, (b - a - t) / 1.1);
    } });
  return L;
}
const n = Math.ceil(v.duration * SR), voice = new Float32Array(n);
for (const l of v.lines) { const s = sound(l.key), o = Math.round(l.at * SR); for (let i = 0; i < s.length; i++) voice[o + i] = s[i] / 32768; }
fs.writeFileSync(`${stem}.voice.raw`, Buffer.from(voice.buffer)); fs.writeFileSync(`${stem}.music.raw`, Buffer.from(music(n).buffer));
const raw = (f) => ["-f", "f32le", "-ar", String(SR), "-ac", "1", "-i", f];
await run([...raw(`${stem}.voice.raw`), ...raw(`${stem}.music.raw`), "-filter_complex",
  "[0]loudnorm=I=-17.5:TP=-4:LRA=9,aresample=48000[v];[1]loudnorm=I=-34:TP=-9,aresample=48000[m];[v][m]amix=inputs=2:normalize=0,alimiter=limit=0.8:level=disabled,pan=stereo|c0=c0|c1=c0", "-c:a", "aac", "-b:a", "192k", `${stem}.m4a`]);

// Frames in parallel: each worker draws its own stretch, then the stretches are joined without encoding again.
const total = Math.round(v.duration * FPS), t0 = Date.now();
await Promise.all(Array.from({ length: WORKERS }, async (_, w) => {
  const page = w ? await open() : first, from = Math.floor(total * w / WORKERS), to = Math.floor(total * (w + 1) / WORKERS);
  const ff = spawn("ffmpeg", ["-y", "-loglevel", "error", "-f", "image2pipe", "-vcodec", "mjpeg", "-r", String(FPS), "-i", "-", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "veryfast", "-crf", "20", "-g", "50", "-threads", "1", `${stem}.${w}.mp4`], { stdio: ["pipe", "inherit", "inherit"] });
  const done = new Promise((ok, no) => ff.on("close", (c) => (c ? no(new Error(`ffmpeg ${c}`)) : ok())));
  for (let f = from; f < to; f++) { await page.evaluate((t) => window.renderAtTime(t), f / FPS); if (!ff.stdin.write(await page.screenshot({ type: "jpeg", quality: 90 }))) await new Promise((r) => ff.stdin.once("drain", r)); if ((f - from) % 1000 === 0) console.log(`[${lang}/${w}] ${f - from}/${to - from} ${((Date.now() - t0) / 1000).toFixed(0)} s`); }
  ff.stdin.end(); await done;
}));
await browser.close(); server.close();
fs.writeFileSync(`${stem}.txt`, Array.from({ length: WORKERS }, (_, w) => `file '${path.basename(stem)}.${w}.mp4'`).join("\n"));
await run(["-f", "concat", "-safe", "0", "-i", `${stem}.txt`, "-i", `${stem}.m4a`, "-map", "0:v", "-map", "1:a", "-c", "copy", "-movflags", "+faststart", `${stem}.mp4`]);
for (const f of [`${stem}.voice.raw`, `${stem}.music.raw`, `${stem}.m4a`, `${stem}.txt`, ...Array.from({ length: WORKERS }, (_, w) => `${stem}.${w}.mp4`)]) fs.rmSync(f);
fs.writeFileSync(`${stem}.srt`, srt(v.lines));
fs.writeFileSync(`${stem}.json`, JSON.stringify({ lang, title: v.title, duration: v.duration, chapters: chapters(v), T: v.T }, null, 1));
console.log(`[long] ${stem}.mp4 ${v.duration.toFixed(1)} s, drawn in ${((Date.now() - t0) / 1000).toFixed(0)} s`);
