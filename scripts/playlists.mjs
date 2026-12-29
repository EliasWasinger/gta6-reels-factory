// Marathon playlists: groups the channel's videos so viewers keep watching (same file in every channel repo, rules in data/playlists.json).
//   node scripts/playlists.mjs inspect        real state: every playlist, its privacy and the videos in no playlist
//   node scripts/playlists.mjs sync [--dry]   creates the playlists of the config, adds what is missing, shows the ones listed in "show"
// sync also puts a "keep watching" link to the playlist in the description of every long video. Shorts are left out: YouTube does not
// make links in Shorts descriptions clickable (support.google.com/youtube/answer/13748639).
// It never deletes playlists or takes videos out. Private videos without a release time are left out: somebody hid them.
// A playlist starts with its most viewed videos; later ones go to the end. Every added video costs 50 of the 10,000 daily API units.
import fs from "node:fs";
import { API, call, hasCredentials } from "./lib/youtube.mjs";

const cmd = process.argv[2] || "inspect", dry = process.argv.includes("--dry");
// The budget is new at 08:00 UTC and often gone by night: scheduled runs work on playlists only until 18:00, so evening uploads keep their share.
const hour = new Date().getUTCHours();
if (process.env.GITHUB_EVENT_NAME !== "workflow_dispatch" && process.env.GITHUB_ACTIONS && (hour < 8 || hour >= 18)) { console.log("Playlists wait for the morning: the API budget is kept for uploads."); process.exit(0); }
if (!hasCredentials()) { console.error("YouTube secrets are missing."); process.exit(1); }
const cfg = fs.existsSync("data/playlists.json") ? JSON.parse(fs.readFileSync("data/playlists.json", "utf8")) : { playlists: [] };
let budget = Number(process.env.MAX_ADDS || cfg.max_adds || 60);
if (process.env.GITHUB_ACTIONS && process.env.GITHUB_EVENT_NAME !== "workflow_dispatch") budget = Math.min(budget, 6); // automatic runs: playlists must never use up the units that publishing needs

async function all(path, what) {
  let page = "", items = [];
  do {
    const j = await call("GET", `${API}/${path}&maxResults=50${page ? "&pageToken=" + page : ""}`, null, what);
    items = items.concat(j.items || []); page = j.nextPageToken || "";
  } while (page);
  return items;
}
// All the channels share one daily API budget (reset 08:00 UTC): when it is used up, stop quietly; the next run goes on from here.
process.on("uncaughtException", (e) => { const q = /quota/i.test(e.message); console.log(q ? "::warning::the daily YouTube API budget is used up; the next run adds the rest" : `::error::${e.message.slice(0, 300)}`); process.exit(q ? 0 : 1); });
const seconds = (d) => { const m = /(?:(\d+)D)?T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?/.exec(d || "") || []; return (+m[1] || 0) * 86400 + (+m[2] || 0) * 3600 + (+m[3] || 0) * 60 + (+m[4] || 0); };
const itemsOf = async (id) => (await all(`playlistItems?part=contentDetails&playlistId=${id}`, "playlistItems.list")).map((x) => x.contentDetails.videoId);

const ch = (await call("GET", `${API}/channels?part=snippet,contentDetails&mine=true`, null, "channels.list")).items[0];
const ids = await itemsOf(ch.contentDetails.relatedPlaylists.uploads), videos = [];
for (let k = 0; k < ids.length; k += 50)
  for (const v of (await call("GET", `${API}/videos?part=snippet,status,statistics,contentDetails&id=${ids.slice(k, k + 50).join(",")}`, null, "videos.list")).items) {
    const title = v.snippet.title, len = seconds(v.contentDetails.duration);
    videos.push({ id: v.id, title, snippet: v.snippet, lang: cfg.spanish_titles && new RegExp(cfg.spanish_titles, "iu").test(title) ? "es" : (v.snippet.defaultAudioLanguage || v.snippet.defaultLanguage || "").slice(0, 2), // spanish_titles: videos uploaded with the wrong language
      views: Number(v.statistics?.viewCount || 0), short: /#shorts/i.test(title) || (!!cfg.short_by_length && len <= 180),
      state: v.status.privacyStatus === "public" ? "public" : v.status.publishAt ? "scheduled" : "hidden" });
  }
const mine = await all("playlists?part=snippet,status&mine=true", "playlists.list");
console.log(`## ${ch.snippet.title}: ${videos.filter((v) => v.state === "public").length} public, ${videos.filter((v) => v.state === "scheduled").length} scheduled, ${videos.filter((v) => v.state === "hidden").length} hidden videos; ${mine.length} playlists`);

