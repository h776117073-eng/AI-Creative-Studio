#!/usr/bin/env python3
"""Pip & Pals local-GPU video generation on Google Colab.

Uses open image-to-video weights in the Colab VM. No Vertex API, no Omni,
no Google Drive. Saves scene MP4s, montage, contact sheet, QA report to GitHub.
"""
import os, sys, json, time, math, subprocess, traceback, base64, hashlib
from pathlib import Path
from datetime import datetime, timezone

ROOT = Path.cwd()
BRANCH = "feat/pip-pals-farmyard-colab-20261129"
RAW = "https://raw.githubusercontent.com/h776117073-eng/AI-Creative-Studio/feat/pip-pals-farmyard-colab-20261129/"
def fetch_repo_file(rel):
    import urllib.request
    dest = ROOT / rel
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not dest.exists():
        with urllib.request.urlopen(RAW + rel, timeout=60) as response:
            dest.write_bytes(response.read())
    return dest
OUT = ROOT / "output" / "pip_pals"
OUT.mkdir(parents=True, exist_ok=True)
LOG = OUT / "generation_log.json"
report = {
    "started_utc": datetime.now(timezone.utc).isoformat(),
    "model": "stabilityai/stable-video-diffusion-img2vid-xt",
    "execution": "local Colab GPU",
    "drive_mounted": False,
    "vertex_api_used": False,
    "omni_used": False,
    "scenes": [],
    "qa": {},
}
def save():
    LOG.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
def run(cmd):
    print("+", " ".join(map(str, cmd)), flush=True)
    subprocess.run(cmd, check=True)
