"""Publish the next queued GTA 6 crash reels as scheduled YouTube Shorts.

Usage: python scripts/upload_shorts.py <kaggle_output_dir> [--count N] [--dry-run]

- Syncs data/queue.json with the notebook's manifest.json (new reels are appended,
  best crash score first).
- Uploads the next N pending reels as private videos with publishAt set to today's
  slots (SLOTS_UTC), so YouTube makes each one public at its time.
- Writes the video IDs back to data/queue.json (the workflow commits it).
"""
import argparse
import datetime as dt
import json
import os
import sys
import time

QUEUE = os.path.join(os.path.dirname(__file__), "..", "data", "queue.json")
# One Short a day (20:00 in Argentina): YouTube's inauthentic-content rule penalises
# mass-produced, repetitive uploads, so the pace stays low. Add slots to go faster.
SLOTS_UTC = ["23:00"]
PLAYLIST = "GTA 6 Crashes"
CHANNEL_MATCH = "GTA 6 Unseen"   # guard: never upload with another channel's token
TAGS = ["GTA 6", "GTA VI", "GTA 6 crash", "GTA 6 car crash", "GTA 6 gameplay", "Grand Theft Auto VI", "car crash", "Shorts"]
TITLES = [
    "GTA 6 crash #{n} 💥 {hook}",
    "{hook} | GTA 6 crash #{n}",
    "GTA 6 car crash #{n}: {hook}",
]
HOOKS = [
    "didn't see that coming", "full speed, zero brakes", "that physics though", "worst lane change ever",
    "the hit at the end", "wait for it", "how is the car still moving", "Vice City traffic is brutal",
    "total wreck", "brakes are optional", "one second too late", "the slow-mo of pain",
]


def load_queue():
    if os.path.exists(QUEUE):
        return json.load(open(QUEUE, encoding="utf-8"))
    return {"settings": {"per_day": len(SLOTS_UTC), "privacy_after_publish": "public"}, "items": []}


def save_queue(q):
    os.makedirs(os.path.dirname(QUEUE), exist_ok=True)
    with open(QUEUE, "w", encoding="utf-8") as f:
        json.dump(q, f, indent=2, ensure_ascii=False)
        f.write("\n")


def sync(q, manifest):
    known = {i["file"] for i in q["items"]}
    new = []
    for v in manifest["videos"]:
        for r in v["reels"]:
            if r["file"] not in known:
                new.append({"file": r["file"], "source": v["source"], "crash_at": r["crash_at"],
                            "duration": round(r["end"] - r["start"], 1), "score": r["score"],
                            "status": "pending", "video_id": None, "publish_at": None})
    new.sort(key=lambda i: -i["score"])
    q["items"].extend(new)
    return len(new)


def metadata(n):
    title = TITLES[n % len(TITLES)].format(n=n, hook=HOOKS[n % len(HOOKS)])
    description = (
        f"GTA 6 crash #{n} in Vice City. Raw game sound only, no commentary.\n"
        "Recorded and edited by me from my own GTA 6 gameplay.\n\n"
        "GTA 6 Unseen: Vice City: crashes, easter eggs and the details you missed in Leonida.\n"
        "Unofficial fan channel, not affiliated with or endorsed by Rockstar Games or Take-Two.\n\n"
        "#GTA6 #ViceCity #Shorts"
    )
    return title[:100], description


def next_slots(count, taken):
    """The next `count` free publish slots, skipping ones already used by scheduled Shorts."""
    now = dt.datetime.now(dt.timezone.utc)
    out, day = [], now.replace(hour=0, minute=0, second=0, microsecond=0)
    while len(out) < count:
        for s in SLOTS_UTC:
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


def ensure_playlist(yt):
    resp = yt.playlists().list(part="snippet", mine=True, maxResults=50).execute()
    for p in resp.get("items", []):
        if p["snippet"]["title"] == PLAYLIST:
            return p["id"]
    return yt.playlists().insert(part="snippet,status", body={
        "snippet": {"title": PLAYLIST, "description": "Every GTA 6 crash, raw game sound, no commentary."},
        "status": {"privacyStatus": "public"}}).execute()["id"]


