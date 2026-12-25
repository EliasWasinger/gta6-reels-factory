"""Publish the next queued GTA 6 reels as scheduled YouTube Shorts.

Usage: python scripts/upload_shorts.py <kaggle_root> [--count N] [--keep-ahead N] [--dry-run]

<kaggle_root>/<kernel>/ holds each Kaggle notebook output (manifest.json + reels/).
One notebook per series: gta6-reels (crashes) and gta6-vs (GTA 6 vs GTA 5 side by side).
- Syncs data/queue.json with every manifest (new reels appended, best score first).
- Uploads the next pending reels as private videos with publishAt on the next free slot,
  alternating series, so YouTube makes each one public at its time.
- Writes the video IDs back to data/queue.json and docs/status.json (the workflow commits them).
"""
import argparse
import datetime as dt
import json
import os
import sys
import time

QUEUE = os.path.join(os.path.dirname(__file__), "..", "data", "queue.json")
STATUS = os.path.join(os.path.dirname(__file__), "..", "docs", "status.json")
# Owner, 2026-12-24: publish as many as possible a day. Two GTA 6 Shorts (13:00 and 20:00 in Argentina) keep the
# reels for about a month; more would repeat formats too often (YouTube's inauthentic-content rule). Add slots to go faster.
# Two lanes: the GTA 6 series rotate in "gta6"; the owner-approved
# original animations of blocky-shorts-factory have their own slot (17:00 in Argentina).
LANES = {"gta6": ["16:00", "23:00"], "blocky": ["20:00"]}
CHANNEL_ID = "UC9zsHza5WNtgZ1RkXn_oxSQ"   # guard: never upload with another channel's token (the name may change)
DEFAULT_KERNEL = "gta6-reels"    # items queued before series existed
MODE_SERIES = {"crash": "crash", "segments": "vs", "eggs": "eggs", "blocky": "blocky"}
FOOTER = ("Crashes, easter eggs and the details you missed in Leonida.\n"
          "Unofficial fan channel, not affiliated with or endorsed by Rockstar Games or Take-Two.\n\n")
