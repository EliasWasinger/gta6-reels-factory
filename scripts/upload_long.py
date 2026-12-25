"""Publish a long 16:9 video made by render-long.yml: python scripts/upload_long.py <dir> <name> [--langs en,es] [--dry-run]

<dir>/<name>.<lang>.{mp4,srt,jpg,json}. English goes first. Each video is uploaded private, gets its subtitles and
thumbnail, and only then becomes public. It is written to data/queue.json, so running this twice never uploads twice.
"""
import argparse
import datetime as dt
import json
import os

import upload_shorts as U

TEXT = {
    "en": {"series": "eggs", "intro": "Fifteen GTA 6 secrets and easter eggs, with where each one is and how to trigger it, "
           "from a familiar cowboy hat to the portal to Vice City in 2002.",
           "note": "The maps are schematic and the drawings are our own, not gameplay. The voice and the drawings are made with AI. "
                   "The steps come from player guides, and we say so when the guides disagree.",
           "chapters": "Chapters", "sources": "Guides we checked", "ask": "Which one will you try first?"},
    "es": {"series": "eggs-es", "intro": "Quince secretos y easter eggs de GTA 6, con el lugar de cada uno y cómo activarlo, "
           "desde un sombrero vaquero muy conocido hasta el portal a la Vice City de 2002.",
           "note": "Los mapas son esquemáticos y los dibujos son nuestros, no son imágenes del juego. La voz y los dibujos están hechos con IA. "
                   "Los pasos salen de guías de jugadores, y cuando las guías no coinciden lo decimos.",
           "chapters": "Capítulos", "sources": "Guías consultadas", "ask": "¿Cuál será el primero en tu partida?"},
}


def describe(info, sources):
    t = TEXT[info["lang"]]
    s = U.SERIES[t["series"]]
    text = (f"{t['intro']}\n\n{t['chapters']}\n{info['chapters']}\n\n{t['ask']}\n\n{t['note']}\n\n{t['sources']}\n"
            + "\n".join(sources) + "\n\n" + s.get("footer", U.FOOTER) + s["hashtags"].replace("#Shorts", "").strip())
    assert len(info["title"]) <= 100 and len(text) <= 5000 and not set("<>") & set(info["title"] + text)
    return text


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dir")
    ap.add_argument("name")
    ap.add_argument("--langs", default="en,es")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    sources = json.load(open(os.path.join(os.path.dirname(U.QUEUE), "easter_eggs.json"), encoding="utf-8"))["_sources"]
    q = U.load_queue()
    yt = None if a.dry_run else U.youtube_client()
    if yt:
        U.own_channel(yt)
    for lang in a.langs.split(","):
        stem = os.path.join(a.dir, f"{a.name}.{lang}")
        info = json.load(open(stem + ".json", encoding="utf-8"))
        text = describe(info, sources)
        for ext in ("mp4", "srt", "jpg"):
            assert os.path.getsize(f"{stem}.{ext}") > 0
        if a.dry_run:
            print(f"[DRY_RUN] {info['title']}\n{text}\n")
            continue
        file = f"{a.name}.{lang}.mp4"
        item = next((i for i in q["items"] if i["kernel"] == "long" and i["file"] == file), None)
        if item and item["status"] == "scheduled":
            print(f"[skip] already public: https://youtu.be/{item['video_id']}")
            extras(yt, item["video_id"], stem, lang, only="thumbnail")   # running again sets a thumbnail that was refused
            continue
        s = U.SERIES[TEXT[lang]["series"]]
        if not item:
            vid = U.find_lost(yt, info["title"], q)      # uploaded by a run that died before saving the queue
            if not vid:
                from googleapiclient.http import MediaFileUpload
                req = yt.videos().insert(part="snippet,status", body={
                    "snippet": {"title": info["title"], "description": text, "categoryId": "20", "defaultLanguage": lang,
                                "defaultAudioLanguage": lang, "tags": [t for t in s["tags"] if t != "Shorts"]},
                    "status": {"privacyStatus": "private", "selfDeclaredMadeForKids": False, "containsSyntheticMedia": True,
                               "license": "youtube", "embeddable": True, "publicStatsViewable": True}},
                    media_body=MediaFileUpload(stem + ".mp4", chunksize=8 * 1024 * 1024, resumable=True))
                resp = None
                while resp is None:
                    _, resp = req.next_chunk(num_retries=5)
                vid = resp["id"]
            item = {"kernel": "long", "series": "long", "file": file, "source": "data/long_eggs.json", "lang": lang, "format": "long",
                    "duration": round(info["duration"], 1), "status": "uploaded", "video_id": vid, "publish_at": None, "title": info["title"]}
            q["items"].append(item)
            U.save_queue(q)
            print(f"[youtube] uploaded, still private: https://youtu.be/{vid}")
        vid = item["video_id"]
        extras(yt, vid, stem, lang)
        yt.videos().update(part="status", body={"id": vid, "status": {
            "privacyStatus": "public", "selfDeclaredMadeForKids": False, "containsSyntheticMedia": True,
            "license": "youtube", "embeddable": True, "publicStatsViewable": True}}).execute()
        stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        item.update(status="scheduled", publish_at=stamp, uploaded_at=stamp)
        U.save_queue(q)
        print(f"[youtube] public now: https://youtu.be/{vid} ('{info['title']}')")
    if yt:
        U.write_status([])


def extras(yt, vid, stem, lang, only=None):
    """Subtitles, thumbnail and playlist: a failure here is reported but does not stop the video."""
    from googleapiclient.http import MediaFileUpload

    def playlist():
        yt.playlistItems().insert(part="snippet", body={"snippet": {
            "playlistId": U.ensure_playlist(yt, "eggs" if lang == "en" else "eggs-es"),
            "resourceId": {"kind": "youtube#video", "videoId": vid}}}).execute()
    for name, step in (("subtitles", lambda: U.add_captions(yt, vid, stem + ".srt", lang)),
                       ("thumbnail", lambda: yt.thumbnails().set(videoId=vid, media_body=MediaFileUpload(stem + ".jpg", mimetype="image/jpeg")).execute()),
                       ("playlist", playlist)):
        if only and name != only:
            continue
        try:
            step()
            print(f"[youtube] {name} added")
        except Exception as err:
            print(f"::warning::{name}: {err}")


if __name__ == "__main__":
    main()
