import os, sys, json, zipfile, subprocess
from pathlib import Path

SCENE_INDEX = int(globals().get("SCENE_INDEX", 1))
ASSET_ZIP = Path("/content/tala_ai_assets.zip")
ASSET_ROOT = Path("/content/tala_ai_assets/tala_ai")
OUT = Path("/content/tala_ai_output")
OUT.mkdir(parents=True, exist_ok=True)

SCENES = {
  1: {"name":"Tala Alone After Closing","strength":0.68,"prompt":"She sits alone at a wooden café table, head lowered. She slowly raises her head, blinks, and looks at the table with quiet curiosity. Medium shot, warm bright face light, gentle push-in."},
  2: {"name":"The Golden Coffee Bean","strength":0.42,"prompt":"Same seated Tala and table. One golden coffee bean falls, rotates, and lands softly on the wood. Tala's eyes widen and follow it; its warm glow lights her face."},
  3: {"name":"A Curious Touch","strength":0.38,"prompt":"Same Tala and table. She leans forward, reaches with her right hand, and touches the glowing bean with one fingertip. Her curious look becomes a shy smile. Natural hand motion."},
  4: {"name":"The Golden Heart","strength":0.42,"prompt":"Same Tala and bean. She gently blows toward it. Golden steam rises and curls into one clear heart above the table. Warm reflections in her eyes; peaceful close-up."},
  5: {"name":"A Warm Ending","strength":0.52,"prompt":"Same Tala and café. She rises smoothly, straightens, and smiles warmly at camera. The golden steam heart floats above the bean. Café lights brighten; camera pulls back, leaving space below for title."}
}
BASE_PROMPT = "Stylized 3D film. Tala: brown eyes, freckles, dark bun, white tee, brown trousers, white sneakers, black bracelet. "
NEGATIVE = ("different face, changed hair, changed outfit, extra people, men, duplicate character, "
            "extra limbs, malformed hands, flicker, blur, dark underexposure, random text, watermark, "
            "logo, photorealistic live action")

def ensure_assets():
    character = ASSET_ROOT / "references" / "tala_character.jpg"
    cafe = ASSET_ROOT / "references" / "tala_cafe_interior.jpg"
    if not character.exists() or not cafe.exists():
        if not ASSET_ZIP.exists():
            raise FileNotFoundError(f"Missing asset archive: {ASSET_ZIP}")
        with zipfile.ZipFile(ASSET_ZIP) as z:
            z.extractall("/content/tala_ai_assets")
    if not character.exists() or not cafe.exists():
        raise FileNotFoundError("Drive Tala character or café interior reference is missing")
    return character, cafe

def load_pipeline():
    if "_TALA_AI_PIPE" in globals():
        return globals()["_TALA_AI_PIPE"], globals()["_TALA_AI_TORCH"]
    print("[TALA] Replacing the preinstalled Diffusers package with the verified stable 0.35.1 build...", flush=True)
    subprocess.run([sys.executable, "-m", "pip", "uninstall", "-y", "diffusers"], check=False, capture_output=True, text=True)
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--no-cache-dir",
        "diffusers==0.35.1", "transformers==4.57.1", "accelerate==1.10.1",
        "safetensors", "imageio", "imageio-ffmpeg", "huggingface_hub==0.36.2"], check=True)
    import torch
    import importlib, importlib.metadata
    # Colab preloads several ML packages. Clear their cached modules so Python
    # imports the freshly installed, mutually compatible versions from disk.
    for prefix in ("diffusers", "transformers", "huggingface_hub"):
        for module_name in list(sys.modules):
            if module_name == prefix or module_name.startswith(prefix + "."):
                del sys.modules[module_name]
    importlib.invalidate_caches()
    disk_versions = {name: importlib.metadata.version(name) for name in
                     ("diffusers", "transformers", "huggingface-hub")}
    import diffusers, transformers, huggingface_hub
    print("[TALA] Verified ML package versions:", disk_versions,
          "modules:", diffusers.__version__, transformers.__version__,
          huggingface_hub.__version__, flush=True)
    if disk_versions["diffusers"] != "0.35.1" or diffusers.__version__ != "0.35.1":
        raise RuntimeError("Wrong Diffusers build after reinstall")
    if disk_versions["transformers"] != "4.57.1" or transformers.__version__ != "4.57.1":
        raise RuntimeError("Wrong Transformers build after reinstall")
    if disk_versions["huggingface-hub"] != "0.36.2" or huggingface_hub.__version__ != "0.36.2":
        raise RuntimeError("Wrong Hugging Face Hub build after reinstall")
    from huggingface_hub.errors import XetAuthorizationError
    from diffusers.utils import is_flax_available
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
    print("[TALA] Loading DreamShaper SD1.5 + AnimateDiff...", flush=True)
    pipe = AnimateDiffVideoToVideoPipeline.from_pretrained(
        base_id, motion_adapter=adapter, torch_dtype=torch.float16)
    pipe.scheduler = DDIMScheduler.from_pretrained(
        base_id, subfolder="scheduler", clip_sample=False,
        timestep_spacing="linspace", beta_schedule="linear", steps_offset=1)
    pipe.vae.enable_slicing()
    try:
        pipe.enable_attention_slicing("max")
    except Exception:
        pass
    print("[TALA] Loading mandatory IP-Adapter character identity reference...", flush=True)
    pipe.load_ip_adapter("h94/IP-Adapter", subfolder="models",
        weight_name="ip-adapter-plus_sd15.bin")
    pipe.set_ip_adapter_scale(0.85)
    pipe.enable_model_cpu_offload()
    globals()["_TALA_AI_PIPE"] = pipe
    globals()["_TALA_AI_TORCH"] = torch
    print("[TALA] Character IP-Adapter enabled at scale 0.85.", flush=True)
    return pipe, torch

