import gc
import io
import json
import os
import pathlib
import subprocess
import sys
import time
import traceback

print("=== TALA CAFE 2D POP-ART I2V ON COLAB T4 ===", flush=True)
try:
    smi = subprocess.run(["nvidia-smi"], capture_output=True, text=True)
    print(smi.stdout or smi.stderr, flush=True)
except Exception as e:
    print("nvidia-smi err:", e, flush=True)

# Ensure required packages
pkgs = [
    "diffusers>=0.32.2",
    "transformers>=4.46.0",
    "accelerate>=0.34.0",
    "sentencepiece",
    "imageio",
    "imageio-ffmpeg",
    "safetensors",
    "requests",
    "Pillow",
]
print("[SETUP] Installing dependencies...", flush=True)
subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--upgrade"] + pkgs, check=True)
print("[SETUP] Dependencies installed.", flush=True)

import requests
import torch
from PIL import Image
from diffusers import LTXImageToVideoPipeline
from diffusers.utils import export_to_video

OWNER = "h776117073-eng"
REPO = "AI-Creative-Studio"
RELEASE_TAG = "tala-popart-i2v-v1"
GH_TOKEN = os.environ.get("GH_TOKEN", "").strip()
WORK_DIR = pathlib.Path("/tmp/tala_popart_i2v")
WORK_DIR.mkdir(parents=True, exist_ok=True)

HEADERS = {"Accept": "application/vnd.github+json"}
if GH_TOKEN:
    HEADERS["Authorization"] = f"Bearer {GH_TOKEN}"

def ensure_release(tag):
    if not GH_TOKEN:
        raise RuntimeError("GH_TOKEN missing inside Colab runtime")
    url = f"https://api.github.com/repos/{OWNER}/{REPO}/releases/tags/{tag}"
    r = requests.get(url, headers=HEADERS, timeout=30)
    if r.status_code == 200:
        return r.json()
    create_url = f"https://api.github.com/repos/{OWNER}/{REPO}/releases"
    payload = {
        "tag_name": tag,
        "name": "Tala Cafe 2D Pop-Art I2V Clips (Colab T4)",
        "body": "AI-animated 9:16 2D Cel-Shaded Pop-Art video clips generated on Colab T4 from approved Tala Cafe keyframes.",
        "draft": False,
        "prerelease": False,
    }
    cr = requests.post(create_url, headers=HEADERS, json=payload, timeout=30)
    cr.raise_for_status()
    return cr.json()

def upload_asset(release, file_path, content_type="video/mp4"):
    name = pathlib.Path(file_path).name
    # Remove existing asset with same name
    for a in release.get("assets", []):
        if a.get("name") == name:
            requests.delete(
                f"https://api.github.com/repos/{OWNER}/{REPO}/releases/assets/{a['id']}",
                headers=HEADERS,
                timeout=30,
            )
    upload_url = release["upload_url"].split("{")[0]
    with open(file_path, "rb") as f:
        data = f.read()
    up_headers = dict(HEADERS)
    up_headers["Content-Type"] = content_type
    ur = requests.post(f"{upload_url}?name={name}", headers=up_headers, data=data, timeout=120)
    ur.raise_for_status()
    asset = ur.json()
    print(f"[UPLOADED] {name} ({len(data)//1024} KB) -> {asset.get('browser_download_url')}", flush=True)
    return asset

def download_keyframe(name):
    out_p = WORK_DIR / f"{name}.jpg"
    api_url = f"https://api.github.com/repos/{OWNER}/{REPO}/contents/assets/tala_popart_i2v/{name}.jpg"
    r = requests.get(api_url, headers=HEADERS, timeout=30)
    r.raise_for_status()
    info = r.json()
    dl_url = info.get("download_url")
    raw = requests.get(dl_url, headers=HEADERS, timeout=60).content
    out_p.write_bytes(raw)
    print(f"[KEYFRAME] {name}.jpg downloaded ({len(raw)//1024} KB)", flush=True)
    return out_p

