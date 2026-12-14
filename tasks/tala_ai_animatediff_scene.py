import os, sys, json, zipfile, subprocess, shutil
from pathlib import Path

SCENE_INDEX = int(globals().get("SCENE_INDEX", 1))
ASSET_ZIP = Path("/content/tala_ai_assets.zip")
ASSET_ROOT = Path("/content/tala_ai_assets/tala_ai")
OUT = Path("/content/tala_ai_output")
OUT.mkdir(parents=True, exist_ok=True)

SCENES = {
  1: {"name": "Tala Alone After Closing", "prompt": "Continue the exact same stylized 3D animated Tala character and cafe from the input frame. Tala is sitting alone at her table after closing time. Her head is gently lowered; her shoulders move with subtle natural breathing. She slowly lifts her head, blinks once, and looks toward the table with quiet curiosity. Very small believable facial acting, gentle hair movement, slow cinematic dolly-in, warm coffee-brown and ivory interior, premium feature-animation lighting. No new people, no scene change, no text."},
  2: {"name": "The Golden Coffee Bean", "prompt": "Continue the exact same composition, character, outfit, table and cafe from the input frame. A single tiny golden coffee bean gently enters from above, falls slowly, rotates naturally, and lands softly on the wooden table. Tala's eyes widen with genuine surprise and her head follows the bean. The bean emits a subtle warm golden glow that softly illuminates her face. Cinematic close-up, controlled movement, no extra objects, no additional characters."},
  3: {"name": "A Curious Touch", "prompt": "Continue the exact same Tala character and cafe. Tala leans forward carefully and slowly extends her right hand toward the glowing coffee bean. Her index finger approaches and gently touches the bean. Her expression changes from curiosity to a small shy smile. Natural shoulder, elbow, wrist and finger movement, correct hand anatomy, gentle camera arc around the table, soft golden reflections. Keep the bean on the table and preserve the original composition."},
  4: {"name": "The Golden Heart", "prompt": "Continue the exact same Tala character, outfit and cafe. Tala gently brings her hands close to her mouth and softly blows toward the glowing coffee bean. A delicate ribbon of golden steam rises from the bean, curls organically, and gradually forms one clear heart shape above it. Warm light reflects naturally in Tala's eyes; her expression becomes peaceful and touched. Slow cinematic close-up, elegant subtle particles, no magical explosion, no extra hands."},
  5: {"name": "A Warm Ending", "prompt": "Continue the exact same Tala character and cafe. Tala rises smoothly from the chair, straightens her posture, and gives the camera a warm genuine smile. The golden heart-shaped steam floats above the coffee and remains clearly visible. The cafe gradually brightens with warm coffee-brown, ivory and soft gold light. The camera slowly pulls back to a balanced wide cinematic composition. Keep the lower-center area visually clean for a real Arabic title overlay added in editing. No generated text or logos."}
}
NEGATIVE = ("low quality, blurry, flicker, jitter, frame warping, face morphing, changed identity, "
 "different hairstyle, different outfit, extra people, male person, male silhouette, "
 "duplicate character, extra arms, extra fingers, missing fingers, broken hands, "
 "floating objects, deformed coffee bean, distorted table, inconsistent cafe, "
 "random text, subtitles, watermark, logo, photorealistic live action")

def ensure_assets():
    anchor = ASSET_ROOT / "anchors" / f"scene_{SCENE_INDEX:02d}.jpg"
    if not anchor.exists():
        if not ASSET_ZIP.exists():
            raise FileNotFoundError(f"Missing asset archive: {ASSET_ZIP}")
        with zipfile.ZipFile(ASSET_ZIP) as z:
            z.extractall("/content/tala_ai_assets")
    if not anchor.exists():
        raise FileNotFoundError(f"Missing scene anchor: {anchor}")
    return anchor

