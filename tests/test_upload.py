"""Queue logic of scripts/upload_shorts.py (no YouTube calls)."""
import importlib.util
import json
import os

spec = importlib.util.spec_from_file_location("upload", os.path.join(os.path.dirname(__file__), "..", "scripts", "upload_shorts.py"))
U = importlib.util.module_from_spec(spec)
spec.loader.exec_module(U)


def manifest(tmp, kernel, mode, files):
    d = tmp / kernel / "reels"
    d.mkdir(parents=True)
    reels = []
    for i, f in enumerate(files):
        (d / f).write_bytes(b"x")
        reels.append({"file": f"reels/{f}", "crash_at": i, "start": i, "end": i + 10, "score": 10 - i})
    (tmp / kernel / "manifest.json").write_text(json.dumps({"config": {"mode": mode},
                                                             "videos": [{"source": "s.webm", "reels": reels}]}))


def test_sync_series_and_alternation(tmp_path):
    q = {"settings": {"per_day": 1}, "items": [
        {"file": "reels/old.mp4", "status": "scheduled", "publish_at": "2026-12-20T23:00:00Z", "video_id": "x"}]}
    for i in q["items"]:
        i.setdefault("kernel", U.DEFAULT_KERNEL)
        i.setdefault("series", "crash")
    manifest(tmp_path, "gta6-reels", "crash", ["old.mp4", "c1.mp4", "c2.mp4"])
    manifest(tmp_path, "gta6-vs", "segments", ["v1.mp4", "v2.mp4"])
    assert U.sync(q, str(tmp_path)) == 4            # old.mp4 is already known
    order = [i["series"] for i in U.pick(q, 4)]
    assert order == ["vs", "crash", "vs", "crash"]  # last published was a crash
    vs = next(i for i in q["items"] if i["series"] == "vs")
    title, desc = U.metadata(vs, q)
    assert "GTA 6 vs GTA 5 #1" in title and "Unofficial fan channel" in desc
    crash = next(i for i in q["items"] if i["series"] == "crash" and i["status"] == "pending")
    assert "#2" in U.metadata(crash, q)[0]


class _FakeYT:
    def __init__(self, videos):
        self._videos = videos

    def videos(self):
        return self

    def list(self, part, id):
        found = [v for v in self._videos if v["id"] in id.split(",")]
        return type("R", (), {"execute": lambda s: {"items": found}})()


def test_video_problems_flags_blocks_and_rejections():
    items = [{"file": f, "video_id": v, "title": f} for f, v in (("a", "A"), ("b", "B"), ("c", "C"), ("d", "D"))]
    yt = _FakeYT([
        {"id": "A", "status": {"uploadStatus": "processed"}},
        {"id": "B", "status": {"uploadStatus": "rejected", "rejectionReason": "claim"}},
        {"id": "C", "status": {"uploadStatus": "processed"}, "contentDetails": {"regionRestriction": {"blocked": ["DE", "FR"]}}},
    ])
    probs = {p["video_id"]: p["problem"] for p in U.video_problems(yt, items)}
    assert probs == {"B": "rejected", "C": "blocked", "D": "missing"}


