import gc
import os
import pathlib
import shutil
import subprocess
import sys
from datetime import datetime, timezone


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
    import torch
    hy_dir = work / "Hunyuan3D-2"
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
            "tencent/Hunyuan3D-2mini", subfolder="hunyuan3d-dit-v2-mini", use_safetensors=True,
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
        dir_raw.mkdir(parents=True, exist_ok=True)
        out_glb = dir_raw / "character_raw_hunyuan.glb"
        textured_mesh.export(str(out_glb))
        log(f"Hunyuan3D-2 succeeded: {out_glb}")
        return out_glb, None, "tencent/Hunyuan3D-2mini + hunyuan3d-paint"
    except Exception as exc:
        log(f"Hunyuan3D-2 unavailable on T4 ({type(exc).__name__}: {exc}). Falling back to TripoSR...")
        gc.collect()
        try:
            torch.cuda.empty_cache()
        except Exception:
            pass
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

    run([sys.executable, "-m", "pip", "install", "--upgrade", "setuptools"])
    reqs = (triposr / "requirements.txt").read_text(encoding="utf-8").splitlines()
    reqs = [
        ln for ln in reqs
        if not ln.strip().startswith(("git+https://github.com/tatsy/torchmcubes", "Pillow==", "xatlas=="))
        and ln.strip() not in {"rembg", "gradio"}
    ]
    run([sys.executable, "-m", "pip", "install", "Pillow>=11.0,<13", "xatlas>=0.0.11"])
    req_file = work / "triposr_req.txt"
    req_file.write_text("\n".join(reqs) + "\n", encoding="utf-8")
    run([sys.executable, "-m", "pip", "install", "-r", str(req_file)], timeout=600)
    run([sys.executable, "-m", "pip", "install", "--upgrade", "rembg[cpu]>=2.0.87", "Pillow>=11.0,<13.0"])
    run([sys.executable, "-m", "pip", "install", "cmake>=3.24", "ninja", "scikit-build-core>=1.0", "pybind11>=2.10"])
    run([sys.executable, "-m", "pip", "install", "--no-build-isolation", "git+https://github.com/tatsy/torchmcubes.git"], timeout=600)

    out_dir = work / "triposr_out"
    out_dir.mkdir(parents=True, exist_ok=True)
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
    run([sys.executable, "-m", "pip", "install", "--no-deps", "-e", str(motius_dir)])
    run([
        sys.executable, "-m", "pip", "install",
        "numpy>=2.1,<3", "scipy>=1.14", "trimesh>=4", "omegaconf>=2.3",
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
