"""Pause the channel: take the release date off every upload that is still private. Nothing is deleted.

Usage: python scripts/hold.py [--apply]
Without --apply it only lists them. The queue items become "held" and keep their video_id, so a later
restart can give those same videos a new date instead of uploading them twice.
"""
import sys

from upload_shorts import CHANNEL_ID, load_queue, save_queue, write_status, youtube_client

KEEP = ("selfDeclaredMadeForKids", "containsSyntheticMedia", "license", "embeddable", "publicStatsViewable")


def scheduled(yt):
    ids = [v["contentDetails"]["videoId"] for v in yt.playlistItems().list(
        part="contentDetails", playlistId="UU" + CHANNEL_ID[2:], maxResults=50).execute().get("items", [])]
    ids += [i["video_id"] for i in load_queue()["items"] if i.get("video_id")]
    ids, out = list(dict.fromkeys(ids)), []
    for k in range(0, len(ids), 50):
        out += yt.videos().list(part="snippet,status", id=",".join(ids[k:k + 50])).execute().get("items", [])
    return [v for v in out if v["status"]["privacyStatus"] == "private" and v["status"].get("publishAt")]


def main():
    yt = youtube_client()
    found = scheduled(yt)
    for v in found:
        print(v["id"], v["status"]["publishAt"], v["snippet"]["title"])
    print(f"scheduled: {len(found)}")
    if "--apply" not in sys.argv:
        return
    for v in found:
        yt.videos().update(part="status", body={"id": v["id"], "status": {
            "privacyStatus": "private", **{k: v["status"][k] for k in KEEP if k in v["status"]}}}).execute()
    left = scheduled(yt)
    print(f"still scheduled: {len(left)}")
    q, held = load_queue(), {v["id"] for v in found} - {v["id"] for v in left}
    for i in q["items"]:
        if i.get("video_id") in held:
            i.update(status="held", publish_at=None)
    save_queue(q)
    write_status(["Channel paused by the owner on 2026-12-29."])
    if left:
        raise SystemExit("some videos still have a release date")


if __name__ == "__main__":
    main()
