"""Channel page: show the current state, or apply data/channel.json and branding/banner.jpg.

Usage: python scripts/channel.py [--apply]
The YouTube Data API cannot change the channel name, handle or profile picture: the owner does that in Studio.
"""
import json
import os
import sys

from upload_shorts import CHANNEL_ID, youtube_client

ROOT = os.path.join(os.path.dirname(__file__), "..")


def show(c):
    b = c.get("brandingSettings", {})
    print(json.dumps({"name": c["snippet"]["title"], "handle": c["snippet"].get("customUrl"),
                      "description": b.get("channel", {}).get("description"), "keywords": b.get("channel", {}).get("keywords"),
                      "banner": bool(b.get("image", {}).get("bannerExternalUrl")),
                      "made_for_kids": c["status"].get("madeForKids"),
                      "self_declared_made_for_kids": c["status"].get("selfDeclaredMadeForKids")}, indent=1, ensure_ascii=False))


def main():
    yt = youtube_client()

    def get():
        return yt.channels().list(part="snippet,brandingSettings,status", mine=True).execute()["items"][0]
    c = get()
    if c["id"] != CHANNEL_ID:
        raise SystemExit("the token belongs to another channel")
    show(c)
    if "--apply" not in sys.argv:
        return
    from googleapiclient.http import MediaFileUpload
    cfg = json.load(open(os.path.join(ROOT, "data", "channel.json"), encoding="utf-8"))
    # channels.update replaces brandingSettings as a whole, so keep the fields we don't manage.
    old = c.get("brandingSettings", {})
    new = {"channel": {**old.get("channel", {}), "description": cfg["description"][:1000],
                       "keywords": " ".join(f'"{k}"' if " " in k else k for k in cfg["keywords"])[:500]}}
    if old.get("image"):
        new["image"] = old["image"]
    banner = os.path.join(ROOT, "branding", "banner.jpg")
    if os.path.exists(banner):
        up = yt.channelBanners().insert(body={}, media_body=MediaFileUpload(banner, mimetype="image/jpeg")).execute()
        new["image"] = {"bannerExternalUrl": up["url"]}
    yt.channels().update(part="brandingSettings", body={"id": c["id"], "brandingSettings": new}).execute()
    print("applied")
    show(get())


if __name__ == "__main__":
    main()
