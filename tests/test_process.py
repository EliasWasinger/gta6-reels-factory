"""Offline checks of the Kaggle job on synthetic media (no GPU, no Demucs)."""
import importlib.util
import os
import subprocess
import wave

import numpy as np

spec = importlib.util.spec_from_file_location("process", os.path.join(os.path.dirname(__file__), "..", "kaggle", "reels", "process.py"))
P = importlib.util.module_from_spec(spec)
spec.loader.exec_module(P)


def write_wav(path, seconds, impacts, sr=44100):
    rng = np.random.default_rng(1)
    x = 0.02 * rng.standard_normal(int(seconds * sr))            # engine-like bed
    for t in impacts:                                             # short loud bangs
        i = int(t * sr)
        n = int(0.4 * sr)
        x[i:i + n] += 0.8 * rng.standard_normal(n) * np.exp(-np.linspace(0, 6, n))
    pcm = (np.clip(x, -1, 1) * 32767).astype(np.int16)
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())


def test_sh_accepts_strings_and_lists():
    assert P.sh("echo hi", capture=True).stdout.strip() == "hi"
    assert P.sh(["echo", "hi"], capture=True).stdout.strip() == "hi"


def test_impacts_found(tmp_path):
    wav = str(tmp_path / "a.wav")
    impacts = [10.0, 31.0, 55.0, 80.0]
    write_wav(wav, 100, impacts)
    peaks = P.impact_peaks(wav, 100.0)
    times = [t for t, _ in peaks]
    for t in impacts:
        assert any(abs(t - p) < 0.3 for p in times), (t, times)


def test_windows_snap_to_cuts():
    wins = P.windows([(30.0, 5.0), (33.0, 4.0), (70.0, 3.0)], [20.0, 26.0, 36.0, 60.0, 75.0], 100.0)
    assert wins[0]["start"] == 26.0 and wins[0]["end"] == 36.0
    assert len(wins) == 2                     # the crash at 33 s is inside the first clip
    assert P.CFG["min_len"] <= wins[1]["end"] - wins[1]["start"] <= P.CFG["max_len"]


def test_render_vertical(tmp_path):
    video, wav, out = str(tmp_path / "v.mp4"), str(tmp_path / "a.wav"), str(tmp_path / "r.mp4")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=1280x720:r=30:d=12",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", video], check=True)
    write_wav(wav, 12, [5.0])
    enc = ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "30"]
    for layout in ("blur", "crop", "stack"):
        P.CFG["layout"] = layout
        P.render(video, wav, {"start": 1.0, "end": 9.0}, out, enc)
        info = P.probe(out)
        assert (info["width"], info["height"]) == (1080, 1920)
        assert 7.5 < info["duration"] < 8.5


def test_split_detection_and_segments(tmp_path):
    """8 s of full-frame video, then 10 s of two different pictures side by side."""
    full, side, both = str(tmp_path / "f.mp4"), str(tmp_path / "s.mp4"), str(tmp_path / "b.mp4")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "gradients=s=1280x720:r=30:d=8:speed=0.05",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", full], check=True)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "gradients=s=640x720:r=30:c0=0x203060:c1=0xa0c0f0",
                    "-f", "lavfi", "-i", "smptehdbars=s=640x720:r=30", "-filter_complex", "[0][1]hstack",
                    "-t", "10", "-c:v", "libx264", "-pix_fmt", "yuv420p", side], check=True)
    lst = tmp_path / "l.txt"
    lst.write_text(f"file '{full}'\nfile '{side}'\n")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", both],
                   check=True)
    flags, fps = P.split_flags(both)
    assert flags[: int(7 * fps)].mean() < 0.2
    assert flags[int(9 * fps):].mean() > 0.8
    P.CFG["max_reels"] = 30
    wins = P.segment_windows([8.0], flags, fps, 18.0)
    assert len(wins) == 1 and 7.9 <= wins[0]["start"] <= 8.2 and wins[0]["end"] >= 17.5
