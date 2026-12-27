// Minimal YouTube Data API v3 client (no dependencies): OAuth refresh, resumable upload, thumbnail, playlists.
// Credentials come only from the environment (GitHub Secrets): YOUTUBE_CLIENT_ID, YOUTUBE_CLIENT_SECRET,
// YOUTUBE_REFRESH_TOKEN. Nothing secret is ever printed.
import fs from "node:fs";

export const API = "https://www.googleapis.com/youtube/v3", UP = "https://www.googleapis.com/upload/youtube/v3";
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const RETRY = [409, 429, 500, 502, 503, 504];
let token = null;
// A connection left open during a long render is dead when it is used again: a request that never got an answer is sent again.
// Not used for the video bytes, which resume on their own.
async function net(url, opts, tries = 4) {
  for (let k = 1; ; k++) {
    try { return await fetch(url, opts); }
    catch (e) { if (k >= tries) throw new Error(`no connection: ${e.cause?.code || e.message}`); await sleep(2000 * k); }
  }
}

export function hasCredentials() {
  return ["YOUTUBE_CLIENT_ID", "YOUTUBE_CLIENT_SECRET", "YOUTUBE_REFRESH_TOKEN"].every((k) => process.env[k]);
}

export async function accessToken() {
  if (token && token.exp > Date.now() + 60000) return token.value;
  const r = await net("https://oauth2.googleapis.com/token", {
    method: "POST", headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({ client_id: process.env.YOUTUBE_CLIENT_ID, client_secret: process.env.YOUTUBE_CLIENT_SECRET,
      refresh_token: process.env.YOUTUBE_REFRESH_TOKEN, grant_type: "refresh_token" }),
  });
  const j = await r.json();
  if (!r.ok) throw new Error(`OAuth refresh failed: ${j.error || r.status} ${j.error_description || ""}`.trim());
  token = { value: j.access_token, exp: Date.now() + j.expires_in * 1000 };
  return token.value;
}

// JSON call with retries on transient errors (409 right after playlist creation, 5xx, 429).
export async function call(method, url, body, what, attempts = 5) {
  for (let a = 1; ; a++) {
    const r = await net(url, { method, headers: { Authorization: `Bearer ${await accessToken()}`, ...(body ? { "Content-Type": "application/json" } : {}) },
                                 body: body ? JSON.stringify(body) : undefined });
    if (r.ok) return r.status === 204 ? null : r.json();
    const text = await r.text();
    if (!RETRY.includes(r.status) || a >= attempts) throw new Error(`${what}: HTTP ${r.status} ${text.slice(0, 300)}`);
    console.log(`[youtube] ${what}: HTTP ${r.status}, retry ${a}/${attempts - 1}`);
    await sleep(5000 * a);
  }
}

export async function bestEffort(fn, what) {
  try { return await fn(); } catch (e) { console.log(`[youtube] WARNING ${what} failed: ${e.message}`); return null; }
}

// Resumable upload in 16 MB chunks; after a network error it asks the server how much it has and resumes.
export async function uploadVideo(file, meta, status) {
  const size = fs.statSync(file).size;
  const init = await net(`${UP}/videos?uploadType=resumable&part=snippet,status`, {
    method: "POST",
    headers: { Authorization: `Bearer ${await accessToken()}`, "Content-Type": "application/json; charset=UTF-8",
               "X-Upload-Content-Type": "video/mp4", "X-Upload-Content-Length": String(size) },
    body: JSON.stringify({ snippet: meta, status }),
  });
  if (!init.ok) throw new Error(`videos.insert: HTTP ${init.status} ${(await init.text()).slice(0, 400)}`);
  const session = init.headers.get("location");
  const fd = fs.openSync(file, "r"), CHUNK = 16 * 1024 * 1024;
  let offset = 0, fails = 0;
  try {
    while (true) {
      const end = Math.min(size, offset + CHUNK), buf = Buffer.alloc(end - offset);
      fs.readSync(fd, buf, 0, buf.length, offset);
      let r;
      try {
        r = await fetch(session, { method: "PUT", headers: { Authorization: `Bearer ${await accessToken()}`,
          "Content-Length": String(buf.length), "Content-Range": `bytes ${offset}-${end - 1}/${size}` }, body: buf });
      } catch (e) { r = { status: 0, error: e }; }
      if (r.status === 200 || r.status === 201) return (await r.json()).id;
      if (r.status === 308) { const range = r.headers.get("range"); offset = range ? Number(range.split("-")[1]) + 1 : 0; fails = 0;
                              console.log(`[youtube] upload ${Math.round((100 * offset) / size)}%`); continue; }
      if (r.status && !RETRY.includes(r.status)) throw new Error(`upload: HTTP ${r.status} ${(await r.text()).slice(0, 300)}`);
      if (++fails > 6) throw new Error(`upload failed after retries (${r.status || r.error})`);
      await sleep(4000 * fails);
      const q = await fetch(session, { method: "PUT", headers: { Authorization: `Bearer ${await accessToken()}`,
        "Content-Length": "0", "Content-Range": `bytes */${size}` } }).catch(() => null);
      if (q && (q.status === 200 || q.status === 201)) return (await q.json()).id;
      if (q && q.status === 308) { const range = q.headers.get("range"); offset = range ? Number(range.split("-")[1]) + 1 : 0; }
    }
  } finally { fs.closeSync(fd); }
}