SHOTS = [
    {
        "id": "shot1_opener",
        "prompt": "High-energy 2D cel-shaded pop-art commercial animation. Dynamic fisheye camera punch-in on the smartphone screen bursting outward. The smiling cartoon young woman blinks happily and tilts her head energetically while roasted coffee beans, hot steaming coffee cup, and iced caramel macchiato spin and float dynamically around her. Thick black ink outlines, vivid flat pop-art yellow and purple colors, fluid traditional frame-by-frame animation.",
        "seed": 101,
    },
    {
        "id": "shot2_facade",
        "prompt": "Dynamic behind-the-scenes 2D animation transformation. The black-and-white rough sketch of the Yemeni stone cafe facade rapidly sweeps and fills with vivid flat pop-art yellow, coral, emerald, and coffee brown colors. Glowing neon perspective grid lines flash and expand outward in a fast fisheye camera push-in toward the warm glowing cafe doorway, playful ink motion lines, crisp 2D cel-shaded commercial animation.",
        "seed": 202,
    },
    {
        "id": "shot3_bts_dive",
        "prompt": "Explosive sakuga-style 2D rough animatic animation. The cartoon young woman with messy hair bun flies rapidly forward toward the fisheye lens, laughing excitedly as her reaching hand pushes toward camera. Her loose hair strands and cream COFFEE IS MY BFF shirt flutter dynamically in the wind while the curved neon red and green perspective grid tunnel rushes past at high speed.",
        "seed": 303,
    },
    {
        "id": "shot4_hero",
        "prompt": "High-impact 2D cel-shaded pop-art animation. The joyful cartoon young woman dives energetically toward the camera with wind ruffling her hair bun and cream COFFEE IS MY BFF t-shirt. She reaches happily as the steaming hot coffee cup, layered iced caramel macchiato, and gooey cheese-pull pizza slice float, spin, and bounce playfully around her with vivid comic speed lines and thick black ink outlines.",
        "seed": 404,
    },
    {
        "id": "shot5_cafe",
        "prompt": "Expressive, lively 2D cel-shaded character acting inside the cafe with carved wooden arches. The cheerful cartoon young woman bounces with pure joy, raising the steaming hot coffee cup high and playfully lifting the gooey three-cheese pizza slice as melted golden cheese stretches smoothly. Blinking eyes, radiant smile, subtle hair and shirt follow-through motion, bold thick black ink lines, vibrant pop-art yellow sky background.",
        "seed": 505,
    },
    {
        "id": "shot6_portal",
        "prompt": "Smooth symmetrical 2D pop-art portal tunnel animation. The emerald-green and golden-yellow checkered arched corridor zooms steadily forward into the bright golden center. Along the left and right edges, the steaming hot coffee cup, iced caramel macchiato with drizzle, and melting cheese pizza slice gently bob, tilt, and rotate with crisp thick black outlines, joyful energetic commercial finale.",
        "seed": 606,
    },
]

NEGATIVE = "worst quality, inconsistent motion, blurry, jittery, distorted, deformed face, extra limbs, photorealistic, 3d render, watermark clutter"

release = ensure_release(RELEASE_TAG)
print(f"[RELEASE] Ready: {release.get('html_url')}", flush=True)

# Download all keyframes first
kf_paths = {}
for s in SHOTS:
    kf_paths[s["id"]] = download_keyframe(s["id"])

# Load LTX-Video I2V pipeline (T4-safe float16 + CPU offload + VAE tiling)
print("[MODEL] Loading Lightricks/LTX-Video...", flush=True)
t0 = time.time()
pipe = LTXImageToVideoPipeline.from_pretrained(
    "Lightricks/LTX-Video",
    torch_dtype=torch.float16,
)
pipe.enable_model_cpu_offload()
if hasattr(pipe, "vae") and hasattr(pipe.vae, "enable_tiling"):
    pipe.vae.enable_tiling()
print(f"[MODEL] Loaded in {time.time()-t0:.1f}s", flush=True)

WIDTH = 480
HEIGHT = 832
NUM_FRAMES = 73
FPS = 24
STEPS = 30
GUIDANCE = 3.0

state = {
    "model": "Lightricks/LTX-Video",
    "width": WIDTH,
    "height": HEIGHT,
    "num_frames": NUM_FRAMES,
    "fps": FPS,
    "steps": STEPS,
    "completed": [],
    "failed": [],
}

for idx, s in enumerate(SHOTS, 1):
    sid = s["id"]
    print(f"\n[SHOT {idx}/{len(SHOTS)}] START {sid}", flush=True)
    ts = time.time()
    try:
        img = Image.open(kf_paths[sid]).convert("RGB").resize((WIDTH, HEIGHT), Image.Resampling.LANCZOS)
        gen = torch.Generator(device="cuda").manual_seed(s["seed"])
        out = pipe(
            image=img,
            prompt=s["prompt"],
            negative_prompt=NEGATIVE,
            width=WIDTH,
            height=HEIGHT,
            num_frames=NUM_FRAMES,
            num_inference_steps=STEPS,
            guidance_scale=GUIDANCE,
            generator=gen,
        )
        frames = out.frames[0]
        mp4_path = WORK_DIR / f"{sid}.mp4"
        export_to_video(frames, str(mp4_path), fps=FPS)
        elapsed = time.time() - ts
        print(f"[SHOT {idx}/{len(SHOTS)}] DONE {sid} in {elapsed:.1f}s -> {mp4_path.stat().st_size//1024} KB", flush=True)
        asset = upload_asset(release, mp4_path, content_type="video/mp4")
        state["completed"].append({
            "id": sid,
            "elapsed_sec": round(elapsed, 1),
            "size_bytes": mp4_path.stat().st_size,
            "download_url": asset.get("browser_download_url"),
        })
        # Refresh release object so asset list stays current
        release = ensure_release(RELEASE_TAG)
    except Exception as exc:
        print(f"[SHOT {idx}/{len(SHOTS)}] FAILED {sid}: {exc}", flush=True)
        traceback.print_exc()
        state["failed"].append({"id": sid, "error": str(exc)})
    finally:
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()

state_path = WORK_DIR / "state.json"
state_path.write_text(json.dumps(state, indent=2), encoding="utf-8")
upload_asset(release, state_path, content_type="application/json")

print("\n=== SUMMARY ===", flush=True)
print(json.dumps(state, indent=2), flush=True)
if len(state["completed"]) == 0:
    raise RuntimeError("No clips generated successfully.")
