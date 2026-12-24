# gta6-reels-factory

Turns my own GTA 6 crash compilation into vertical reels, one per crash. The commentary voice is removed and only the game sound is kept.

Everything runs in the cloud:

- **GitHub Actions (this public repo).** The repo holds only code, so Actions minutes are free. Workflows start only by hand (`workflow_dispatch`), so a pull request from a fork never sees the secret.
- **Kaggle (free GPU).**
  - The source videos live in a **private** Kaggle dataset (`gta6-raw`).
  - The notebook `gta6-reels` runs [`kaggle/reels/process.py`](kaggle/reels/process.py), and its outputs stay private.

## Pipeline

1. **Voice removal:** Demucs `htdemucs`, two stems, pinned `demucs==4.1.0`. It keeps `no_vocals`: engines, impacts and ambience.
2. **Crash detection:** finds sudden loud impacts in the voice-free track. Each one is snapped to the scene cuts around it, so a reel starts where its shot starts.
3. **Render:** 1080×1920 at 30 fps, H.264 (NVENC when available), AAC audio normalised to −14 LUFS.
   - `blur` (default): the whole frame in a 4:3 window over a blurred fill.
   - `crop`: fills the screen with the centre of the frame.

Outputs: `reels/*.mp4`, `thumbs/*.jpg`, `contact_sheet.jpg` and `manifest.json` (the times and score of each crash).

## Run

1. Upload the videos to a private Kaggle dataset named `gta6-raw` on kaggle.com (Datasets → New dataset → Private).
2. Set the `KAGGLE_API_TOKEN` secret from your own terminal: `gh secret set KAGGLE_API_TOKEN -R EliasWasinger/gta6-reels-factory`.
3. Start the workflow: Actions → **make-reels** → Run workflow, or `gh workflow run make-reels.yml -R EliasWasinger/gta6-reels-factory`.
4. Review the reels on kaggle.com → Code → `gta6-reels` → Output.

## Publish as Shorts

`daily-shorts.yml` takes the next pending reel from `data/queue.json` (best crash score first). It uploads the reel as a private video with `publishAt` 13:00, 16:00 or 23:00 UTC (comedy Shorts: 20:00 UTC), adds it to the "GTA 6 Crashes" playlist and commits the queue.

The pace is one Short a day, because of YouTube's inauthentic-content rule. Upload settings: Gaming category, `containsSyntheticMedia=false`, not made for kids.

One-time setup:
1. Create the channel and a Desktop OAuth client with the YouTube Data API v3 enabled.
2. From this folder, run `node scripts/get_youtube_token.mjs path\to\client_secret.json`. It stores the three `YOUTUBE_*` secrets and prints nothing.
3. Upload the first Short by hand: `gh workflow run daily-shorts.yml -f count=1 -f dry_run=false`. Then enable the cron.

Rockstar's policy (support.rockstargames.com, "Policy on posting copyrighted Rockstar Games material") tolerates gameplay clips. It says nothing about money made from them and keeps the right to take them down. It forbids pre-release or leaked footage, isolated cutscenes or spoilers, and in-game TV or comedy shown on its own.
