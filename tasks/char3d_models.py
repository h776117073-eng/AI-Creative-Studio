import gc
import os
import pathlib
import shutil
import subprocess
import sys
from datetime import datetime, timezone

os.environ["HF_HUB_DISABLE_IMPLICIT_TOKEN"] = "1"


def log(msg: str) -> None:
    ts = datetime.now(timezone.utc).strftime("%H:%M:%S")
    print(f"[char-3d {ts}] {msg}", flush=True)


def run(cmd, cwd=None, env=None, timeout=1800):
    log("$ " + " ".join(map(str, cmd)))
    res = subprocess.run(
        cmd, cwd=str(cwd) if cwd else None, env=env,
        capture_output=True, text=True, timeout=timeout,
    )
    if res.returncode != 0:
        if res.stdout:
            print("=== STDOUT ===\n" + res.stdout[-2500:], flush=True)
        if res.stderr:
            print("=== STDERR ===\n" + res.stderr[-2500:], file=sys.stderr, flush=True)
        raise RuntimeError(f"Command failed ({res.returncode}): {' '.join(map(str, cmd))}\n{res.stderr[-1200:]}")
    return res


def try_hunyuan3d(work: pathlib.Path, dir_raw: pathlib.Path, rgba_png: pathlib.Path):
    # Skip Hunyuan3D-2 on 15GB T4 / 12.7GB system RAM to avoid kernel OOM; use TripoSR directly
    import torch
    vram_gb = torch.cuda.get_device_properties(0).total_memory / (1024**3)
    if vram_gb < 20.0:
        log(f"VRAM is {vram_gb:.1f} GB (<20 GB); using fast T4-optimized stabilityai/TripoSR directly.")
        return None
    return None


def run_triposr(work: pathlib.Path, dir_raw: pathlib.Path, rgba_png: pathlib.Path):
    triposr = work / "TripoSR"
    if not triposr.exists():
        run(["git", "clone", "--depth", "1", "https://github.com/VAST-AI-Research/TripoSR.git", str(triposr)], timeout=300)
    bake_py = triposr / "tsr" / "bake_texture.py"
    bake_src = bake_py.read_text(encoding="utf-8")
    bake_src = bake_src.replace("moderngl.create_context(standalone=True)", "moderngl.create_context(standalone=True, backend='egl')")
    bake_src = bake_src.replace(
        "positions = torch.tensor(positions_texture.reshape(-1, 4)[:, :-1])",
        "positions = torch.as_tensor(positions_texture.reshape(-1, 4)[:, :-1], device=scene_code.device, dtype=scene_code.dtype)",
    )
    bake_src = bake_src.replace('queried_grid["color"].numpy()', 'queried_grid["color"].detach().float().cpu().numpy()')
    bake_py.write_text(bake_src, encoding="utf-8")
    os.environ.setdefault("EGL_PLATFORM", "surfaceless")

    run([sys.executable, "-m", "pip", "install", "--no-cache-dir", "--upgrade", "setuptools"])
    reqs = (triposr / "requirements.txt").read_text(encoding="utf-8").splitlines()
    reqs = [
        ln for ln in reqs
        if not ln.strip().startswith(("git+https://github.com/tatsy/torchmcubes", "Pillow==", "xatlas==", "trimesh=="))
        and ln.strip() not in {"rembg", "gradio"}
    ]
    run([sys.executable, "-m", "pip", "install", "--no-cache-dir", "Pillow>=11.0,<13", "xatlas>=0.0.11", "trimesh>=4.5"])
    req_file = work / "triposr_req.txt"
    req_file.write_text("\n".join(reqs) + "\n", encoding="utf-8")
    run([sys.executable, "-m", "pip", "install", "--no-cache-dir", "-r", str(req_file)], timeout=600)
    run([sys.executable, "-m", "pip", "install", "--no-cache-dir", "--upgrade", "rembg[cpu]>=2.0.87", "Pillow>=11.0,<13.0"])
    run([sys.executable, "-m", "pip", "install", "--no-cache-dir", "cmake>=3.24", "ninja", "scikit-build-core>=1.0", "pybind11>=2.10"])
    run([sys.executable, "-m", "pip", "install", "--no-cache-dir", "--no-build-isolation", "git+https://github.com/tatsy/torchmcubes.git"], timeout=600)

    out_dir = work / "triposr_out"
    (out_dir / "0").mkdir(parents=True, exist_ok=True)
    run([
        sys.executable, str(triposr / "run.py"), str(rgba_png),
        "--output-dir", str(out_dir), "--device", "cuda:0",
        "--no-remove-bg", "--chunk-size", "4096", "--mc-resolution", "256",
        "--model-save-format", "obj", "--bake-texture", "--texture-resolution", "1024",
    ], cwd=triposr, timeout=900)
    dir_raw.mkdir(parents=True, exist_ok=True)
    for d in (out_dir / "0", out_dir):
        mesh, tex = d / "mesh.obj", d / "texture.png"
        if mesh.is_file() and tex.is_file():
            dst_obj, dst_tex = dir_raw / "character_raw.obj", dir_raw / "texture.png"
            shutil.copy2(mesh, dst_obj)
            shutil.copy2(tex, dst_tex)
            return dst_obj, dst_tex, "stabilityai/TripoSR (mc_resolution=256, baked 1024px texture)"
    raise RuntimeError("TripoSR did not produce mesh.obj and texture.png.")


def rig_character(work: pathlib.Path, dir_rigged: pathlib.Path, unrigged_glb: pathlib.Path, blender: pathlib.Path):
    dir_rigged.mkdir(parents=True, exist_ok=True)
    rigged_fbx = dir_rigged / "character_rigged.fbx"
    log("Installing Motius auto-rigging engine...")
    motius_dir = work / "Motius"
    if not motius_dir.exists():
        run(["git", "clone", "--depth", "1", "https://github.com/ZeyuLing/Motius.git", str(motius_dir)], timeout=180)
    run([sys.executable, "-m", "pip", "install", "--no-cache-dir", "--no-deps", "-e", str(motius_dir)])
    run([
        sys.executable, "-m", "pip", "install", "--no-cache-dir",
        "numpy>=2.1,<3", "scipy>=1.14", "trimesh>=4.5", "omegaconf>=2.3",
        "pydantic>=2", "PyYAML>=6", "imageio>=2.31", "mmengine>=0.7",
        "huggingface_hub>=0.20,<1.0", "requests>=2.31", "Pillow>=10",
    ])
    sys.path.insert(0, str(motius_dir))
    from motius.motion import auto_rig_character
    log("Running A-Pose auto-rigging (Armature + Capsule Skin Weights)...")
    result = auto_rig_character(
        str(unrigged_glb), str(rigged_fbx), method="template",
        blender_executable=str(blender), up_axis="auto", top_k=4,
        weight_falloff=1.75, side_penalty=0.025, weight_method="capsules",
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
