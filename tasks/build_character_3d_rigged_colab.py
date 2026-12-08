#!/usr/bin/env python3
"""Autonomous Colab GPU pipeline: A-Pose Character -> Textured 3D Mesh -> Rigged GLB/FBX -> GitHub."""
from __future__ import annotations

import gc
import json
import os
import pathlib
import shutil
import subprocess
import sys
import time
from collections import deque
from datetime import datetime, timezone

import numpy as np
import requests

GH_REPO = "h776117073-eng/AI-Creative-Studio"
INPUT_IMAGE_REPO_PATH = "assets/tala_front_apose.jpg"
BLENDER_QA_REPO_PATH = "tasks/char3d_blender_qa.py"
TARGET_REL_DIR = "outputs/character_3d_rigged"

WORK = pathlib.Path("/content/char_3d_work")
OUT_ROOT = WORK / TARGET_REL_DIR
DIR_INPUT = OUT_ROOT / "input"
DIR_RAW = OUT_ROOT / "raw_mesh"
DIR_RIGGED = OUT_ROOT / "rigged"
DIR_PREVIEWS = OUT_ROOT / "previews"
BLENDER_ROOT = WORK / "blender-4.2.0-linux-x64"
BLENDER = BLENDER_ROOT / "blender"


def log(msg: str) -> None:
    ts = datetime.now(timezone.utc).strftime("%H:%M:%S")
    print(f"[char-3d {ts}] {msg}", flush=True)