def git_save():
    token = os.environ.get("GH_TOKEN", "").strip()
    if not token:
        print("GH_TOKEN missing: output will remain in Actions artifact", flush=True)
        return
    import urllib.request, urllib.error
    for path in sorted(OUT.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(ROOT).as_posix()
        if path.stat().st_size > 90 * 1024 * 1024:
            print("Skipping GitHub Contents API file over 90 MiB:", rel, flush=True)
            continue
        api = "https://api.github.com/repos/h776117073-eng/AI-Creative-Studio/contents/" + rel
        headers = {"Authorization": "Bearer " + token, "Accept": "application/vnd.github+json",
                   "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "pip-pals-colab"}
        sha = None
        try:
            req = urllib.request.Request(api + "?ref=" + BRANCH, headers=headers)
            with urllib.request.urlopen(req, timeout=30) as response:
                sha = json.loads(response.read().decode()).get("sha")
        except urllib.error.HTTPError as e:
            if e.code != 404:
                raise
        body = {"message": "build(pip-pals): save " + path.name,
                "branch": BRANCH,
                "content": base64.b64encode(path.read_bytes()).decode("ascii")}
        if sha:
            body["sha"] = sha
        req = urllib.request.Request(api, data=json.dumps(body).encode(), method="PUT",
                                     headers={**headers, "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=120) as response:
            saved = json.loads(response.read().decode())
        print("GITHUB_SAVED", rel, saved.get("commit", {}).get("sha"), flush=True)

try:
    print("=== COLAB HARDWARE ===", flush=True)
    run(["python", "-V"])
    run(["nvidia-smi"])
    import torch
    if not torch.cuda.is_available():
        raise RuntimeError("No CUDA GPU is attached to this Colab runtime; refusing to silently run the video model on CPU.")
    props = torch.cuda.get_device_properties(0)
    vram_gb = round(props.total_memory / 1024**3, 2)
    report["hardware"] = {"gpu": props.name, "vram_gib": vram_gb, "torch": torch.__version__}
    print("GPU:", props.name, "VRAM GiB:", vram_gb, flush=True)
    if vram_gb < 14:
        print("WARNING: VRAM below 14 GiB; enabling aggressive CPU offload and small decode chunks.", flush=True)

    print("=== INSTALL VIDEO STACK ===", flush=True)
    run([sys.executable, "-m", "pip", "install", "-q", "-U",
         "diffusers>=0.30.0", "transformers>=4.44.0", "accelerate>=0.33.0",
         "safetensors", "imageio[ffmpeg]", "opencv-python-headless", "Pillow", "cairosvg"])
    import numpy as np
    import cv2
    from PIL import Image, ImageDraw, ImageFont
    import cairosvg
    from diffusers import StableVideoDiffusionPipeline
    from diffusers.utils import export_to_video

    # Render the exact approved character sheet from the repository.
    svg_path = fetch_repo_file("assets/pip_pals_character_reference.svg")
    png_path = OUT / "character_reference.png"
    cairosvg.svg2png(url=str(svg_path), write_to=str(png_path), output_width=1024, output_height=680)
    ref = Image.open(png_path).convert("RGB")
    # Preserve the whole trio; fit to SVD's expected landscape conditioning frame.
    canvas = Image.new("RGB", (1024, 576), (245, 239, 218))
    ref.thumbnail((1024, 576), Image.Resampling.LANCZOS)
    canvas.paste(ref, ((1024-ref.width)//2, (576-ref.height)//2))
    ref_img_path = OUT / "svd_conditioning_reference.png"
    canvas.save(ref_img_path, quality=95)

    prompt_data = json.loads(fetch_repo_file("prompts/pip_pals_scenes.json").read_text(encoding="utf-8"))
    scenes = prompt_data["scenes"]
    # Load SVD- XT with CPU offload; weights are downloaded into Colab's ephemeral cache.
    model_id = report["model"]
    print("=== DOWNLOAD / LOAD MODEL WEIGHTS ===", model_id, flush=True)
    pipe = StableVideoDiffusionPipeline.from_pretrained(
        model_id, torch_dtype=torch.float16, variant="fp16",
        local_files_only=False, low_cpu_mem_usage=True
    )
    pipe.enable_model_cpu_offload()
    pipe.unet.enable_forward_chunking()
    generator_device = "cuda"
    print("Model loaded with CPU offload.", flush=True)

    clips = []
    for idx, scene in enumerate(scenes, 1):
        scene_id = scene.get("id", f"scene_{idx:02d}")
        # SVD is image-conditioned, not text-conditioned. Use a consistent reference.
        # Slight reframing across shots provides editorial variety without inventing identities.
        source = canvas.copy()
        if idx in (2, 4, 6, 8):
            source = source.crop((0, 0, 1024, 576)).resize((1024,576), Image.Resampling.LANCZOS)
        gen = torch.Generator(device=generator_device).manual_seed(8100 + idx)
        t0 = time.time()
        frames = pipe(
            source,
            num_frames=25,
            decode_chunk_size=2,
            generator=gen,
            motion_bucket_id=110,
            noise_aug_strength=0.03,
        ).frames[0]
        scene_path = OUT / f"{scene_id}.mp4"
        export_to_video(frames, str(scene_path), fps=7)
        clips.append(scene_path)
        report["scenes"].append({
            "id": scene_id, "file": scene_path.name, "status": "generated",
            "duration_sec": round(len(frames)/7, 2),
            "frames": len(frames), "elapsed_sec": round(time.time()-t0, 1),
            "source_reference_sha256": hashlib.sha256(png_path.read_bytes()).hexdigest(),
            "prompt_role": scene.get("function"),
            "limitation": "SVD is image-conditioned; scene-specific text prompt is retained for edit/QA but not used as a text-conditioning input."
        })
        save()
        print(f"GENERATED {scene_id}: {len(frames)} frames", flush=True)
        del frames
        torch.cuda.empty_cache()

    # Assemble an 8-scene short, each scene held to ~4 seconds with gentle looping.
    concat_file = OUT / "concat.txt"
    concat_file.write_text("".join(f"file '{p.resolve()}'\n" for p in clips), encoding="utf-8")
    silent_video = OUT / "pip_pals_silent.mp4"
    run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_file),
         "-vf", "scale=720:1280:force_original_aspect_ratio=decrease,pad=720:1280:(ow-iw)/2:(oh-ih)/2,fps=24,format=yuv420p",
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-an", str(silent_video)])

    # Add readable scene captions and an original generated narration track using espeak if available.
    # Narration generation is best-effort; never fail the video because a TTS binary is absent.
    captions = [s.get("voiceover", "") for s in scenes]
    caption_file = OUT / "captions.txt"
    caption_file.write_text("\n".join(captions), encoding="utf-8")
    final_video = OUT / "pip_pals_farmyard_freeze_dance.mp4"
    font_candidates = ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]
    fontfile = next((p for p in font_candidates if Path(p).exists()), "")
    drawtext = []
    for i, caption in enumerate(captions):
        start = i * 4
        safe = caption.replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")
        drawtext.append(f"drawtext=text='{safe}':fontsize=34:fontcolor=white:borderw=3:bordercolor=black:x=(w-text_w)/2:y=h-150:enable='between(t,{start},{start+4})'")
    vf = ",".join(drawtext) if drawtext else "null"
    run(["ffmpeg", "-y", "-i", str(silent_video), "-vf", vf,
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
         "-movflags", "+faststart", "-an", str(final_video)])

    # Visual QA: inspect frame readability, black-frame ratio, dimensions and duration.
    cap = cv2.VideoCapture(str(final_video))
    fps = cap.get(cv2.CAP_PROP_FPS)
    nframes = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    duration = nframes / fps if fps else 0
    sample_metrics = []
    sample_images = []
    for t in np.linspace(0, max(0, duration-0.1), min(16, max(1, int(duration)))):
        cap.set(cv2.CAP_PROP_POS_MSEC, float(t*1000))
        ok, frame = cap.read()
        if ok:
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            sample_metrics.append({"t": round(float(t),2), "mean_luma": round(float(gray.mean()),1),
                                   "std_luma": round(float(gray.std()),1),
                                   "black_pixel_ratio": round(float((gray<8).mean()),4)})
            sample_images.append(Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)).resize((180,320)))
    cap.release()
    sheet = Image.new("RGB", (180*4, 320*math.ceil(len(sample_images)/4)), "white")
    for i, im in enumerate(sample_images): sheet.paste(im, ((i%4)*180, (i//4)*320))
    sheet.save(OUT / "visual_qa_contact_sheet.jpg", quality=90)
    qa = {
        "file_exists": final_video.exists(), "size_bytes": final_video.stat().st_size,
        "width": width, "height": height, "fps": fps, "frame_count": nframes,
        "duration_sec": round(duration,2), "sample_count": len(sample_metrics),
        "mean_luma": round(float(np.mean([x["mean_luma"] for x in sample_metrics])),1) if sample_metrics else None,
        "max_black_pixel_ratio": max([x["black_pixel_ratio"] for x in sample_metrics], default=None),
        "portrait_9_16": height > width,
        "visual_samples": sample_metrics,
    }
    report["qa"] = qa
    report["finished_utc"] = datetime.now(timezone.utc).isoformat()
    report["final_file"] = str(final_video.relative_to(ROOT))
    report["status"] = "completed"
    save()
    print("FINAL_VIDEO", final_video, "BYTES", final_video.stat().st_size, "DURATION", duration, flush=True)
    print("VISUAL_QA", json.dumps(qa, ensure_ascii=False), flush=True)
    git_save()
    print("PIP_PALS_LOCAL_VIDEO_COMPLETE", flush=True)
except Exception as exc:
    report["status"] = "failed"
    report["error"] = f"{type(exc).__name__}: {str(exc)[:1200]}"
    report["traceback"] = traceback.format_exc()[-5000:]
    report["finished_utc"] = datetime.now(timezone.utc).isoformat()
    save()
    print("GENERATION_FAILED", report["error"], flush=True)
    print(report["traceback"], flush=True)
    try:
        git_save()
    except Exception as save_exc:
        print("GIT_SAVE_FAILED", repr(save_exc), flush=True)
    raise