def test_three_series_rotation_and_egg_metadata(tmp_path):
    q = {"settings": {"per_day": 1}, "items": [
        {"file": "reels/c0.mp4", "kernel": "gta6-reels", "series": "crash", "status": "scheduled",
         "publish_at": "2026-12-19T23:00:00Z", "video_id": "a"},
        {"file": "reels/v0.mp4", "kernel": "gta6-vs", "series": "vs", "status": "scheduled",
         "publish_at": "2026-12-20T23:00:00Z", "video_id": "b"}]}
    manifest(tmp_path, "gta6-reels", "crash", ["c0.mp4", "c1.mp4", "c2.mp4"])
    manifest(tmp_path, "gta6-vs", "segments", ["v0.mp4", "v1.mp4"])
    d = tmp_path / "gta6-eggs" / "reels"
    d.mkdir(parents=True)
    (d / "ufo.mp4").write_bytes(b"x")
    (tmp_path / "gta6-eggs" / "manifest.json").write_text(json.dumps({"config": {"mode": "eggs"}, "videos": [
        {"source": "data/easter_eggs.json", "reels": [{"file": "reels/ufo.mp4", "egg": "ufo", "label": "UFO abduction",
         "crash_at": 0, "start": 0, "end": 27, "score": 2, "region": "Kelly County", "steps": ["Go after 2 AM"],
         "see": "A UFO landing"}]}]}))
    assert U.sync(q, str(tmp_path)) == 4
    order = [i["series"] for i in U.pick(q, 4)]
    assert order == ["eggs", "crash", "vs", "crash"]   # never-published series first, then least recent
    egg = next(i for i in q["items"] if i["series"] == "eggs")
    title, desc = U.metadata(egg, q)
    assert "UFO abduction" in title and "Kelly County" in desc and "1. Go after 2 AM" in desc and "not gameplay" in desc


def test_spanish_twin_waits_for_english(tmp_path):
    q = {"settings": {"per_day": 1}, "items": []}
    d = tmp_path / "gta6-eggs" / "reels"
    d.mkdir(parents=True)
    reels = []
    for lang in ("en", "es"):
        (d / f"ufo.{lang}.mp4").write_bytes(b"x")
        (d / f"ufo.{lang}.srt").write_text("1\n00:00:00,000 --> 00:00:01,000\nhi\n")
        reels.append({"file": f"reels/ufo.{lang}.mp4", "captions": f"reels/ufo.{lang}.srt", "lang": lang,
                      "twin": None if lang == "en" else "reels/ufo.en.mp4", "egg": "ufo",
                      "label": "UFO" if lang == "en" else "OVNI", "crash_at": 0, "start": 0, "end": 27, "score": 2,
                      "region": "Kelly County", "steps": ["Go alone", "Wait"] if lang == "en" else ["Andá solo", "Esperá"],
                      "see": "A UFO" if lang == "en" else "Un OVNI"})
    (tmp_path / "gta6-eggs" / "manifest.json").write_text(json.dumps(
        {"config": {"mode": "eggs"}, "videos": [{"source": "data/easter_eggs.json", "reels": reels}]}))
    assert U.sync(q, str(tmp_path)) == 2
    es = next(i for i in q["items"] if i["series"] == "eggs-es")
    # Alone, the Spanish one is not ready; in one batch it comes right after its English twin.
    en = next(i for i in q["items"] if i["series"] == "eggs")
    en["status"] = "missing"
    assert U.pick(q, 2) == []
    en["status"] = "pending"
    assert [i["series"] for i in U.pick(q, 2)] == ["eggs", "eggs-es"]
    title, desc = U.metadata(es, q)
    assert "OVNI" in title and "1. Andá solo" in desc and "Canal de fans no oficial" in desc
    assert "Unofficial" not in desc


def test_pick_skips_kernels_that_were_not_fetched():
    q = {"items": [
        {"kernel": "gta6-reels", "series": "crash", "file": "reels/c.mp4", "status": "pending"},
        {"kernel": "gta6-eggs", "series": "eggs", "file": "reels/e.mp4", "status": "pending"}]}
    assert [i["series"] for i in U.pick(q, 2, {"gta6-eggs"})] == ["eggs"]
    assert U.pick(q, 2, set()) == []
    assert len(U.pick(q, 2)) == 2


