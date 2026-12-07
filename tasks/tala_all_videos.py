import os, sys, subprocess, json, requests, torch
from pathlib import Path
from PIL import Image

subprocess.run([sys.executable, "-m", "pip", "install", "-q", "diffusers", "transformers", "accelerate", "safetensors", "imageio", "imageio-ffmpeg", "requests"], check=True)
from diffusers import StableVideoDiffusionPipeline
from diffusers.utils import export_to_video

manifest = json.loads(Path("data/tala_117_images.json").read_text(encoding="utf-8"))

token = os.environ.get("GH_TOKEN", "")
repo = "h776117073-eng/AI-Creative-Studio"
headers = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}
tag = "tala-videos-all"

r = requests.get(f"https://api.github.com/repos/{repo}/releases/tags/{tag}", headers=headers)
if r.status_code == 200:
    rel = r.json()
else:
    cr = requests.post(f"https://api.github.com/repos/{repo}/releases", headers=headers, json={
        "tag_name": tag,
        "name": "Tala All Styled Videos (Full HD)",
        "prerelease": True
    })
    rel = cr.json()

upload_url = rel["upload_url"].split("{")[0]
existing = {a["name"] for a in rel.get("assets", [])}
print(f"Release ready. Already uploaded: {len(existing)}/{len(manifest)}", flush=True)

pipe = StableVideoDiffusionPipeline.from_pretrained(
    "stabilityai/stable-video-diffusion-img2vid-xt",
    torch_dtype=torch.float16,
    variant="fp16"
)
pipe.enable_model_cpu_offload()

work = Path("tala_vid_work")
work.mkdir(exist_ok=True)

for item in manifest:
    idx = item["idx"]
    fid = item["id"]
    name = item["name"]
    asset_name = f"vid_{idx:03d}.mp4"
    if asset_name in existing:
        continue

    img_path = work / f"in_{idx:03d}.jpg"
    raw_mp4 = work / f"raw_{idx:03d}.mp4"
    hd_mp4 = work / asset_name

    dl_url = f"https://drive.google.com/uc?id={fid}&export=download"
    resp = requests.get(dl_url, timeout=30)
    resp.raise_for_status()
    img_path.write_bytes(resp.content)

    image = Image.open(img_path).convert("RGB").resize((576, 1024), Image.LANCZOS)
    generator = torch.manual_seed(42 + idx)
    frames = pipe(
        image,
        decode_chunk_size=4,
        generator=generator,
        motion_bucket_id=85,
        noise_aug_strength=0.02,
        num_frames=25,
        num_inference_steps=25,
    ).frames[0]

    export_to_video(frames, str(raw_mp4), fps=8)
    # Upscale to 1080x1920 Full HD smooth slow-motion MP4
    subprocess.run([
        "ffmpeg", "-y", "-i", str(raw_mp4),
        "-vf", "minterpolate=fps=24:mi_mode=blend,scale=1080:1920:flags=lanczos",
        "-c:v", "libx264", "-crf", "17", "-preset", "medium", "-pix_fmt", "yuv420p",
        str(hd_mp4)
    ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    with open(hd_mp4, "rb") as f:
        ur = requests.post(
            f"{upload_url}?name={asset_name}",
            headers={"Authorization": f"Bearer {token}", "Content-Type": "video/mp4"},
            data=f.read()
        )
    if ur.status_code in (200, 201):
        print(f"OK [{idx+1}/{len(manifest)}] {asset_name} ({name})", flush=True)
    else:
        print(f"ERR [{idx+1}] {ur.status_code} {ur.text[:200]}", flush=True)

    # Clean temp files to save disk
    for p in (img_path, raw_mp4, hd_mp4):
        if p.exists():
            p.unlink()

print("ALL_VIDEOS_BATCH_DONE", flush=True)