SERIES = {
    "crash": {
        "playlist": "GTA 6 Crashes",
        "playlist_desc": "Every GTA 6 crash, raw game sound, no commentary.",
        "tags": ["GTA 6", "GTA VI", "GTA 6 crash", "GTA 6 car crash", "GTA 6 gameplay", "Grand Theft Auto VI",
                 "car crash", "Shorts"],
        "titles": ["GTA 6 crash #{n} 💥 {hook}", "{hook} | GTA 6 crash #{n}", "GTA 6 car crash #{n}: {hook}"],
        "hooks": ["didn't see that coming", "full speed, zero brakes", "that physics though", "worst lane change ever",
                  "the hit at the end", "wait for it", "how is the car still moving", "Vice City traffic is brutal",
                  "total wreck", "brakes are optional", "one second too late", "the slow-mo of pain"],
        "desc": ("GTA 6 crash #{n} in Vice City. Raw game sound only, no commentary.\n"
                 "Recorded and edited by me from my own GTA 6 gameplay.\n\n"),
        "hashtags": "#GTA6 #ViceCity #Shorts",
    },
    "vs": {
        "playlist": "GTA 6 vs GTA 5",
        "playlist_desc": "GTA 6 (top) vs GTA 5 (bottom), side by side.",
        "tags": ["GTA 6", "GTA 5", "GTA 6 vs GTA 5", "GTA VI", "GTA 6 comparison", "GTA 6 graphics",
                 "Grand Theft Auto VI", "Shorts"],
        "titles": ["GTA 6 vs GTA 5 #{n}: {hook}", "{hook} | GTA 6 vs GTA 5 #{n}", "GTA 6 vs GTA 5 #{n} 👀 {hook}"],
        "hooks": ["the upgrade is unreal", "same idea, 13 years later", "look at the lighting", "which one wins?",
                  "the details Rockstar added", "night and day", "Vice City vs Los Santos", "graphics side by side",
                  "the reflections though", "spot the difference", "a new generation", "pause and compare"],
        "desc": ("GTA 6 vs GTA 5 #{n}: GTA 6 on top, GTA 5 below, side by side.\n"
                 "Game sound only, no commentary. Edited by me from my own comparison video.\n\n"),
        "hashtags": "#GTA6 #GTA5 #Shorts",
    },
    "eggs": {
        "playlist": "GTA 6 Easter Eggs",
        "playlist_desc": "Where every GTA 6 easter egg is and how to trigger it. Schematic maps and our own illustrations.",
        "tags": ["GTA 6", "GTA 6 easter eggs", "GTA 6 secrets", "GTA VI", "GTA 6 hidden", "GTA 6 guide",
                 "Grand Theft Auto VI", "Shorts"],
        "titles": ["GTA 6 secret: {label} 👀", "{label} | GTA 6 easter egg #{n}", "How to find the {label} in GTA 6"],
        "hooks": [""],
        "desc": ("GTA 6 easter egg #{n}: {label}.\nWhere: {region}\nHow:\n{steps}\nWhat you find: {see}\n\n"
                 "Schematic map and illustrations made by us, not gameplay and not the game's map.\n"
                 "Details come from fan guides; tell us in the comments if something changed.\n\n"),
        "hashtags": "#GTA6 #GTA6EasterEggs #Shorts",
    },
    # Spanish twin of "eggs": published only after the English version of the same egg.
    "eggs-es": {
        "lang": "es",
        "playlist": "Easter eggs de GTA 6 (en español)",
        "playlist_desc": "Dónde está cada easter egg de GTA 6 y cómo activarlo. Mapas esquemáticos e ilustraciones propias.",
        "tags": ["GTA 6", "GTA 6 easter eggs", "secretos GTA 6", "GTA 6 español", "GTA VI", "guía GTA 6",
                 "Grand Theft Auto VI", "Shorts"],
        "titles": ["Secreto de GTA 6: {label} 👀", "{label} | easter egg de GTA 6 #{n}", "Cómo encontrar: {label} en GTA 6"],
        "hooks": [""],
        "desc": ("Easter egg de GTA 6 #{n}: {label}.\nDónde: {region}\nCómo:\n{steps}\nQué encontrás: {see}\n\n"
                 "Mapa esquemático e ilustraciones hechos por nosotros: no es gameplay ni el mapa del juego.\n"
                 "Los datos vienen de guías de fans; contanos en los comentarios si algo cambió.\n\n"),
        "footer": ("Choques, easter eggs y los detalles de Leonida que se te pasaron.\n"
                   "Canal de fans no oficial, sin relación con Rockstar Games ni Take-Two.\n\n"),
        "hashtags": "#GTA6 #GTA6EasterEggs #GTA6Español #Shorts",
    },
    # Original comedy animations from blocky-shorts-factory, approved one by one by the owner.
    "blocky": {
        "lane": "blocky",
        "playlist": "Blocky Comedy",
        "playlist_desc": "Original animated comedy set in blocky worlds. Not gameplay.",
        "tags": ["gaming comedy", "funny animation", "gamer memes", "blocky animation", "gaming shorts", "POV", "Shorts"],
        "titles": ["{label}"],
        "hooks": [""],
        "desc": "{label}\n\nOriginal animated comedy with our own characters: not gameplay. Character voices are AI-generated.\n",
        "footer": ("Unofficial fan-made content, not affiliated with or endorsed by any game or studio.\n\n"),
        "hashtags": "#gaming #animation #Shorts",
    },
    "blocky-es": {
        "lane": "blocky",
        "lang": "es",
        "playlist": "Comedia en bloques (en español)",
        "playlist_desc": "Comedia animada original en mundos de bloques. No es gameplay.",
        "tags": ["humor gamer", "animación graciosa", "memes gamer", "animación de bloques", "gaming en español", "POV", "Shorts"],
        "titles": ["{label}"],
        "hooks": [""],
        "desc": "{label}\n\nComedia animada original con personajes propios: no es gameplay. Las voces son generadas con IA.\n",
        "footer": ("Contenido de fans no oficial, sin relación con ningún juego ni estudio.\n\n"),
        "hashtags": "#gaming #animacion #Shorts",
    },
}


def lane_of(series):
    return SERIES.get(series, {}).get("lane", "gta6")


def load_queue():
    if os.path.exists(QUEUE):
        q = json.load(open(QUEUE, encoding="utf-8"))
    else:
        q = {"settings": {"per_day": 1, "privacy_after_publish": "public"}, "items": []}
    for i in q["items"]:
        i.setdefault("kernel", DEFAULT_KERNEL)
        i.setdefault("series", "crash")
    return q


def save_queue(q):
    os.makedirs(os.path.dirname(QUEUE), exist_ok=True)
    with open(QUEUE, "w", encoding="utf-8") as f:
        json.dump(q, f, indent=2, ensure_ascii=False)
        f.write("\n")


