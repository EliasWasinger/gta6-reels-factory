"""Set the gaming videos and playlists to private: the channel is now The Shared Map. Nothing is deleted.

Usage: python scripts/hide_gaming.py [--apply]
Without --apply it only lists them. Only touches what was created before CUTOFF, so the new channel's
uploads are never hidden. Safe to run again: it continues with what is still visible.
"""
import sys

from upload_shorts import CHANNEL_ID, youtube_client

CUTOFF = "2027-01-01T00:00:00Z"
MAX_VIDEOS, MAX_PLAYLISTS = 25, 8  # what the owner approved on 2027-01-01
KEEP = ("selfDeclaredMadeForKids", "containsSyntheticMedia", "license", "embeddable", "publicStatsViewable")


def visible(yt):
    ids, page = [], None
    while True:
        r = yt.playlistItems().list(part="contentDetails", playlistId="UU" + CHANNEL_ID[2:], maxResults=50, pageToken=page).execute()
        ids += [v["contentDetails"]["videoId"] for v in r.get("items", [])]
        page = r.get("nextPageToken")
        if not page:
            break
    videos = []
    for k in range(0, len(ids), 50):
        videos += yt.videos().list(part="snippet,status", id=",".join(ids[k:k + 50])).execute().get("items", [])
    lists = yt.playlists().list(part="snippet,status", channelId=CHANNEL_ID, maxResults=50).execute().get("items", [])
    shown = lambda x: x["status"]["privacyStatus"] != "private" and x["snippet"]["publishedAt"] < CUTOFF
    return [v for v in videos if shown(v)], [p for p in lists if shown(p)]


def main():
    yt = youtube_client()
    videos, lists = visible(yt)
    for kind, found in (("video", videos), ("playlist", lists)):
        for x in found:
            print(kind, x["id"], x["status"]["privacyStatus"], x["snippet"]["publishedAt"], x["snippet"]["title"])
    print(f"visible: {len(videos)} videos, {len(lists)} playlists")
    if "--apply" not in sys.argv:
        return
    if len(videos) > MAX_VIDEOS or len(lists) > MAX_PLAYLISTS:
        raise SystemExit("more than the owner approved; nothing changed")
    for v in videos:
        yt.videos().update(part="status", body={"id": v["id"], "status": {
            "privacyStatus": "private", **{k: v["status"][k] for k in KEEP if k in v["status"]}}}).execute()
        print("hidden", v["id"])
    for p in lists:
        snippet = {k: p["snippet"][k] for k in ("title", "description", "defaultLanguage") if p["snippet"].get(k)}
        yt.playlists().update(part="snippet,status", body={
            "id": p["id"], "snippet": snippet, "status": {"privacyStatus": "private"}}).execute()
        print("hidden", p["id"])
    videos, lists = visible(yt)
    print(f"still visible: {len(videos)} videos, {len(lists)} playlists")
    if videos or lists:
        raise SystemExit("some items are still visible")


if __name__ == "__main__":
    main()