def main_scene():
    from PIL import Image, ImageDraw, ImageEnhance, ImageOps
    import numpy as np
    import imageio_ffmpeg
    from diffusers.utils import export_to_video

    scene = SCENES.get(SCENE_INDEX)
    if scene is None:
        raise ValueError(f"Unknown SCENE_INDEX={SCENE_INDEX}")
    char_path, cafe_path = ensure_assets()
    if SCENE_INDEX == 1:
        source_path = cafe_path
    else:
        source_path = OUT / f"scene_{SCENE_INDEX-1:02d}_last_frame.png"
        if not source_path.exists() and SCENE_INDEX == 2:
            source_path = ASSET_ROOT / "continuity" / "scene_01_last_frame.png"
        if not source_path.exists():
            raise FileNotFoundError(f"Missing continuity frame from previous scene: {source_path}")

    source_image = Image.open(source_path).convert("RGB")
    character_image = Image.open(char_path).convert("RGB")
    pipe, torch = load_pipeline()
    props = torch.cuda.get_device_properties(0)
    width, height, steps = 512, 288, 20
    if props.total_memory < 14 * 1024**3:
        width, height, steps = 384, 216, 16

    source_frame = ImageOps.fit(source_image, (width, height),
        method=Image.Resampling.LANCZOS, centering=(0.5, 0.54))
    input_frames = [source_frame.copy() for _ in range(16)]
    prompt = BASE_PROMPT + scene["prompt"]
    token_count = int(pipe.tokenizer(prompt, truncation=False,
        return_tensors="pt").input_ids.shape[-1])
    negative_tokens = int(pipe.tokenizer(NEGATIVE, truncation=False,
        return_tensors="pt").input_ids.shape[-1])
    if token_count > 76:
        raise ValueError(f"CLIP prompt exceeds 76 tokens ({token_count}); shorten it before rendering.")
    if negative_tokens > 76:
        raise ValueError(f"CLIP negative prompt exceeds 76 tokens ({negative_tokens}).")

    raw_path = OUT / f"scene_{SCENE_INDEX:02d}_raw.mp4"
    out_path = OUT / f"scene_{SCENE_INDEX:02d}.mp4"
    preview_path = OUT / f"scene_{SCENE_INDEX:02d}_preview.jpg"
    qa_path = OUT / f"scene_{SCENE_INDEX:02d}_qa.json"
    last_frame_path = OUT / f"scene_{SCENE_INDEX:02d}_last_frame.png"
    strength = float(scene["strength"])

    print(f"[TALA] SCENE {SCENE_INDEX}/5: {scene['name']}", flush=True)
    print(f"[TALA] Source: {source_path.name}; Drive character: {char_path.name}; "
          f"CLIP tokens: {token_count}; size: {width}x{height}; frames: 16; steps: {steps}; "
          f"strength: {strength}; IP adapter scale: 0.85", flush=True)

    kwargs = dict(video=input_frames, prompt=prompt, negative_prompt=NEGATIVE,
        num_inference_steps=steps, guidance_scale=5.2, strength=strength,
        generator=torch.Generator(device="cpu").manual_seed(20261214 + SCENE_INDEX),
        ip_adapter_image=character_image)
    try:
        result = pipe(**kwargs)
    except torch.cuda.OutOfMemoryError:
        print("[TALA] CUDA OOM; retrying at 320x180 / 14 steps.", flush=True)
        torch.cuda.empty_cache()
        width, height = 320, 180
        kwargs["video"] = [ImageOps.fit(source_image, (width,height),
            method=Image.Resampling.LANCZOS).copy() for _ in range(16)]
        kwargs["num_inference_steps"] = 14
        kwargs["strength"] = max(0.32, strength - 0.12)
        result = pipe(**kwargs)

    frames = result.frames[0]
    if len(frames) < 8:
        raise RuntimeError(f"AnimateDiff returned too few frames: {len(frames)}")
    frames = [ImageEnhance.Brightness(f.convert("RGB")).enhance(1.08) for f in frames]
    frames[-1].save(last_frame_path, format="PNG")
    print("[TALA] Generated frames:", len(frames), "and saved continuity frame:", last_frame_path.name, flush=True)

    picks = [0, max(1,len(frames)//4), len(frames)//2,
             min(len(frames)-1,3*len(frames)//4), len(frames)-1]
    sheet = Image.new("RGB",(960,390),(36,24,16))
    draw = ImageDraw.Draw(sheet)
    for i,idx in enumerate(picks):
        im = frames[idx].convert("RGB").resize((316,178),Image.Resampling.LANCZOS)
        x = (i%3)*320+2
        y = (i//3)*195+2
        sheet.paste(im,(x,y))
        draw.text((x+6,y+180),f"SCENE {SCENE_INDEX} / FRAME {idx+1}",fill=(255,225,170))
    sheet.save(preview_path,quality=91,optimize=True)

    small = [np.asarray(f.resize((128,72)),dtype=np.float32) for f in frames]
    diffs = [float(np.mean(np.abs(small[i]-small[i-1]))) for i in range(1,len(small))]
    motion_mean = float(np.mean(diffs)) if diffs else 0.0
    luma_mean = float(np.mean([np.asarray(f.convert("L"),dtype=np.float32).mean() for f in frames]))
    sharpness = float(np.mean([
        np.var(np.diff(np.asarray(f.convert("L"),dtype=np.float32),axis=0)) +
        np.var(np.diff(np.asarray(f.convert("L"),dtype=np.float32),axis=1))
        for f in frames
    ]))

    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    export_to_video(frames,str(raw_path),fps=8)
    filters = [
      "setpts=2*PTS,minterpolate=fps=24:mi_mode=mci:mc_mode=aobmc:vsbmc=1,"
      "scale=1920:1080:flags=lanczos,eq=brightness=0.04:contrast=1.05:saturation=1.08,"
      "tpad=stop_mode=clone:stop_duration=2.0,fps=24,trim=end_frame=96,setpts=N/(24*TB)",
      "setpts=2*PTS,minterpolate=fps=24:mi_mode=blend,scale=1920:1080:flags=lanczos,"
      "eq=brightness=0.04:contrast=1.05:saturation=1.08,"
      "tpad=stop_mode=clone:stop_duration=2.0,fps=24,trim=end_frame=96,setpts=N/(24*TB)"
    ]
    last_error = ""
    for vf in filters:
        cmd=[ffmpeg,"-y","-i",str(raw_path),"-vf",vf,"-an",
             "-c:v","libx264","-crf","17","-preset","medium",
             "-pix_fmt","yuv420p","-frames:v","96","-r","24","-t","4",str(out_path)]
        p=subprocess.run(cmd,capture_output=True,text=True)
        if p.returncode==0 and out_path.exists() and out_path.stat().st_size>100_000:
            last_error=""
            break
        last_error=(p.stderr or p.stdout or "")[-3000:]
    if last_error:
        raise RuntimeError("FFmpeg interpolation/padding failed: "+last_error)

    qa={"scene_index":SCENE_INDEX,"scene_name":scene["name"],
        "model":"AnimateDiffVideoToVideoPipeline / DreamShaper-8 / motion-adapter-v1-5-2",
        "ip_adapter_enabled":True,"ip_adapter_scale":0.85,
        "source_frame":source_path.name,"character_reference":char_path.name,
        "prompt_tokens":token_count,"negative_prompt_tokens":negative_tokens,
        "strength":strength,"frames_generated":len(frames),
        "output_width":1920,"output_height":1080,"target_fps":24,
        "target_duration_seconds":4.0,"motion_mean":motion_mean,
        "mean_luma":luma_mean,"sharpness_proxy":sharpness,
        "output_bytes":out_path.stat().st_size,
        "status":"PASS" if out_path.stat().st_size>100_000 and motion_mean>0.01 and luma_mean>18 else "WARN"}
    qa_path.write_text(json.dumps(qa,ensure_ascii=False,indent=2),encoding="utf-8")
    print("[TALA] SCENE_QA:",json.dumps(qa,ensure_ascii=False),flush=True)
    print("[TALA] OUTPUT:",out_path,flush=True)
    print("[TALA] PREVIEW:",preview_path,flush=True)
    try: raw_path.unlink()
    except OSError: pass
    torch.cuda.empty_cache()

main_scene()