def manifests(root):
    """(kernel, manifest) for each notebook output under root."""
    out = []
    for k in sorted(os.listdir(root)):
        m = os.path.join(root, k, "manifest.json")
        if os.path.isfile(m):
            out.append((k, json.load(open(m, encoding="utf-8"))))
    return out


def sync(q, root):
    known = {(i["kernel"], i["file"]) for i in q["items"]}
    added = 0
    for kernel, manifest in manifests(root):
        base = MODE_SERIES.get(manifest.get("config", {}).get("mode", "crash"), "crash")
        new = []
        for v in manifest["videos"]:
            for r in v["reels"]:
                series = f"{base}-{r['lang']}" if r.get("lang", "en") != "en" else base
                if (kernel, r["file"]) not in known:
                    new.append({"kernel": kernel, "series": series, "file": r["file"], "source": v["source"],
                                "crash_at": r["crash_at"], "duration": round(r["end"] - r["start"], 1),
                                "score": r["score"], "status": "pending", "video_id": None, "publish_at": None,
                                **{k: r[k] for k in ("label", "where", "how", "see", "region", "steps", "reward",
                                                     "lang", "twin", "captions") if r.get(k)}})
        new.sort(key=lambda i: -i["score"])
        q["items"].extend(new)
        added += len(new)
    return added


def pick(q, count, kernels=None, lane=None):
    """Next pending items, alternating series: the channel should not post the same kind
    of clip day after day while another series has reels waiting. `kernels` limits the choice
    to outputs that were fetched, so a failed download never marks its reels as missing."""
    pending = [i for i in q["items"] if i["status"] == "pending" and (kernels is None or i["kernel"] in kernels)
               and (lane is None or lane_of(i["series"]) == lane)]
    last_used = {}     # series -> latest publish_at; a series never published counts as oldest
    for i in q["items"]:
        if i["status"] == "scheduled":
            last_used[i["series"]] = max(last_used.get(i["series"], ""), i.get("publish_at") or "")
    done = {(i["kernel"], i["file"]) for i in q["items"] if i["status"] == "scheduled"}
    # A translated version waits until its English twin is scheduled (in an earlier run or earlier in this one).
    ready = lambda i: not i.get("twin") or (i["kernel"], i["twin"]) in done
    out = []
    for k in range(count):
        if not any(ready(i) for i in pending):
            break
        order = list(SERIES)   # ties (e.g. never published) follow the order series were added
        series = min({i["series"] for i in pending if ready(i)}, key=lambda s: (last_used.get(s, ""), order.index(s) if s in order else 99))
        item = next(i for i in pending if i["series"] == series and ready(i))
        pending.remove(item)
        out.append(item)
        done.add((item["kernel"], item["file"]))
        last_used[series] = f"~{k}"   # sorts after any date: just used
    return out


def metadata(item, q):
    s = SERIES[item["series"]]
    n = 1 + sum(1 for i in q["items"] if i["status"] == "scheduled" and i["series"] == item["series"])
    fields = {"n": n, "hook": s["hooks"][n % len(s["hooks"])], "label": item.get("label", ""),
              "where": item.get("where", ""), "how": item.get("how", ""), "see": item.get("see", ""),
              "region": item.get("region", ""), "steps": "\n".join(f"{k}. {st}" for k, st in enumerate(item.get("steps", []), 1))}
    title = s["titles"][n % len(s["titles"])].format(**fields)
    return title[:100], s["desc"].format(**fields) + s.get("footer", FOOTER) + s["hashtags"]


def next_slots(count, taken, slots=LANES["gta6"]):
    """The next `count` free publish slots, skipping ones already used by scheduled Shorts."""
    now = dt.datetime.now(dt.timezone.utc)
    out, day = [], now.replace(hour=0, minute=0, second=0, microsecond=0)
    while len(out) < count:
        for s in slots:
            h, m = map(int, s.split(":"))
            t = day.replace(hour=h, minute=m)
            if t >= now + dt.timedelta(minutes=20) and t.strftime("%Y-%m-%dT%H:%M:%SZ") not in taken:
                out.append(t)
        day += dt.timedelta(days=1)
    return out[:count]