if (cmd === "inspect") {
  const inside = new Set(), by = new Map(videos.map((v) => [v.id, v]));
  for (const p of mine) {
    const l = await itemsOf(p.id); l.forEach((i) => inside.add(i));
    console.log(`- [${p.status.privacyStatus}] ${p.snippet.title}: ${l.length} videos, ${l.filter((i) => by.get(i)?.state === "public").length} public`);
  }
  console.log("Videos in no playlist:"); videos.filter((v) => v.state !== "hidden" && !inside.has(v.id)).forEach((v) => console.log(`  ${v.views} | ${v.state} | ${v.title}`));
} else {
  const setPublic = (p) => call("PUT", `${API}/playlists?part=snippet,status`, { id: p.id, snippet: { title: p.snippet.title, description: p.snippet.description || "",
    ...(p.snippet.defaultLanguage ? { defaultLanguage: p.snippet.defaultLanguage } : {}) }, status: { privacyStatus: "public" } }, "playlists.update");
  for (const title of cfg.show || []) {
    const p = mine.find((x) => x.snippet.title === title);
    if (!p) { console.log(`- "${title}" does not exist yet`); continue; }
    if (p.status.privacyStatus === "public") continue;
    if (!dry) await setPublic(p);
    console.log(`- ${dry ? "[dry] would show" : "now public"}: ${title}`);
  }
  for (const r of cfg.playlists) {
    const yes = new RegExp(r.match, "iu"), no = r.not && new RegExp(r.not, "iu");
    const want = videos.filter((v) => v.state !== "hidden" && yes.test(v.title) && (!r.only_lang || r.only_lang === v.lang) && !(no && no.test(v.title)) && (!r.format || (r.format === "short") === v.short))
      .sort((a, b) => r.order === "title" ? a.title.localeCompare(b.title) : b.views - a.views);
    let p = mine.find((x) => x.snippet.title === r.title);
    const have = new Set(p ? await itemsOf(p.id) : []), add = want.filter((v) => !have.has(v.id));
    console.log(`- ${r.title}: ${have.size} in, ${add.length} to add${p ? "" : ", new playlist"}`);
    if (dry) { add.forEach((v) => console.log(`    ${v.views} | ${v.state} | ${v.lang || "no language"} | ${v.title}`)); continue; }
    if (!p && want.filter((v) => v.state === "public").length < 2) continue; // an almost empty playlist helps nobody
    if (!add.length) continue;
    if (!p) p = await call("POST", `${API}/playlists?part=snippet,status`, { snippet: { title: r.title, description: r.description, defaultLanguage: r.lang }, status: { privacyStatus: "public" } }, "playlists.insert");
    for (const v of add) {
      if (budget-- <= 0) { console.log("  limit of this run reached: the next run adds the rest"); break; }
      await call("POST", `${API}/playlistItems?part=snippet`, { snippet: { playlistId: p.id, resourceId: { kind: "youtube#video", videoId: v.id } } }, "playlistItems.insert");
    }
    console.log(`  https://www.youtube.com/playlist?list=${p.id}`);
    if (budget <= 0) break;
  }
  // Links: the first public playlist of the config that holds the video and at least one more public video.
  const byId = new Map(videos.map((v) => [v.id, v])), done = new Set(), fresh = await all("playlists?part=snippet,status&mine=true", "playlists.list");
  let left = 0;
  if (!cfg.no_links) for (const title of new Set([...cfg.playlists.map((r) => r.title), ...(cfg.show || [])])) {
    const p = fresh.find((x) => x.snippet.title === title && x.status.privacyStatus === "public");
    if (!p) continue;
    const inside = (await itemsOf(p.id)).map((i) => byId.get(i)).filter(Boolean);
    if (inside.filter((v) => v.state === "public").length < 2) continue;
    for (const v of inside.filter((x) => !x.short && x.state !== "hidden").sort((a, b) => b.views - a.views)) {
      if (done.has(v.id)) continue;
      done.add(v.id);
      const s = v.snippet, old = s.description || "";
      if (/[?&]list=PL/.test(old)) continue;
      const [first, ...rest] = old.split("\n\n"), description = [first, `▶ ${v.lang === "es" ? "Sigue viendo" : "Keep watching"}: https://www.youtube.com/playlist?list=${p.id}`, ...rest].join("\n\n");
      if (Buffer.byteLength(description) > 5000) { console.log(`- no room for the link: ${v.title}`); continue; }
      if (dry || budget-- <= 0) { left++; if (dry) console.log(`- [dry] link to "${title}" in: ${v.title}`); continue; }
      const snippet = { title: s.title, description, categoryId: s.categoryId, tags: s.tags || [] };
      for (const k of ["defaultLanguage", "defaultAudioLanguage"]) if (s[k]) snippet[k] = s[k];
      await call("PUT", `${API}/videos?part=snippet`, { id: v.id, snippet }, "videos.update");
      console.log(`- link to "${title}" added: ${v.title}`);
    }
  }
  console.log(`Links: ${left} left`);
}