def test_lanes_have_their_own_slot_and_the_translation_follows(tmp_path):
    q = {"settings": {"per_day": 1}, "items": []}
    manifest(tmp_path, "gta6-reels", "crash", ["c1.mp4"])
    d = tmp_path / "blocky" / "reels"
    d.mkdir(parents=True)
    reels = [{"file": f"reels/egg-{lang}.mp4", "lang": lang, "twin": None if lang == "en" else "reels/egg-en.mp4",
              "label": "POV: wrong egg" if lang == "en" else "POV: huevo equivocado", "crash_at": 0, "start": 0,
              "end": 16, "score": 0} for lang in ("en", "es")]
    (tmp_path / "blocky" / "manifest.json").write_text(json.dumps(
        {"config": {"mode": "blocky"}, "videos": [{"source": "blocky", "reels": reels}]}))
    assert U.sync(q, str(tmp_path)) == 3
    assert [i["series"] for i in U.pick(q, 3, lane="gta6")] == ["crash"]
    picked = U.pick(q, 3, lane="blocky")
    assert [i["series"] for i in picked] == ["blocky", "blocky-es"]
    title, desc = U.metadata(picked[1], q)
    assert title == "POV: huevo equivocado" and "no es gameplay" in desc and "GTA" not in desc
    a, b = U.next_slots(2, set(), U.LANES["blocky"])
    assert a.hour == b.hour == 20 and (b - a).days == 1


def test_every_series_belongs_to_a_known_lane():
    assert {U.lane_of(s) for s in U.SERIES} == set(U.LANES)


class FakeYouTube:
    """Answers the calls of repair() and find_lost(); keeps the updates."""
    def __init__(self, statuses, uploads=()):
        self.statuses, self.uploads, self.updates = statuses, uploads, []

    def videos(self):
        return self

    def playlistItems(self):
        me = self

        class Items:
            def list(self, **_):
                return Answer({"items": me.uploads})
        return Items()

    def list(self, id, **_):
        return Answer({"items": [{"id": v, "status": self.statuses[v]} for v in id.split(",") if v in self.statuses]})

    def update(self, body, **_):
        self.updates.append((body["id"], body["status"]["privacyStatus"]))
        return Answer({})


class Answer:
    def __init__(self, data):
        self.data = data

    def execute(self):
        return self.data


def _item(vid, **more):
    return {"kernel": "k", "series": "crash", "file": f"{vid}.mp4", "status": "scheduled", "video_id": vid,
            "publish_at": "2026-12-01T23:00:00Z", "title": vid, **more}


def test_repair_requeues_broken_and_releases_late(monkeypatch):
    import upload_shorts as u
    monkeypatch.setattr(u, "save_queue", lambda q: None)
    q = {"items": [_item("BROKEN"), _item("LATE"), _item("CLAIM"), _item("FINE"), _item("GONE"), _item("TWICE", redo=2)]}
    yt = FakeYouTube({"BROKEN": {"uploadStatus": "failed"}, "TWICE": {"uploadStatus": "failed"},
                      "LATE": {"uploadStatus": "processed", "privacyStatus": "private", "publishAt": "2026-12-01T23:00:00Z"},
                      "CLAIM": {"uploadStatus": "rejected"}, "FINE": {"uploadStatus": "processed", "privacyStatus": "public"}})
    notes = u.repair(yt, q)
    assert [i["status"] for i in q["items"]] == ["pending"] + ["scheduled"] * 5
    assert q["items"][0]["old_ids"] == ["BROKEN"] and q["items"][0]["video_id"] is None
    assert yt.updates == [("LATE", "public")] and len(notes) == 2


def test_find_lost_takes_over_only_unknown_recent_videos():
    import datetime as dt
    import upload_shorts as u
    at = lambda h: (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M:%SZ")
    row = lambda vid, title, h: {"snippet": {"title": title, "publishedAt": at(h), "resourceId": {"videoId": vid}}}
    yt = FakeYouTube({}, [row("KNOWN", "a", 1), row("OLD", "a", 90), row("LOST", "a", 2), row("OTHER", "b", 1)])
    assert u.find_lost(yt, "a", {"items": [_item("KNOWN")]}) == "LOST"
    assert u.find_lost(yt, "c", {"items": []}) is None