def youtube_client():
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    creds = Credentials(token=None, refresh_token=os.environ["YOUTUBE_REFRESH_TOKEN"],
                        client_id=os.environ["YOUTUBE_CLIENT_ID"],
                        client_secret=os.environ["YOUTUBE_CLIENT_SECRET"],
                        token_uri="https://oauth2.googleapis.com/token")
    return build("youtube", "v3", credentials=creds)


_PLAYLISTS = {}


def ensure_playlist(yt, series):
    s = SERIES[series]
    if s["playlist"] in _PLAYLISTS:
        return _PLAYLISTS[s["playlist"]]
    resp = yt.playlists().list(part="snippet", mine=True, maxResults=50).execute()
    pid = next((p["id"] for p in resp.get("items", []) if p["snippet"]["title"] == s["playlist"]), None)
    if not pid:
        pid = yt.playlists().insert(part="snippet,status", body={
            "snippet": {"title": s["playlist"], "description": s["playlist_desc"]},
            "status": {"privacyStatus": "public"}}).execute()["id"]
    _PLAYLISTS[s["playlist"]] = pid
    return pid


def upload_status(publish_at):
    return {"privacyStatus": "private", "publishAt": publish_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "selfDeclaredMadeForKids": False, "containsSyntheticMedia": False,
            "license": "youtube", "embeddable": True, "publicStatsViewable": True}


def find_lost(yt, title, q):
    """A video of the last 48 hours with this title that the queue does not know, or None."""
    known = {v for i in q["items"] for v in [i.get("video_id"), *i.get("old_ids", [])]}
    since = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=48)).strftime("%Y-%m-%dT%H:%M:%SZ")
    resp = yt.playlistItems().list(part="snippet", playlistId="UU" + CHANNEL_ID[2:], maxResults=50).execute()
    return next((s["resourceId"]["videoId"] for s in (v["snippet"] for v in resp.get("items", []))
                 if s["title"] == title and s["resourceId"]["videoId"] not in known and s["publishedAt"] > since), None)