def load_pipeline():
    if "_TALA_AI_PIPE" in globals():
        return globals()["_TALA_AI_PIPE"], bool(globals().get("_TALA_AI_IP", False))
    print("[TALA] Installing/validating video-generation dependencies...", flush=True)
    subprocess.run([sys.executable, "-m", "pip", "install", "-q",
        "diffusers==0.36.0", "transformers==4.57.1", "accelerate",
        "safetensors", "imageio", "imageio-ffmpeg", "huggingface_hub>=0.34.0"], check=True)
    import torch
    from diffusers import AnimateDiffVideoToVideoPipeline, DDIMScheduler, MotionAdapter
    base_id = "Lykon/dreamshaper-8"
    adapter_id = "guoyww/animatediff-motion-adapter-v1-5-2"
    print("[TALA] Python:", sys.version, flush=True)
    print("[TALA] Torch:", torch.__version__, "CUDA:", torch.cuda.is_available(), flush=True)
    if not torch.cuda.is_available():
        raise RuntimeError("Colab runtime has no CUDA GPU; refusing to render on CPU.")
    props = torch.cuda.get_device_properties(0)
    print("[TALA] GPU:", props.name, "VRAM_GB:", round(props.total_memory / 1024**3, 2), flush=True)
    print("[TALA] Loading AnimateDiff motion adapter...", flush=True)
    adapter = MotionAdapter.from_pretrained(adapter_id, torch_dtype=torch.float16)
    print("[TALA] Loading DreamShaper SD1.5 base + AnimateDiff...", flush=True)
    pipe = AnimateDiffVideoToVideoPipeline.from_pretrained(base_id, motion_adapter=adapter, torch_dtype=torch.float16)
    pipe.scheduler = DDIMScheduler.from_pretrained(base_id, subfolder="scheduler",
        clip_sample=False, timestep_spacing="linspace", beta_schedule="linear", steps_offset=1)
    pipe.vae.enable_slicing()
    try:
        pipe.enable_attention_slicing("max")
    except Exception:
        pass
    ip_enabled = False
    try:
        print("[TALA] Loading IP-Adapter reference conditioning...", flush=True)
        pipe.load_ip_adapter("h94/IP-Adapter", subfolder="models", weight_name="ip-adapter-plus_sd15.bin")
        pipe.set_ip_adapter_scale(0.28)
        ip_enabled = True
        print("[TALA] IP-Adapter enabled for Drive character/cafe reference sheet.", flush=True)
    except Exception as e:
        print("[TALA] IP-Adapter unavailable; retaining exact source-frame conditioning:", repr(e), flush=True)
    pipe.enable_model_cpu_offload()
    globals()["_TALA_AI_PIPE"] = pipe
    globals()["_TALA_AI_IP"] = ip_enabled
    globals()["_TALA_AI_TORCH"] = torch
    return pipe, ip_enabled