def upload(yt, path, title, description, publish_at):
    from googleapiclient.http import MediaFileUpload
    body = {
        "snippet": {"title": title, "description": description, "tags": TAGS, "categoryId": "20",  # Gaming
                    "defaultLanguage": "en"},  # YouTube rejects "zxx" (no speech) as audio language
        "status": {"privacyStatus": "private", "publishAt": publish_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
                   "selfDeclaredMadeForKids": False, "containsSyntheticMedia": False,
                   "license": "youtube", "embeddable": True, "publicStatsViewable": True},
    }
    req = yt.videos().insert(part="snippet,status", body=body,
                             media_body=MediaFileUpload(path, chunksize=8 * 1024 * 1024, resumable=True))
    resp = None
    while resp is None:
        _, resp = req.next_chunk()
    return resp["id"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("kout")
    ap.add_argument("--count", type=int, default=None)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--keep-ahead", type=int, default=0,
                    help="only schedule until this many Shorts are waiting to go public")
    a = ap.parse_args()

    q = load_queue()
    added = sync(q, json.load(open(os.path.join(a.kout, "manifest.json"))))
    print(f"[queue] {added} new reels added, {len(q['items'])} total")
    save_queue(q)
    pending = [i for i in q["items"] if i["status"] == "pending"]
    count = min(a.count or q["settings"]["per_day"], len(SLOTS_UTC), len(pending))
    if a.keep_ahead:
        # Cron mode: top up so `keep_ahead` Shorts are waiting to go public, never more.
        # Running it several times a day is therefore safe (a missed cron is covered by the next).
        now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        ahead = sum(1 for i in q["items"] if i["status"] == "scheduled" and (i.get("publish_at") or "") > now)
        count = min(count, max(0, a.keep_ahead - ahead))
        print(f"[queue] {ahead} Shorts already waiting to publish, scheduling {count}")
    if not count:
        print("[queue] nothing pending")
        save_queue(q)
        return
    published = sum(1 for i in q["items"] if i["status"] == "scheduled")
    yt = None if a.dry_run else youtube_client()
    if yt:
        chans = yt.channels().list(part="snippet", mine=True).execute().get("items", [])
        name = chans[0]["snippet"]["title"] if chans else ""
        print(f"[youtube] channel: {name}")
        if CHANNEL_MATCH.lower() not in name.lower():
            raise SystemExit(f"token belongs to '{name}', not the GTA 6 Unseen channel: nothing uploaded")
    playlist = None if a.dry_run else ensure_playlist(yt)
    for item, when in zip(pending[:count], next_slots(count, {i["publish_at"] for i in q["items"] if i.get("publish_at")})):
        n = published + 1
        title, desc = metadata(n)
        path = os.path.join(a.kout, item["file"])
        if not os.path.exists(path):
            print(f"[skip] missing {item['file']}")
            item["status"] = "missing"
            continue
        if a.dry_run:
            print(f"[DRY_RUN] {item['file']} -> '{title}' at {when:%Y-%m-%d %H:%M} UTC")
            published += 1
            continue
        vid = upload(yt, path, title, desc, when)
        item.update(status="scheduled", video_id=vid, publish_at=when.strftime("%Y-%m-%dT%H:%M:%SZ"), title=title)
        published += 1
        save_queue(q)        # keep progress even if a later upload fails
        print(f"[youtube] {item['file']} -> https://youtu.be/{vid} ('{title}', public at {when:%H:%M} UTC)")
        try:
            yt.playlistItems().insert(part="snippet", body={"snippet": {"playlistId": playlist, "resourceId": {
                "kind": "youtube#video", "videoId": vid}}}).execute()
        except Exception as err:          # best effort: the video is already up
            print(f"[youtube] WARNING playlist: {err}")
        time.sleep(3)
    save_queue(q)
    left = sum(1 for i in q["items"] if i["status"] == "pending")
    print(f"[queue] {left} reels left")


if __name__ == "__main__":
    sys.exit(main())