def repair(yt, q):
    """Put videos that YouTube could not process back in the queue (twice at most) and release the ones whose
    time passed while still private. Rejected, blocked or deleted videos are only reported: a person decides."""
    now = dt.datetime.now(dt.timezone.utc)
    ago = lambda h: (now - dt.timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M:%SZ")
    live = [i for i in q["items"] if i.get("video_id")][-100:]
    notes = []
    for k in range(0, len(live), 50):
        part = live[k:k + 50]
        resp = yt.videos().list(part="status", id=",".join(i["video_id"] for i in part)).execute()
        status = {v["id"]: v["status"] for v in resp.get("items", [])}
        for i in part:
            s, name = status.get(i["video_id"]), i.get("title", i["file"])
            if not s:
                continue
            stuck = s.get("uploadStatus") == "uploaded" and i.get("uploaded_at") and i["uploaded_at"] < ago(12)
            if (s.get("uploadStatus") == "failed" or stuck) and i.get("redo", 0) < 2:
                i.update(status="pending", redo=i.get("redo", 0) + 1, old_ids=[*i.get("old_ids", []), i["video_id"]],
                         video_id=None, publish_at=None)
                notes.append(f"failed video, uploading it again ({s.get('failureReason', 'not processed')}): {name}")
            elif s.get("privacyStatus") == "private" and s.get("publishAt") and s["publishAt"][:19] < ago(1)[:19]:
                yt.videos().update(part="status", body={"id": i["video_id"], "status": {
                    "privacyStatus": "public", "selfDeclaredMadeForKids": False, "containsSyntheticMedia": False,
                    "license": "youtube", "embeddable": True, "publicStatsViewable": True}}).execute()
                notes.append(f"failed release, made public now: {name}")
    save_queue(q)
    for n in notes:
        print(f"[repair] {n}")
    return notes


def upload(yt, path, title, description, tags, publish_at, lang="en"):
    from googleapiclient.http import MediaFileUpload
    body = {
        "snippet": {"title": title, "description": description, "tags": tags, "categoryId": "20",  # Gaming
                    "defaultLanguage": lang},  # YouTube rejects "zxx" (no speech) as audio language
        "status": upload_status(publish_at),
    }
    req = yt.videos().insert(part="snippet,status", body=body,
                             media_body=MediaFileUpload(path, chunksize=8 * 1024 * 1024, resumable=True))
    resp = None
    while resp is None:
        _, resp = req.next_chunk()
    return resp["id"]


def own_channel(yt):
    chans = yt.channels().list(part="snippet", mine=True).execute().get("items", [])
    print(f"[youtube] channel: {chans[0]['snippet']['title'] if chans else 'none'}")
    if not chans or chans[0]["id"] != CHANNEL_ID:
        raise SystemExit("the token belongs to another channel: nothing uploaded")


def main(notes=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("kout")
    ap.add_argument("--count", type=int, default=None)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--lane", choices=list(LANES), help="only this lane (default: every lane)")
    ap.add_argument("--keep-ahead", type=int, default=0,
                    help="only schedule until this many days of Shorts are waiting to go public")
    a = ap.parse_args()

    q = load_queue()
    added = sync(q, a.kout)
    print(f"[queue] {added} new reels added, {len(q['items'])} total")
    save_queue(q)
    yt = None if a.dry_run else youtube_client()
    if yt:
        own_channel(yt)
        found = repair(yt, q)
        if notes is not None:
            notes.extend(found)
    per = q["settings"]["per_day"] if a.count is None else a.count   # --count 0 = status report only
    kernels = {k for k, _ in manifests(a.kout)}
    taken = {i["publish_at"] for i in q["items"] if i.get("publish_at")}
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    plan = []
    for lane in [a.lane] if a.lane else LANES:
        mine = [i for i in q["items"] if lane_of(i["series"]) == lane]
        count = min(per, len(LANES[lane]), sum(1 for i in mine if i["status"] == "pending"))
        if a.keep_ahead:
            # Cron mode: top up so `keep_ahead` Shorts per lane are waiting to go public, never more.
            # Running it several times a day is therefore safe (a missed cron is covered by the next).
            ahead = sum(1 for i in mine if i["status"] == "scheduled" and (i.get("publish_at") or "") > now)
            target = a.keep_ahead * len(LANES[lane])      # keep_ahead = days
            count = min(count, max(0, target - ahead))
            print(f"[queue] {lane}: {ahead} Shorts already waiting to publish, scheduling {count}")
        plan += zip(pick(q, count, kernels, lane), next_slots(count, taken, LANES[lane]))
    if not plan:
        print("[queue] nothing to schedule now")
        return
    for item, when in plan:
        title, desc = metadata(item, q)
        path = os.path.join(a.kout, item["kernel"], item["file"])
        if not os.path.exists(path):
            print(f"[skip] missing {item['kernel']}/{item['file']}")
            item["status"] = "missing"
            continue
        if a.dry_run:
            print(f"[DRY_RUN] {item['kernel']}/{item['file']} -> '{title}' at {when:%Y-%m-%d %H:%M} UTC")
            continue
        lang = SERIES[item["series"]].get("lang", "en")
        vid = find_lost(yt, title, q)
        if vid:      # a run died after the upload and before the queue was saved: take that video over
            print(f"[youtube] already on the channel: {vid}")
            yt.videos().update(part="status", body={"id": vid, "status": upload_status(when)}).execute()
        else:
            vid = upload(yt, path, title, desc, SERIES[item["series"]]["tags"], when, lang)
        item.update(status="scheduled", video_id=vid, publish_at=when.strftime("%Y-%m-%dT%H:%M:%SZ"), title=title,
                    uploaded_at=dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
        save_queue(q)        # keep progress even if a later upload fails
        print(f"[youtube] {item['file']} -> https://youtu.be/{vid} ('{title}', public at {when:%H:%M} UTC)")
        srt = os.path.join(a.kout, item["kernel"], item["captions"]) if item.get("captions") else None
        if srt and os.path.exists(srt):
            try:
                add_captions(yt, vid, srt, lang)
                print(f"[youtube] captions ({lang}) added")
            except Exception as err:      # best effort: the on-screen text carries the same words
                print(f"[youtube] WARNING captions: {err}")
        try:
            yt.playlistItems().insert(part="snippet", body={"snippet": {
                "playlistId": ensure_playlist(yt, item["series"]),
                "resourceId": {"kind": "youtube#video", "videoId": vid}}}).execute()
        except Exception as err:          # best effort: the video is already up
            print(f"[youtube] WARNING playlist: {err}")
        time.sleep(3)
    save_queue(q)
    left = sum(1 for i in q["items"] if i["status"] == "pending")
    print(f"[queue] {left} reels left")


def add_captions(yt, video_id, srt_path, lang):
    from googleapiclient.http import MediaFileUpload
    yt.captions().insert(part="snippet", body={"snippet": {
        "videoId": video_id, "language": lang, "name": {"en": "English", "es": "Español"}.get(lang, lang), "isDraft": False}},
        media_body=MediaFileUpload(srt_path, mimetype="application/octet-stream")).execute()


def video_problems(yt, items):
    """Uploaded Shorts that YouTube rejected, removed or blocked in some countries.
    The Data API shows blocks and rejections (rejectionReason claim/copyright/...), not
    Content ID claims that only monetize: those are visible in YouTube Studio only.
    When one appears, re-render that reel with other music and replace the video."""
    out = []
    ids = [i["video_id"] for i in items if i.get("video_id")]
    seen = {}
    for k in range(0, len(ids), 50):
        resp = yt.videos().list(part="status,contentDetails", id=",".join(ids[k:k + 50])).execute()
        seen.update({v["id"]: v for v in resp.get("items", [])})
    for i in items:
        v = seen.get(i.get("video_id"))
        name = i.get("title", i["file"])
        if v is None:
            out.append({"video_id": i["video_id"], "problem": "missing",
                        "note": f"video missing on YouTube (deleted or removed): {name}"})
            continue
        up, why = v["status"].get("uploadStatus"), v["status"].get("rejectionReason")
        blocked = v.get("contentDetails", {}).get("regionRestriction", {}).get("blocked", [])
        if up in ("rejected", "failed", "deleted"):
            out.append({"video_id": i["video_id"], "problem": up, "reason": why,
                        "note": f"video {up} ({why or v['status'].get('failureReason', '?')}): {name} https://youtu.be/{i['video_id']}"})
        elif blocked:
            out.append({"video_id": i["video_id"], "problem": "blocked", "countries": len(blocked),
                        "note": f"video blocked in {len(blocked)} countries (likely a copyright claim): {name} https://youtu.be/{i['video_id']}"})
    return out


def write_status(notes):
    """Public docs/status.json read by the daily report of the owner's other channels
    (christmas-video-factory scripts/sister_channels.mjs). Same shape as trivia-quiz-factory."""
    q = load_queue()
    now = dt.datetime.now(dt.timezone.utc)
    since = (now - dt.timedelta(hours=24)).strftime("%Y-%m-%dT%H:%M:%SZ")
    stamp = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    live = [i for i in q["items"] if i["status"] == "scheduled"]
    went_public = [i for i in live if since < (i.get("publish_at") or "") <= stamp]
    upcoming = sorted((i for i in live if (i.get("publish_at") or "") > stamp), key=lambda i: i["publish_at"])
    status = {
        "updated": stamp,
        "published_today": [{"title": i.get("title", i["file"]), "url": f"https://youtu.be/{i['video_id']}",
                             "privacy": "public", "format": i.get("format", "Short")} for i in went_public],
        "scheduled_next": [{"title": i.get("title", i["file"]), "url": f"https://youtu.be/{i['video_id']}",
                            "publish_at": i["publish_at"]} for i in upcoming],
        "pending": {"long": 0, "short": sum(1 for i in q["items"] if i["status"] == "pending")},
        "pending_by_series": {s: sum(1 for i in q["items"] if i["status"] == "pending" and i["series"] == s)
                              for s in SERIES},
        "uploaded_total": len(live),
        "missing": sum(1 for i in q["items"] if i["status"] == "missing"),
        "notes": notes,
    }
    try:
        yt = youtube_client()
        st = yt.channels().list(part="statistics", mine=True).execute()["items"][0]["statistics"]
        status["stats"] = {k: int(st.get(k, 0)) for k in ("subscriberCount", "viewCount", "videoCount")}
        status["video_problems"] = video_problems(yt, live)
        notes.extend(p["note"] for p in status["video_problems"])
    except Exception as err:
        notes.append(f"channel statistics failed: {err}")
    os.makedirs(os.path.dirname(STATUS), exist_ok=True)
    with open(STATUS, "w", encoding="utf-8") as f:
        json.dump(status, f, indent=2, ensure_ascii=False)
        f.write("\n")
    print(f"[status] {json.dumps({k: status[k] for k in ('pending_by_series', 'uploaded_total', 'notes')})}")


def entry():
    dry = "--dry-run" in sys.argv
    notes = []
    try:
        main(notes)
    except BaseException as err:          # SystemExit included: the report must say why
        notes.append(f"publish run failed: {err}")
        raise
    finally:
        if not dry and os.environ.get("YOUTUBE_REFRESH_TOKEN"):
            write_status(notes)


if __name__ == "__main__":
    sys.exit(entry())
