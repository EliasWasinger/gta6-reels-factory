"""Kaggle GPU job: turn a GTA 6 crash compilation into vertical reels, one per crash.

1. Demucs (two stems) removes the commentary voice and keeps the game sound.
2. Crashes are found as loud audio impacts in the voice-free track, snapped to scene cuts.
3. Each crash is rendered as a 1080x1920 clip with the voice-free audio.

Inputs: the video files of a private Kaggle dataset (mounted under /kaggle/input).
Outputs in /kaggle/working: reels/*.mp4, thumbs/*.jpg, contact_sheet.jpg, manifest.json.
"""
import glob
import json
import os
import re
import shutil
import subprocess
import sys

import numpy as np
from scipy.ndimage import uniform_filter1d
from scipy.signal import find_peaks

# The workflow replaces the next line with the validated run inputs.
CONFIG = json.loads('__CONFIG__') if not '__CONFIG__'.startswith('__') else {}
CFG = {"file_match": "crash", "max_reels": 30, "layout": "blur", "min_gap": 12.0,
       "pre": 5.0, "post": 6.0, "min_len": 7.0, "max_len": 20.0, "scene": 0.30, **CONFIG}

DEMUCS = "demucs==4.1.0"
WORK, TMP = "/kaggle/working", "/tmp/gta"
VIDEO_EXT = (".webm", ".mp4", ".mkv", ".mov", ".m4v")
HOP = 0.025          # envelope hop, seconds
WIN = 0.050          # envelope window, seconds


def sh(cmd, check=True, capture=False):
    print("+", " ".join(cmd) if isinstance(cmd, list) else cmd, flush=True)
    return subprocess.run(cmd, check=check, text=True, shell=isinstance(cmd, str),
                          capture_output=capture)


def probe(path):
    out = sh(["ffprobe", "-v", "error", "-print_format", "json", "-show_format",
              "-show_streams", path], capture=True).stdout
    info = json.loads(out)
    v = next(s for s in info["streams"] if s["codec_type"] == "video")
    num, den = (v.get("avg_frame_rate") or "30/1").split("/")
    return {"duration": float(info["format"]["duration"]), "width": int(v["width"]),
            "height": int(v["height"]), "fps": float(num) / float(den or 1)}


def slug(name):
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40]


def separate(video, tmp):
    """Return the path of the voice-free (no_vocals) wav for a video."""
    audio = f"{tmp}/audio.wav"
    sh(["ffmpeg", "-y", "-v", "error", "-i", video, "-vn", "-ac", "2", "-ar", "44100", audio])
    sh([sys.executable, "-m", "demucs", "--two-stems", "vocals", "-n", "htdemucs",
        "-d", "cuda", "-o", f"{tmp}/sep", audio])
    found = glob.glob(f"{tmp}/sep/**/no_vocals.wav", recursive=True)
    if not found:
        raise SystemExit("Demucs produced no no_vocals.wav")
    os.remove(audio)
    return found[0]