def run(cmd, cwd=None, env=None, timeout=1800):
    log("$ " + " ".join(map(str, cmd)))
    res = subprocess.run(
        cmd,
        cwd=str(cwd) if cwd else None,
        env=env,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    if res.returncode != 0:
        if res.stdout:
            print("=== STDOUT ===\n" + res.stdout[-2500:], flush=True)
        if res.stderr:
            print("=== STDERR ===\n" + res.stderr[-2500:], file=sys.stderr, flush=True)
        raise RuntimeError(f"Command failed ({res.returncode}): {' '.join(map(str, cmd))}\n{res.stderr[-1200:]}")
    return res


def gh_download(repo_path: str, dest: pathlib.Path) -> pathlib.Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    token = os.environ.get("GH_TOKEN", "").strip()
    headers = {"Accept": "application/vnd.github.raw+json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    url = f"https://api.github.com/repos/{GH_REPO}/contents/{repo_path}"
    r = requests.get(url, headers=headers, timeout=60)
    if r.status_code != 200:
        r = requests.get(f"https://raw.githubusercontent.com/{GH_REPO}/main/{repo_path}", timeout=60)
    r.raise_for_status()
    dest.write_bytes(r.content)
    return dest


def check_environment() -> dict:
    import torch
    gpu_info = subprocess.run(["nvidia-smi"], capture_output=True, text=True)
    log("=== Environment Check ===")
    print(gpu_info.stdout or gpu_info.stderr, flush=True)
    disk = shutil.disk_usage("/content")
    free_gb = round(disk.free / (1024**3), 2)
    cuda_ok = torch.cuda.is_available()
    gpu_name = torch.cuda.get_device_name(0) if cuda_ok else "CPU-ONLY"
    vram_gb = round(torch.cuda.get_device_properties(0).total_memory / (1024**3), 2) if cuda_ok else 0.0
    env_summary = {
        "python": sys.version.split()[0],
        "torch": torch.__version__,
        "cuda_available": cuda_ok,
        "gpu_name": gpu_name,
        "vram_gb": vram_gb,
        "disk_free_gb": free_gb,
    }
    log(f"Env summary: {json.dumps(env_summary)}")
    if not cuda_ok:
        raise RuntimeError("CUDA GPU is required for 3D reconstruction.")
    return env_summary


def prepare_input() -> tuple[pathlib.Path, pathlib.Path]:
    raw_jpg = gh_download(INPUT_IMAGE_REPO_PATH, DIR_INPUT / "character_apose.jpg")
    from PIL import Image
    im = Image.open(raw_jpg).convert("RGBA")
    arr = np.array(im)
    h, w, _ = arr.shape
    is_bg = (arr[:, :, 0] >= 242) & (arr[:, :, 1] >= 242) & (arr[:, :, 2] >= 242)
    visited = np.zeros((h, w), dtype=bool)
    q = deque()
    for x in range(w):
        if is_bg[0, x]:
            visited[0, x] = True
            q.append((0, x))
        if is_bg[h - 1, x]:
            visited[h - 1, x] = True
            q.append((h - 1, x))
    for y in range(h):
        if is_bg[y, 0] and not visited[y, 0]:
            visited[y, 0] = True
            q.append((y, 0))
        if is_bg[y, w - 1] and not visited[y, w - 1]:
            visited[y, w - 1] = True
            q.append((y, w - 1))
    while q:
        cy, cx = q.popleft()
        for dy, dx in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            ny, nx = cy + dy, cx + dx
            if 0 <= ny < h and 0 <= nx < w and not visited[ny, nx] and is_bg[ny, nx]:
                visited[ny, nx] = True
                q.append((ny, nx))
    arr[visited, 3] = 0
    rgba_png = DIR_INPUT / "character_apose_rgba.png"
    Image.fromarray(arr, "RGBA").save(rgba_png, "PNG")
    log(f"Input ready: {raw_jpg.name} ({im.size[0]}x{im.size[1]}), removed {int(visited.sum())} bg px -> {rgba_png.name}")
    return raw_jpg, rgba_png


def install_blender() -> pathlib.Path:
    if BLENDER.exists():
        return BLENDER
    WORK.mkdir(parents=True, exist_ok=True)
    archive = WORK / "blender-4.2.0-linux-x64.tar.xz"
    url = "https://download.blender.org/release/Blender4.2/blender-4.2.0-linux-x64.tar.xz"
    log("Downloading Blender 4.2.0 Linux x64...")
    with requests.get(url, stream=True, timeout=(30, 300)) as resp:
        resp.raise_for_status()
        with archive.open("wb") as f:
            for chunk in resp.iter_content(1024 * 1024):
                if chunk:
                    f.write(chunk)
    run(["tar", "-xf", str(archive), "-C", str(WORK)])
    archive.unlink(missing_ok=True)
    if not BLENDER.exists():
        cands = list(WORK.glob("blender-4.2*-linux-x64/blender"))
        if not cands:
            raise RuntimeError("Blender binary not found after extraction.")
        return cands[0]
    return BLENDER


def try_hunyuan3d(rgba_png: pathlib.Path):
    import torch
    hy_dir = WORK / "Hunyuan3D-2"
    try:
        log("Attempting primary Image-to-3D model: Tencent Hunyuan3D-2mini...")
        if not hy_dir.exists():
            run(["git", "clone", "--depth", "1", "https://github.com/Tencent/Hunyuan3D-2.git", str(hy_dir)], timeout=300)
        run([sys.executable, "-m", "pip", "install", "-r", str(hy_dir / "requirements.txt")], timeout=600)
        run([sys.executable, "-m", "pip", "install", "-e", str(hy_dir)], timeout=300)
        rast_dir = hy_dir / "hy3dgen" / "texgen" / "custom_rasterizer"
        if rast_dir.exists():
            run([sys.executable, "setup.py", "install"], cwd=rast_dir, timeout=600)
        sys.path.insert(0, str(hy_dir))
        from hy3dgen.shapegen import Hunyuan3DDiTFlowMatchingPipeline
        from hy3dgen.texgen import Hunyuan3DPaintPipeline
        from PIL import Image
        img = Image.open(rgba_png).convert("RGBA")
        shape_pipe = Hunyuan3DDiTFlowMatchingPipeline.from_pretrained(
            "tencent/Hunyuan3D-2mini",
            subfolder="hunyuan3d-dit-v2-mini",
            use_safetensors=True,
        )
        mesh = shape_pipe(image=img, num_inference_steps=30, octree_resolution=256)[0]
        del shape_pipe
        gc.collect()
        torch.cuda.empty_cache()
        paint_pipe = Hunyuan3DPaintPipeline.from_pretrained("tencent/Hunyuan3D-2")
        textured_mesh = paint_pipe(mesh, image=img)
        del paint_pipe
        gc.collect()
        torch.cuda.empty_cache()
        DIR_RAW.mkdir(parents=True, exist_ok=True)
        out_glb = DIR_RAW / "character_raw_hunyuan.glb"
        textured_mesh.export(str(out_glb))
        log(f"Hunyuan3D-2 succeeded: {out_glb}")
        return out_glb, None, "tencent/Hunyuan3D-2mini + hunyuan3d-paint"
    except Exception as exc:
        log(f"Hunyuan3D-2 unavailable on T4 ({type(exc).__name__}: {exc}). Falling back to TripoSR...")
        gc.collect()
        try:
            torch.cuda.empty_cache()
        exceptException:
            pass
        return None


def run_triposr(rgba_png: pathlib.Path):
    triposr = WORK / "TripoSR"
    if not triposr.exists():
        run(["git", "clone", "--depth", "1", "https://github.com/VAST-AI-Research/TripoSR.git", str(triposr)], timeout=300)
    bake_py = triposr / "tsr" / "bake_texture.py"
    bake_src = bake_py.read_text(encoding="utf-8")
    bake_src = bake_src.replace(
        "moderngl.create_context(standalone=True)",
        "moderngl.create_context(standalone=True, backend='egl')",
    )
    bake_src = bake_src.replace(
        "positions = torch.tensor(positions_texture.reshape(-1, 4)[:, :-1])",
        "positions = torch.as_tensor(positions_texture.reshape(-1, 4)[:, :-1], device=scene_code.device, dtype=scene_code.dtype)",
    )
    bake_src = bake_src.replace(
        'queried_grid["color"].numpy()',
        'queried_grid["color"].detach().float().cpu().numpy()',
    )
    bake_py.write_text(bake_src, encoding="utf-8")
    os.environ.setdefault("EGL_PLATFORM", "surfaceless")

    run([sys.executable, "-m", "pip", "install", "--upgrade", "setuptools"])
    reqs = (triposr / "requirements.txt").read_text(encoding="utf-8").splitlines()
    reqs = [
        ln for ln in reqs
        if not ln.strip().startswith(("git+https://github.com/tatsy/torchmcubes", "Pillow==", "xatlas=="))
        and ln.strip() not in {"rembg", "gradio"}
    ]
    run([sys.executable, "-m", "pip", "install", "Pillow>=11.0,<13", "xatlas>=0.0.11"])
    req_file = WORK / "triposr_req.txt"
    req_file.write_text("\n".join(reqs) + "\n", encoding="utf-8")
    run([sys.executable, "-m", "pip", "install", "-r", str(req_file)], timeout=600)
    run([sys.executable, "-m", "pip", "install", "--upgrade", "rembg[cpu]>=2.0.87", "Pillow>=11.0,<13.0"])
    run([sys.executable, "-m", "pip", "install", "cmake>=3.24", "ninja", "scikit-build-core>=1.0", "pybind11>=2.10"])
    run([sys.executable, "-m", "pip", "install", "--no-build-isolation", "git+https://github.com/tatsy/torchmcubes.git"], timeout=600)

    out_dir = WORK / "triposr_out"
    out_dir.mkdir(parents=True, exist_ok=True)
    run([
        sys.executable, str(triposr / "run.py"), str(rgba_png),
        "--output-dir", str(out_dir), "--device", "cuda:0",
        "--no-remove-bg",
        "--chunk-size", "4096", "--mc-resolution", "256",
        "--model-save-format", "obj", "--bake-texture",
        "--texture-resolution", "1024",
    ], cwd=triposr, timeout=900)
    DIR_RAW.mkdir(parents=True, exist_ok=True)
    for d in (out_dir / "0", out_dir):
        mesh = d / "mesh.obj"
        tex = d / "texture.png"
        if mesh.is_file() and tex.is_file():
            dst_obj = DIR_RAW / "character_raw.obj"
            dst_tex = DIR_RAW / "texture.png"
            shutil.copy2(mesh, dst_obj)
            shutil.copy2(tex, dst_tex)
            return dst_obj, dst_tex, "stabilityai/TripoSR (mc_resolution=256, baked 1024px texture)"
    raise RuntimeError("TripoSR did not produce mesh.obj and texture.png.")


def validate_and_export_raw_glb(mesh_path: pathlib.Path, tex_path: pathlib.Path | None, blender: pathlib.Path, qa_script: pathlib.Path):
    import trimesh
    loaded = trimesh.load(str(mesh_path), force="mesh")
    verts = np.asarray(loaded.vertices)
    faces = np.asarray(loaded.faces)
    if len(verts) == 0 or len(faces) == 0:
        raise RuntimeError("Generated mesh is empty.")
    if not np.isfinite(verts).all():
        raise RuntimeError("Generated mesh contains NaN or Inf coordinates.")
    raw_stats = {
        "vertices": int(len(verts)),
        "faces": int(len(faces)),
        "bounds_min": [round(float(x), 4) for x in verts.min(axis=0)],
        "bounds_max": [round(float(x), 4) for x in verts.max(axis=0)],
        "watertight": bool(loaded.is_watertight),
    }
    log(f"Raw mesh verified: {raw_stats}")
    unrigged_glb = DIR_RAW / "character_unrigged.glb"
    if mesh_path.suffix.lower() == ".glb" and tex_path is None:
        shutil.copy2(mesh_path, unrigged_glb)
        return unrigged_glb, raw_stats
    run([str(blender), "--background", "--python", str(qa_script), "--", "raw_glb", str(mesh_path), str(tex_path), str(unrigged_glb)])
    return unrigged_glb, raw_stats


def rig_character(unrigged_glb: pathlib.Path, blender: pathlib.Path):
    DIR_RIGGED.mkdir(parents=True, exist_ok=True)
    rigged_fbx = DIR_RIGGED / "character_rigged.fbx"
    log("Installing Motius auto-rigging engine...")
    motius_dir = WORK / "Motius"
    if not motius_dir.exists():
        run(["git", "clone", "--depth", "1", "https://github.com/ZeyuLing/Motius.git", str(motius_dir)], timeout=180)
    run([sys.executable, "-m", "pip", "install", "--no-deps", "-e", str(motius_dir)])
    run([
        sys.executable, "-m", "pip", "install",
        "numpy>=2.1,<3", "scipy>=1.14", "trimesh>=4", "omegaconf>=2.3",
        "pydantic>=2", "PyYAML>=6", "imageo>=2.31", "mmengine>=0.7",
        "huggingface_hub>=0.20,<1.0", "requests>=2.31", "Pillow>=10",
    ])
    sys.path.insert(0, str(motius_dir))
    from motius.motion import auto_rig_character
    log("Running A-Pose auto-rigging (Armature + Capsule Skin Weights)...")
    result = auto_rig_character(
        str(unrigged_glb),
        str(rigged_fbx),
        method="template",
        blender_executable=str(blender),
        up_axis="auto",
        top_k=4,
        weight_falloff=1.75,
        side_penalty=0.025,
        weight_method="capsules",
    )
    meta = {
        "armature_name": str(result.armature_name),
        "mesh_names": list(result.mesh_names),
        "joint_names": list(result.joint_names),
        "warnings": [str(x) for x in (result.warnings or [])],
    }
    if not rigged_fbx.is_file() or rigged_fbx.stat().st_size < 1000:
        raise RuntimeError("Auto-rigging failed to produce a valid FBX.")
    return rigged_fbx, meta, "Motius SMPL22 Template Auto-Rigger (capsules skinning)"

def push_outputs_to_github(summary: dict) -> dict:
    token = os.environ.get("GH_TOKEN", "").strip()
    if not token:
        raise RuntimeError("GH_TOKEN is missing; cannot push outputs to GitHub.")
    readme = OUT_ROOT / "README.md"
    readme.write_text(
        "# 3D Rigged Character Output (`character_3d_rigged`)\n\n"
        f"- **Generated UTC:** {summary['generated_utc']}\n"
        f"- **GPU:** {summary['env']['gpu_name']} ({summary['env']['vram_gb']} GB VRAM)\n"
        f"- **Image-to-3D Model:** {summary['image_to_3d_model']}\n"
        f"- **Auto-Rigging Model:** {summary['rigging_model']}\n"
        f"- **Vertices / Bones:** {summary['qa']['vertex_count']} vertices, {summary['qa']['bone_count']} bones\n"
        f"- **Skin Weight Coverage:** {summary['qa']['weighted_vertex_ratio']*100:.1f}%\n"
        f"- **Deformation Smoke Test:** {summary['qa']['deformation_smoke_test']} (delta={summary['qa']['arm_deformation_delta']})\n\n"
        "## Directory Structure\n"
        "- `input/` — Original A-Pose image & clean RGBA cutout\n"
        "- `raw_mesh/` — Unrigged 3D mesh (`.obj`, `.glb`) and albedo texture (`texture.png`)\n"
        "- `rigged/` — Rigged character (`.glb`, `.fbx`, `.blend`) and `rig_qa_report.json`\n"
        "- `previews/` — Front, side, back, and wireframe rig preview renders\n",
        encoding="utf-8",
    )
    repo_dir = WORK / "repo_push"
    if repo_dir.exists():
        shutil.rmtree(repo_dir)
    remote_url = f"https://x-access-token:{token}@github.com/{GH_REPO}.git"
    run(["git", "clone", "--depth", "1", "--branch", "main", remote_url, str(repo_dir)], timeout=300)
    dest = repo_dir / TARGET_REL_DIR
    dest.mkdir(parents=True, exist_ok=True)
    pushed_files = []
    skipped_large = []
    for src in sorted(OUT_ROOT.rglob("*")):
        if not src.is_file():
            continue
        rel = src.relative_to(OUT_ROOT)
        size_mb = src.stat().st_size / (1024 * 1024)
        if size_mb > 95.0:
            skipped_large.append({"path": f"{TARGET_REL_DIR}/{rel}", "size_mb": round(size_mb, 2)})
            log(f"Skipping >95MB file: {rel} ({size_mb:.1f} MB)")
            continue
        dst = dest / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        pushed_files.append({"path": f"{TARGET_REL_DIR}/{rel}", "size_bytes": src.stat().st_size})
    run(["git", "config", "user.name", "AI-Creative-Studio-Bot"], cwd=repo_dir)
    run(["git", "config", "user.email", "h776117073@gmail.com"], cwd=repo_dir)
    run(["git", "add", TARGET_REL_DIR], cwd=repo_dir)
    status = subprocess.run(["git", "status", "--porcelain"], cwd=repo_dir, capture_output=True, text=True)
    if status.stdout.strip():
        run(["git", "commit", "-m", "feat(3d): add rigged A-pose character (.glb, .fbx, raw_mesh, previews)"], cwd=repo_dir)
        for attempt in range(1, 4):
            try:
                run(["git", "push", "origin", "main"], cwd=repo_dir, timeout=300)
                break
            except Exception as push_exc:
                log(f"Git push attempt {attempt} failed, pulling --rebase: {push_exc}")
                run(["git", "pull", "--rebase", "origin", "main"], cwd=repo_dir, timeout=120)
                if attempt == 3:
                    raise
    commit_sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo_dir, capture_output=True, text=True).stdout.strip()
    return {"commit_sha": commit_sha, "pushed_files": pushed_files, "skipped_large": skipped_large}


def main() -> None:
    t0 = time.time()
    WORK.mkdir(parents=True, exist_ok=True)
    OUT_ROOT.mkdir(parents=True, exist_ok=True)
    DIR_PREVIEWS.mkdir(parents=True, exist_ok=True)
    env_summary = check_environment()
    _, rgba_png = prepare_input()
    qa_script = gh_download(BLENDER_QA_REPO_PATH, WORK / "char3d_blender_qa.py")
    blender = install_blender()
    hy_res = try_hunyuan3d(rgba_png)
    if hy_res is not None:
        raw_mesh, raw_tex, img23d_model = hy_res
    else:
        raw_mesh, raw_tex, img23d_model = run_triposr(rgba_png)
    unrigged_glb, raw_stats = validate_and_export_raw_glb(raw_mesh, raw_tex, blender, qa_script)
    rigged_fbx, rig_meta, rig_model = rig_character(unrigged_glb, blender)
    out_glb = DIR_RIGGED / "character_rigged.glb"
    out_blend = DIR_RIGGED / "character_rigged.blend"
    qa_json = DIR_RIGGED / "rig_qa_report.json"
    tex_arg = str(raw_tex) if raw_tex and raw_tex.is_file() else "NONE"
    run([
        str(blender), "--background", "--python", str(qa_script), "--", "qa_rig",
        str(rigged_fbx), tex_arg, str(out_glb), str(out_blend), str(DIR_PREVIEWS), str(qa_json),
    ], timeout=600)
    qa = json.loads(qa_json.read_text(encoding="utf-8"))
    summary = {
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "elapsed_seconds": round(time.time() - t0, 2),
        "env": env_summary,
        "image_to_3d_model": img23d_model,
        "rigging_model": rig_model,
        "raw_mesh_stats": raw_stats,
        "rig_meta": rig_meta,
        "qa": qa,
    }
    push_info = push_outputs_to_github(summary)
    summary["github_push"] = push_info
    log("PIPELINE_COMPLETE_JSON=" + json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    main()