def main_scene():
    from PIL import Image, ImageDraw
    import numpy as np
    import imageio_ffmpeg
    scene = SCENES.get(SCENE_INDEX)
    if scene is None:
        raise ValueError(f"Unknown SCENE_INDEX={SCENE_INDEX}")
    anchor_path = ensure_assets()
    ref_path = ASSET_ROOT / "reference_sheet.jpg"
    if not ref_path.exists():
        raise FileNotFoundError(ref_path)
    anchor = Image.open(anchor_path).convert("RGB")
    ref_sheet = Image.open(ref_path).convert("RGB")
    pipe, ip_enabled = load_pipeline()
    torch = globals()["_TALA_AI_TORCH"]
    raw_path = OUT / f"scene_{SCENE_INDEX:02d}_raw.mp4"
    out_path = OUT / f"scene_{SCENE_INDEX:02d}.mp4"
    preview_path = OUT / f"scene_{SCENE_INDEX:02d}_preview.jpg"
    qa_path = OUT / f"scene_{SCENE_INDEX:02d}_qa.json"
    width, height, steps = 512, 288, 20
    if torch.cuda.get_device_properties(0).total_memory < 14 * 1024**3:
        width, height, steps = 384, 216, 16
    resized = anchor.resize((width, height), Image.Resampling.LANCZOS)
    input_frames = [resized.copy() for _ in range(16)]
    prompt = ("high quality stylized 3D animated feature film, polished cinematic CGI, "
        "same Tala character from the reference image, same face, freckles, hair bun, "
        "white shirt and brown trousers, same cafe design, physically believable motion. " + scene["prompt"])
    print(f"[TALA] SCENE {SCENE_INDEX}/5: {scene['name']}", flush=True)
    print(f"[TALA] Anchor: {anchor_path.name}; model: AnimateDiff Video-to-Video; size: {width}x{height}; frames: 16; steps: {steps}; IP adapter: {ip_enabled}", flush=True)
    kwargs = dict(video=input_frames, prompt=prompt, negative_prompt=NEGATIVE,
        num_inference_steps=steps, guidance_scale=5.2, strength=0.42,
        generator=torch.Generator(device="cpu").manual_seed(20261214 + SCENE_INDEX))
    if ip_enabled:
        kwargs["ip_adapter_image"] = ref_sheet
    try:
        result = pipe(**kwargs)
    except torch.cuda.OutOfMemoryError:
        print("[TALA] CUDA OOM at primary size; retrying this scene at 320x180 / 14 steps.", flush=True)
        torch.cuda.empty_cache()
        width, height = 320, 180
        kwargs["video"] = [anchor.resize((width, height), Image.Resampling.LANCZOS).copy() for _ in range(16)]
        kwargs["num_inference_steps"] = 14
        kwargs["strength"] = 0.38
        result = pipe(**kwargs)
    frames = result.frames[0]
    if len(frames) < 8:
        raise RuntimeError(f"AnimateDiff returned too few frames: {len(frames)}")
    print("[TALA] Generated frames:", len(frames), flush=True)
    picks = [0, max(1, len(frames)//4), len(frames)//2, min(len(frames)-1, 3*len(frames)//4), len(frames)-1]
    sheet = Image.new("RGB", (960, 420), (36, 24, 16))
    draw = ImageDraw.Draw(sheet)
    for i, idx in enumerate(picks):
        im = frames[idx].convert("RGB").resize((188, 350), Image.Resampling.LANCZOS)
        x = i * 192 + 2
        sheet.paste(im, (x, 4))
        draw.text((x + 4, 365), f"SCENE {SCENE_INDEX} / FRAME {idx+1}", fill=(255, 225, 170))
    sheet.save(preview_path, quality=90)
    small = [np.asarray(f.convert("RGB").resize((128, 72)), dtype=np.float32) for f in frames]
    diffs = [float(np.mean(np.abs(small[i] - small[i-1]))) for i in range(1, len(small))]
    motion_mean = float(np.mean(diffs)) if diffs else 0.0
    luma_mean = float(np.mean([np.asarray(f.convert("L"), dtype=np.float32).mean() for f in frames]))
    sharpness = float(np.mean([
        np.var(np.diff(np.asarray(f.convert("L"), dtype=np.float32), axis=0)) +
        np.var(np.diff(np.asarray(f.convert("L"), dtype=np.float32), axis=1))
        for f in frames
    ]))
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    from diffusers.utils import export_to_video
    export_to_video(frames, str(raw_path), fps=8)
    filters = [
        "setpts=2*PTS,minterpolate=fps=24:mi_mode=mci:mc_mode=aobmc:vsbmc=1,scale=1920:1080:flags=lanczos",
        "setpts=2*PTS,minterpolate=fps=24:mi_mode=blend,scale=1920:1080:flags=lanczos"
    ]
    last_error = ""
    for vf in filters:
        cmd = [ffmpeg, "-y", "-i", str(raw_path), "-vf", vf, "-an",
            "-c:v", "libx264", "-crf", "17", "-preset", "medium",
            "-pix_fmt", "yuv420p", str(out_path)]
        p = subprocess.run(cmd, capture_output=True, text=True)
        if p.returncode == 0 and out_path.exists() and out_path.stat().st_size > 100_000:
            last_error = ""
            break
        last_error = (p.stderr or p.stdout or "")[-3000:]
    if last_error:
        raise RuntimeError("FFmpeg interpolation failed: " + last_error)
    qa = {"scene_index": SCENE_INDEX, "scene_name": scene["name"],
        "model": "AnimateDiffVideoToVideoPipeline / DreamShaper-8 / motion-adapter-v1-5-2",
        "ip_adapter_enabled": ip_enabled, "source_anchor": anchor_path.name,
        "frames_generated": len(frames), "output_width": 1920, "output_height": 1080,
        "target_fps": 24, "target_duration_seconds": 4.0,
        "motion_mean": motion_mean, "mean_luma": luma_mean,
        "sharpness_proxy": sharpness, "output_bytes": out_path.stat().st_size,
        "status": "PASS" if out_path.stat().st_size > 100_000 and luma_mean > 4 else "WARN"}
    qa_path.write_text(json.dumps(qa, ensure_ascii=False, indent=2), encoding="utf-8")
    print("[TALA] SCENE_QA:", json.dumps(qa, ensure_ascii=False), flush=True)
    print("[TALA] OUTPUT:", out_path, flush=True)
    try: raw_path.unlink()
    except OSError: pass
    torch.cuda.empty_cache()

main_scene()
