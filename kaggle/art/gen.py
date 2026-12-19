# Generates the easter egg illustrations on a Kaggle GPU with Stable Diffusion XL base 1.0
# (stabilityai, OpenRAIL++-M: commercial use of outputs allowed). Prompts are our own scene
# descriptions, with no game names, characters, logos or UI. Several candidates per egg; a
# person picks one per egg from contact_sheet.jpg before anything is used.
# Pinned: diffusers 0.43.0, model revision below, safetensors only, no remote code.
import json
import os
import subprocess
import sys

CONFIG = json.loads('__CONFIG__') if not '__CONFIG__'.startswith('__') else {}
MODEL = "stabilityai/stable-diffusion-xl-base-1.0"
REVISION = "462165984030d82259a11f4367a4eed129e94a7b"
OUT = "/kaggle/working"


def main():
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "diffusers==0.43.0"], check=True)
    import torch
    from diffusers import StableDiffusionXLPipeline
    from PIL import Image

    prompts = CONFIG["prompts"]
    ids = CONFIG.get("ids") or list(prompts["eggs"])
    n = int(CONFIG.get("candidates", 3))
    pipe = StableDiffusionXLPipeline.from_pretrained(
        MODEL, revision=REVISION, torch_dtype=torch.float16, variant="fp16", use_safetensors=True)
    pipe.to("cuda")
    pipe.set_progress_bar_config(disable=True)
    os.makedirs(f"{OUT}/art", exist_ok=True)
    thumbs = []
    for egg in ids:
        prompt = f"{prompts['eggs'][egg]}, {prompts['style']}"
        for k in range(n):
            g = torch.Generator("cuda").manual_seed(1000 + k)
            img = pipe(prompt=prompt, negative_prompt=prompts["negative"], width=1024, height=1024,
                       num_inference_steps=int(CONFIG.get("steps", 32)), guidance_scale=6.5, generator=g).images[0]
            path = f"{OUT}/art/{egg}_{k}.png"
            img.save(path)
            thumbs.append((egg, k, img.resize((256, 256))))
            print(f"[art] {egg} #{k}", flush=True)
    # Contact sheet: one row per egg, candidates left to right.
    sheet = Image.new("RGB", (256 * n, 256 * len(ids)), "black")
    for egg, k, t in thumbs:
        sheet.paste(t, (256 * k, 256 * ids.index(egg)))
    sheet.save(f"{OUT}/contact_sheet.jpg", quality=85)
    json.dump({"ids": ids, "candidates": n, "model": MODEL, "revision": REVISION}, open(f"{OUT}/art.json", "w"))
    print(f"[art] {len(thumbs)} images, sheet rows: {ids}")


if __name__ == "__main__":
    main()