export async function setThumbnail(videoId, jpg) {
  const r = await net(`${UP}/thumbnails/set?videoId=${videoId}&uploadType=media`, {
    method: "POST", headers: { Authorization: `Bearer ${await accessToken()}`, "Content-Type": "image/jpeg" }, body: fs.readFileSync(jpg) });
  if (!r.ok) throw new Error(`thumbnails.set: HTTP ${r.status} ${(await r.text()).slice(0, 300)}`);
}

const playlists = new Map();
// Change an uploaded video's privacy. containsSyntheticMedia is not returned by videos.list, so it is resent.
export async function setVideoPrivacy(videoId, privacyStatus) {
  await call("PUT", `${API}/videos?part=status`, { id: videoId, status: { privacyStatus, selfDeclaredMadeForKids: false,
    containsSyntheticMedia: false, license: "youtube", embeddable: true, publicStatsViewable: true } }, "videos.update");
}

// Find (or create) a series playlist; a public video makes it public too.
// New playlists get the searchable description from data/channel.json (same text as scripts/channel.mjs apply).
function playlistDescription(title) {
  try {
    const cfg = JSON.parse(fs.readFileSync("data/channel.json", "utf8"));
    const key = Object.keys(cfg.playlists).find((k) => title === k || title.startsWith(k + " ·"));
    if (key) return cfg.playlists[key] + (title.endsWith("Shorts") ? " Quick 5-second Shorts." : "") + "\n\n" + cfg.playlist_footer;
  } catch {}
  return `${title} quizzes by The Guess Gallery.`;
}

export async function ensurePlaylist(title, privacyStatus) {
  if (!playlists.has(title)) {
    let page = "", found = null;
    do {
      const j = await call("GET", `${API}/playlists?part=snippet,status&mine=true&maxResults=50${page ? "&pageToken=" + page : ""}`, null, "playlists.list");
      found = j.items.find((p) => p.snippet.title === title) || found; page = j.nextPageToken || "";
    } while (!found && page);
    // A public video in a private playlist stays hidden there: make the series playlist public with it.
    if (found && privacyStatus === "public" && found.status?.privacyStatus !== "public")
      await call("PUT", `${API}/playlists?part=snippet,status`, { id: found.id, snippet: { title: found.snippet.title,
        description: found.snippet.description || "" }, status: { privacyStatus: "public" } }, "playlists.update");
    const id = found ? found.id : (await call("POST", `${API}/playlists?part=snippet,status`,
      { snippet: { title: title.slice(0, 150), description: playlistDescription(title) }, status: { privacyStatus } }, "playlists.insert")).id;
    playlists.set(title, id);
  }
  return playlists.get(title);
}

export async function addToPlaylist(videoId, title, privacyStatus) {
  await ensurePlaylist(title, privacyStatus);
  await call("POST", `${API}/playlistItems?part=snippet`,
    { snippet: { playlistId: playlists.get(title), resourceId: { kind: "youtube#video", videoId } } }, "playlistItems.insert");
}