def impact_peaks(wav, duration):
    """Times (s) and scores of sudden loud impacts in the voice-free track."""
    proc = subprocess.run(["ffmpeg", "-v", "error", "-i", wav, "-ac", "1", "-ar", "8000",
                           "-f", "s16le", "-"], check=True, capture_output=True)
    x = np.frombuffer(proc.stdout, dtype=np.int16).astype(np.float32) / 32768.0
    hop, win = int(8000 * HOP), int(8000 * WIN)
    n = max(1, (len(x) - win) // hop)
    frames = np.lib.stride_tricks.as_strided(x, shape=(n, win), strides=(x.strides[0] * hop, x.strides[0]))
    db = 20 * np.log10(np.sqrt((frames ** 2).mean(axis=1)) + 1e-6)
    # Baseline = mean level over the previous 2 s; an impact is a big jump above it.
    base_len = int(2.0 / HOP)
    base = uniform_filter1d(db, size=base_len, origin=base_len // 2 - 1, mode="nearest")
    jump = np.clip(db - base, 0, None)
    loud = np.clip(db - np.percentile(db, 50), 0, None)
    score = jump * np.sqrt(loud + 1e-3)
    height = max(np.percentile(score, 97), 1e-3)
    idx, props = find_peaks(score, height=height, distance=int(CFG["min_gap"] / HOP))
    order = np.argsort(props["peak_heights"])[::-1][: int(CFG["max_reels"])]
    peaks = sorted((float(idx[i] * HOP + WIN / 2), float(props["peak_heights"][i])) for i in order)
    return [(t, s) for t, s in peaks if 2.0 < t < duration - 2.0]


def scene_cuts(video):
    """Scene-change times (s), on a low-res, low-fps copy of the stream."""
    vf = f"fps=10,scale=320:-2,select='gt(scene,{CFG['scene']})',showinfo"
    for hw in (["-hwaccel", "cuda"], []):
        p = subprocess.run(["ffmpeg", "-hide_banner", *hw, "-i", video, "-an", "-vf", vf,
                            "-f", "null", "-"], text=True, capture_output=True)
        if p.returncode == 0:
            break
        print(f"scene detection failed with {hw or 'cpu'}; retrying", flush=True)
    return sorted(float(m) for m in re.findall(r"pts_time:([0-9.]+)", p.stderr))


def windows(peaks, cuts, duration):
    """One [start, end] per crash: from the cut that opens its shot to the cut after it."""
    out, prev_end = [], 0.0
    for t, s in peaks:
        before = [c for c in cuts if t - 12.0 <= c <= t - 1.5]
        after = [c for c in cuts if t + 2.5 <= c <= t + 12.0]
        start = before[-1] if before else t - CFG["pre"]
        end = after[0] if after else t + CFG["post"]
        if end - start < CFG["min_len"]:
            pad = (CFG["min_len"] - (end - start)) / 2
            start, end = start - pad, end + pad
        if end - start > CFG["max_len"]:
            start, end = max(start, t - CFG["max_len"] * 0.4), min(end, t + CFG["max_len"] * 0.6)
        start, end = max(0.0, start), min(duration, end)
        if start < prev_end:          # overlaps the previous crash: same clip, skip it
            continue
        out.append({"crash_at": round(t, 2), "start": round(start, 2), "end": round(end, 2),
                    "score": round(s, 2)})
        prev_end = end
    return out


def split_flags(video, fps=2.0):
    """Per-frame (at `fps`) True when the frame is a left/right side-by-side comparison:
    a strong vertical seam at the centre compared with the rest of the picture."""
    w, h = 320, 180
    p = subprocess.run(["ffmpeg", "-v", "error", "-i", video, "-vf", f"fps={fps},scale={w}:{h},format=gray",
                        "-f", "rawvideo", "-"], check=True, capture_output=True)
    frames = np.frombuffer(p.stdout, dtype=np.uint8).reshape(-1, h, w).astype(np.int16)
    dd = np.abs(np.diff(frames, axis=2))                         # (n, h, w-1) column-to-column change
    d = dd.mean(axis=1)                                         # (n, w-1)
    col = d[:, w // 2 - 4: w // 2 + 3].argmax(axis=1) + w // 2 - 4
    seam = d[np.arange(len(d)), col]
    base = np.median(d, axis=1) + 1.0
    # A real seam runs down most of the picture, not just one strong edge in part of it.
    rows = dd[np.arange(len(dd)), :, col]                       # (n, h) change across the seam per row
    row_base = np.median(dd, axis=2) + 1.0                      # (n, h)
    through = (rows > 3 * row_base).mean(axis=1)
    # Both halves carry picture (not a black bar or a fade).
    halves_lit = (frames[:, :, : w // 2].mean(axis=(1, 2)) > 12) & (frames[:, :, w // 2:].mean(axis=(1, 2)) > 12)
    return (seam / base > CFG.get("seam_ratio", 4.0)) & (through > 0.5) & halves_lit, fps


def segment_windows(cuts, flags, fps, duration):
    """Reels from runs of side-by-side shots: shots between scene cuts whose frames are mostly
    split are merged; runs are chunked into pieces of at most `seg_max` seconds."""
    seg_min, seg_max = CFG.get("seg_min", 6.0), CFG.get("seg_max", 25.0)
    bounds = [0.0] + [c for c in cuts if 0 < c < duration] + [duration]
    runs, cur = [], None
    for a, b in zip(bounds, bounds[1:]):
        f = flags[int(a * fps): max(int(a * fps) + 1, int(b * fps))]
        split = len(f) > 0 and f.mean() >= 0.6
        if split:
            cur = [cur[0], b] if cur else [a, b]
        elif cur:
            runs.append(cur)
            cur = None
    if cur:
        runs.append(cur)
    out = []
    for a, b in runs:
        length = b - a
        if length < seg_min:
            continue
        n = int(np.ceil(length / seg_max))
        step = length / n
        for k in range(n):
            s, e = a + k * step, a + (k + 1) * step
            out.append({"crash_at": round((s + e) / 2, 2), "start": round(s + 0.05, 2), "end": round(e - 0.05, 2),
                        "score": round(length, 1)})
    out.sort(key=lambda w: -w["score"])
    return sorted(out[: int(CFG["max_reels"])], key=lambda w: w["start"])


FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def label(text):
    if not os.path.exists(FONT):
        return ""
    return (f",drawtext=fontfile={FONT}:text='{text}':x=28:y=24:fontsize=54:fontcolor=white:"
            "box=1:boxcolor=black@0.55:boxborderw=14")


def video_filter():
    if CFG["layout"] == "stack":
        # Side-by-side source: left half (GTA 6) on top, right half (GTA 5) below. Each half is
        # cut to 9:8 keeping its bottom part, which also drops corner logos at the very top.
        half = "crop=w=iw/2:h=ih:x={x}:y=0,crop=w=iw:h=trunc(iw*8/9/2)*2:x=0:y=ih-oh,scale=1080:960,setsar=1"
        return ("split[l][r];"
                f"[l]{half.format(x=0)}{label(CFG.get('label_top', 'GTA 6'))}[t];"
                f"[r]{half.format(x='iw/2')}{label(CFG.get('label_bottom', 'GTA 5'))}[b];"
                "[t][b]vstack,fps=30,format=yuv420p")
    if CFG["layout"] == "crop":   # fill the screen with the centre of the frame
        return "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,fps=30,format=yuv420p"
    # blur: the whole action in a 4:3 window over a blurred copy of itself
    return ("split[a][b];"
            "[a]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=24:2,eq=brightness=-0.06[bg];"
            "[b]crop='min(iw,ih*4/3)':ih,scale=1080:-2[fg];"
            "[bg][fg]overlay=(W-w)/2:(H-h)/2,fps=30,format=yuv420p")


def encoder():
    test = subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=c=black:s=256x256:d=0.2",
                           "-c:v", "h264_nvenc", "-f", "null", "-"], capture_output=True)
    if test.returncode == 0:
        return ["-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "21", "-b:v", "0"]
    return ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20"]


def render(video, novox, w, path, enc):
    dur = w["end"] - w["start"]
    af = (f"afade=t=in:d=0.15,afade=t=out:st={max(0.0, dur - 0.4):.2f}:d=0.4,"
          "loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000")
    sh(["ffmpeg", "-y", "-v", "error", "-ss", f"{w['start']:.3f}", "-t", f"{dur:.3f}", "-i", video,
        "-ss", f"{w['start']:.3f}", "-t", f"{dur:.3f}", "-i", novox,
        "-filter_complex", f"[0:v]{video_filter()}[v];[1:a]{af}[a]",
        "-map", "[v]", "-map", "[a]", *enc, "-c:a", "aac", "-b:a", "192k",
        "-movflags", "+faststart", "-shortest", path])


def preview(videos):
    """Cheap look at each video: probe info, scene-cut count and a 6x5 sheet of evenly spaced frames."""
    out = []
    for video in videos:
        name = slug(os.path.splitext(os.path.basename(video))[0])
        info = probe(video)
        step = info["duration"] / 31
        sh(["ffmpeg", "-y", "-v", "error", "-i", video, "-vf",
            f"fps=1/{step:.3f},scale=320:-2,tile=6x5:padding=4", "-frames:v", "1", f"{WORK}/preview_{name}.jpg"])
        cuts = scene_cuts(video)
        out.append({"source": os.path.basename(video), **info, "scene_cuts": len(cuts),
                    "mean_shot": round(info["duration"] / max(1, len(cuts)), 1)})
        print(f"== {name}: {out[-1]}", flush=True)
    json.dump(out, open(f"{WORK}/preview.json", "w"), indent=2)


def main():
    os.makedirs(f"{WORK}/reels", exist_ok=True)
    os.makedirs(f"{WORK}/thumbs", exist_ok=True)
    sh("nvidia-smi --query-gpu=name,memory.total --format=csv", check=False)
    inputs = glob.glob("/kaggle/input/**/*", recursive=True)
    print("inputs:", [os.path.basename(p) for p in inputs if p.lower().endswith(VIDEO_EXT)], flush=True)
    videos = [p for p in inputs
              if p.lower().endswith(VIDEO_EXT) and CFG["file_match"].lower() in os.path.basename(p).lower()]
    if not videos:
        raise SystemExit(f"no video matches '{CFG['file_match']}'")
    if CFG.get("preview"):
        return preview(sorted(videos))
    sh(f"pip install -q {DEMUCS}")
    enc = encoder()
    manifest = {"config": CFG, "videos": []}
    for video in sorted(videos):
        name = slug(os.path.splitext(os.path.basename(video))[0])
        tmp = f"{TMP}/{name}"
        os.makedirs(tmp, exist_ok=True)
        info = probe(video)
        print(f"== {name}: {info}", flush=True)
        cuts = scene_cuts(video)
        if CFG.get("mode") == "segments":
            flags, fps = split_flags(video)
            wins = segment_windows(cuts, flags, fps, info["duration"])
            print(f"{flags.mean():.0%} side-by-side frames, {len(cuts)} cuts, {len(wins)} reels", flush=True)
            if not wins:
                print(f"no side-by-side sections in {name}", flush=True)
                continue
            novox = separate(video, tmp)
        else:
            novox = separate(video, tmp)
            peaks = impact_peaks(novox, info["duration"])
            wins = windows(peaks, cuts, info["duration"])
            print(f"{len(peaks)} impacts, {len(cuts)} cuts, {len(wins)} reels", flush=True)
        for i, w in enumerate(wins, 1):
            stem = f"{name}_{i:02d}_t{int(w['crash_at'])//60:02d}m{int(w['crash_at'])%60:02d}s"
            render(video, novox, w, f"{WORK}/reels/{stem}.mp4", enc)
            sh(["ffmpeg", "-y", "-v", "error", "-ss", f"{w['crash_at']:.2f}", "-i", video,
                "-frames:v", "1", "-vf", "scale=480:-2", f"{WORK}/thumbs/{stem}.jpg"])
            w["file"] = f"reels/{stem}.mp4"
        manifest["videos"].append({"source": os.path.basename(video), **info, "reels": wins})
        shutil.rmtree(tmp, ignore_errors=True)
    json.dump(manifest, open(f"{WORK}/manifest.json", "w"), indent=2)
    thumbs = sorted(glob.glob(f"{WORK}/thumbs/*.jpg"))
    if thumbs:
        rows = (len(thumbs) + 5) // 6
        sh(["ffmpeg", "-y", "-v", "error", "-pattern_type", "glob", "-i", f"{WORK}/thumbs/*.jpg",
            "-vf", f"scale=320:-2,tile=6x{rows}:padding=4", "-frames:v", "1", f"{WORK}/contact_sheet.jpg"],
           check=False)
    print(f"DONE: {sum(len(v['reels']) for v in manifest['videos'])} reels", flush=True)


if __name__ == "__main__":
    main()
