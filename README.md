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

## Not yet

- YouTube channel, upload queue and scheduled publishing. These come after the reels are approved, following the other channel factories.
