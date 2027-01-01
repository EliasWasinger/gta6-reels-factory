"""Upload the videos of one The Shared Map episode: python scripts/upload_map.py data/shared-map/<id>.json <folder> [--apply]

Each video goes up private. "now" becomes public once YouTube has processed it; a date is scheduled.
A video whose title is already on the channel is not uploaded again.
"""
import datetime as dt
import json
import os
import sys
import time

from googleapiclient.http import MediaFileUpload

from upload_shorts import CHANNEL_ID, own_channel, youtube_client

BASE = {"selfDeclaredMadeForKids": False, "containsSyntheticMedia": False, "license": "youtube", "embeddable": True}


def existing(yt):
    r = yt.playlistItems().list(part="snippet", playlistId="UU" + CHANNEL_ID[2:], maxResults=50).execute()
    return {i["snippet"]["title"]: i["snippet"]["resourceId"]["videoId"] for i in r.get("items", [])}


def processed(yt, vid):
    for _ in range(40):
        s = yt.videos().list(part="status,processingDetails", id=vid).execute()["items"][0]
        state = s["status"]["uploadStatus"]
        if state in ("rejected", "failed"):
            raise SystemExit(f"{vid}: {state} {s['status']}")
        if state == "processed":
            return
        time.sleep(10)
    raise SystemExit(f"{vid}: still processing, left private")


def main():
    items, folder = json.load(open(sys.argv[1], encoding="utf-8")), sys.argv[2]
    for v in items:
        for name in (v["file"], v.get("thumbnail")):
            if name and not os.path.getsize(os.path.join(folder, name)):
                raise SystemExit(f"empty file {name}")
    yt = youtube_client()
    own_channel(yt)
    done = existing(yt)
    for v in items:
        print(v["title"], "|", v["when"], "|", done.get(v["title"], "new"))
    if "--apply" not in sys.argv:
        return
    for v in items:
        vid = done.get(v["title"])
        if not vid:
            req = yt.videos().insert(part="snippet,status", body={
                "snippet": {"title": v["title"], "description": v["description"], "tags": v["tags"], "categoryId": "25",  # News & Politics
                            "defaultLanguage": "en", "defaultAudioLanguage": "en"},
                "status": {"privacyStatus": "private", **BASE}},
                media_body=MediaFileUpload(os.path.join(folder, v["file"]), chunksize=16 * 1024 * 1024, resumable=True))
            resp = None
            while resp is None:
                _, resp = req.next_chunk()
            vid = resp["id"]
            print("uploaded", vid, v["title"], flush=True)
        if v.get("thumbnail"):
            try:
                yt.thumbnails().set(videoId=vid, media_body=MediaFileUpload(os.path.join(folder, v["thumbnail"]))).execute()
                print("thumbnail set", vid)
            except Exception as e:  # the video is fine without it
                print("thumbnail refused", vid, str(e)[:200])
        now = v["when"] == "now" or dt.datetime.fromisoformat(v["when"].replace("Z", "+00:00")) <= dt.datetime.now(dt.timezone.utc)
        processed(yt, vid)
        status = {"privacyStatus": "public"} if now else {"privacyStatus": "private", "publishAt": v["when"]}
        yt.videos().update(part="status", body={"id": vid, "status": {**status, **BASE}}).execute()
        print("PUBLIC" if now else "SCHEDULED " + v["when"], f"https://youtu.be/{vid}", flush=True)


if __name__ == "__main__":
    main()
