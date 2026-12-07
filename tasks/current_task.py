"""Build a high-detail rigged 3D character from the portrait on a remote Google Colab T4 runtime."""
import base64
import json
import os
import pathlib
import re
import subprocess
import sys
import time
import zipfile
import requests

ROOT = pathlib.Path("/content/character3d")
ROOT.mkdir(parents=True, exist_ok=True)
OUT = ROOT / "exports"
OUT.mkdir(exist_ok=True)
SOURCE = ROOT / "portrait.jpg"
SOURCE_B64_URL = (
    "https://raw.githubusercontent.com/h776117073-eng/AI-Creative-Studio/main/"
    "assets/character_portrait_input_jpg.b64"
)


def run(cmd, **kw):
    print("+", cmd if isinstance(cmd, str) else " ".join(map(str, cmd)), flush=True)
    if kw.pop("show_output", True):
        p = subprocess.run(cmd, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, **kw)
        if p.stdout:
            print(p.stdout[-16000:], flush=True)
        if p.returncode:
            raise subprocess.CalledProcessError(p.returncode, cmd, output=p.stdout)
    else:
        subprocess.run(cmd, check=True, **kw)


def main():
    print("=== 1/6 Download and verify original portrait ===", flush=True)
    r = requests.get(SOURCE_B64_URL, timeout=120)
    r.raise_for_status()
    if r.content[:2] == b"\xff\xd8" or r.content[:4] in (b"RIFF", b"\x89PNG"):
        SOURCE.write_bytes(r.content)
    else:
        b64 = re.sub(r"\s+", "", r.text)
        b64 += "=" * ((4 - len(b64) % 4) % 4)
        SOURCE.write_bytes(base64.b64decode(b64))
    from PIL import Image
    im = Image.open(SOURCE).convert("RGB")
    print("Source:", im.size, SOURCE.stat().st_size, "bytes", flush=True)
    assert im.width >= 512 and im.height >= 512

    print("=== 2/6 Install reconstruction dependencies ===", flush=True)
    run([sys.executable, "-m", "pip", "install", "-q",
         "rembg", "onnxruntime", "trimesh", "pygltflib", "huggingface_hub<1.0"])
    run(["git", "clone", "--depth", "1", "https://github.com/VAST-AI-Research/TripoSR.git", str(ROOT / "TripoSR")])
    triposr_dir = ROOT / "TripoSR"
    run([sys.executable, "-m", "pip", "install", "--upgrade",
         "pip", "setuptools", "wheel", "scikit-build-core>=0.9", "pybind11>=2.12"])
    run([sys.executable, "-m", "pip", "install", "--prefer-binary",
         "ninja", "cmake", "omegaconf>=2.3.0", "einops>=0.7.0",
         "transformers>=4.48.0", "trimesh>=4.0.5", "imageio[ffmpeg]",
         "xatlas", "moderngl", "pyrender", "PyMCubes"])
    run([sys.executable, "-m", "pip", "install", "--no-build-isolation",
         "git+https://github.com/tatsy/torchmcubes.git"])
    sys.path.insert(0, str(triposr_dir))
    import torch
    if not torch.cuda.is_available():
        raise RuntimeError("Colab GPU unavailable. Expected T4 accelerator.")
    print("GPU:", torch.cuda.get_device_name(0), flush=True)

    print("=== 3/6 Reconstruct 3D mesh using TripoSR ===", flush=True)
    from tsr.system import TSR
    from tsr.utils import resize_foreground
    try:
        from rembg import remove
        from io import BytesIO
        im = Image.open(BytesIO(remove(SOURCE.read_bytes()))).convert("RGBA")
        bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
        bg.alpha_composite(im)
        im = bg.convert("RGB")
        print("Background removal complete.", flush=True)
    except Exception as e:
        print("Background removal skipped:", repr(e)[:300], flush=True)

    im = resize_foreground(im, 0.85)
    model = TSR.from_pretrained("stabilityai/TripoSR", config_name="config.yaml", weight_name="model.ckpt")
    model.renderer.set_chunk_size(8192)
    with torch.inference_mode():
        scene_codes = model([im], device="cuda")

    mesh = None
    for res in (320, 256):
        try:
            print(f"Extracting mesh at resolution={res}...", flush=True)
            meshes = model.extract_mesh(scene_codes, resolution=res, has_vertex_color=True)
            mesh = meshes[0]
            break
        except Exception as e:
            print(f"Resolution {res} failed ({repr(e)[:200]}), falling back...", flush=True)
            torch.cuda.empty_cache()
    if mesh is None:
        raise RuntimeError("Failed to extract 3D mesh at any resolution.")

    import trimesh
    if not isinstance(mesh, trimesh.Trimesh):
        mesh = trimesh.Trimesh(vertices=mesh.vertices, faces=mesh.faces, process=False)
    if len(mesh.vertices) < 100 or len(mesh.faces) < 100:
        raise RuntimeError("Reconstruction returned an unexpectedly small mesh.")
    for ext in ("obj", "ply", "glb", "stl"):
        mesh.export(OUT / f"character.{ext}")
    print("Mesh:", len(mesh.vertices), "vertices;", len(mesh.faces), "faces", flush=True)

    extra_files = []
    try:
        from tsr.bake_texture import bake_texture
        meshes_uv = model.extract_mesh(scene_codes, resolution=256, has_vertex_color=False)
        bake_res = bake_texture(meshes_uv[0], model, scene_codes[0], texture_resolution=2048)
        tex_img = Image.fromarray((bake_res["colors"] * 255).astype("uint8")).transpose(Image.FLIP_TOP_BOTTOM)
        tex_path = OUT / "character_texture.png"
        tex_img.save(tex_path)
        extra_files.append("character_texture.png")
        print("Baked 2048x2048 UV texture successfully.", flush=True)
    except Exception as e:
        print("UV texture bake skipped (vertex colors preserved):", repr(e)[:240], flush=True)

    print("=== 4/6 Create starter skeleton and Blender exports ===", flush=True)
    run(["apt-get", "update", "-qq"])
    run(["apt-get", "install", "-y", "-qq", "blender"])
    blender_py = ROOT / "rig.py"
    blender_py.write_text('''
import bpy, math
from mathutils import Vector
from pathlib import Path

out = Path("/content/character3d/exports")
bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete(use_global=False)
bpy.ops.import_scene.gltf(filepath=str(out / "character.glb"))
meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
if not meshes:
    raise RuntimeError("No mesh in GLB")
bpy.ops.object.select_all(action="DESELECT")
for o in meshes:
    o.select_set(True)
bpy.context.view_layer.objects.active = meshes[0]
if len(meshes) > 1:
    bpy.ops.object.join()
body = bpy.context.object
body.name = "Character_Mesh"
bpy.ops.object.transform_apply(location=False, rotation=True, scale=True)
bb = [body.matrix_world @ Vector(c) for c in body.bound_box]
lo = Vector((min(v.x for v in bb), min(v.y for v in bb), min(v.z for v in bb)))
hi = Vector((max(v.x for v in bb), max(v.y for v in bb), max(v.z for v in bb)))
h = max(hi.z - lo.z, 1e-4)
w = max(hi.x - lo.x, h * 0.2)
cx = (lo.x + hi.x) / 2
cy = (lo.y + hi.y) / 2
def z(t):
    return lo.z + h * t

bpy.ops.object.armature_add(enter_editmode=True, location=(0, 0, 0))
rig = bpy.context.object
rig.name = "Character_Rig"
arm = rig.data
arm.name = "Character_Armature"
for b in list(arm.edit_bones):
    arm.edit_bones.remove(b)

def bone(n, a, b, p=None):
    x = arm.edit_bones.new(n)
    x.head = a
    x.tail = b
    if p:
        x.parent = arm.edit_bones[p]
    return x

bone("root", (cx, cy, z(0.02)), (cx, cy, z(0.10)))
bone("pelvis", (cx, cy, z(0.42)), (cx, cy, z(0.50)), "root")
bone("spine", (cx, cy, z(0.50)), (cx, cy, z(0.68)), "pelvis")
bone("chest", (cx, cy, z(0.68)), (cx, cy, z(0.77)), "spine")
bone("neck", (cx, cy, z(0.77)), (cx, cy, z(0.86)), "chest")
bone("head", (cx, cy, z(0.86)), (cx, cy, z(0.98)), "neck")
for side, sgn in [("L", 1), ("R", -1)]:
    sx, ex, hx = cx + sgn * w * 0.22, cx + sgn * w * 0.40, cx + sgn * w * 0.48
    bone("upper_arm." + side, (sx, cy, z(0.75)), (ex, cy, z(0.61)), "chest")
    bone("forearm." + side, (ex, cy, z(0.61)), (hx, cy, z(0.48)), "upper_arm." + side)
    bone("hand." + side, (hx, cy, z(0.48)), (hx + sgn * w * 0.04, cy, z(0.45)), "forearm." + side)
    hip, knee = cx + sgn * w * 0.10, cx + sgn * w * 0.11
    bone("thigh." + side, (hip, cy, z(0.43)), (knee, cy, z(0.24)), "pelvis")
    bone("shin." + side, (knee, cy, z(0.24)), (hip, cy, z(0.06)), "thigh." + side)
    bone("foot." + side, (hip, cy, z(0.06)), (hip + sgn * w * 0.08, cy, z(0.025)), "shin." + side)

bpy.ops.object.mode_set(mode="OBJECT")
bpy.ops.object.select_all(action="DESELECT")
body.select_set(True)
rig.select_set(True)
bpy.context.view_layer.objects.active = rig
try:
    bpy.ops.object.parent_set(type="ARMATURE_AUTO")
except Exception as e:
    print("Auto weights warning:", e)
bpy.ops.object.select_all(action="DESELECT")
for o in bpy.context.scene.objects:
    if o.type in {"MESH", "ARMATURE"}:
        o.select_set(True)
bpy.context.view_layer.objects.active = rig
bpy.ops.wm.save_as_mainfile(filepath=str(out / "character_rigged.blend"))
bpy.ops.export_scene.fbx(filepath=str(out / "character_rigged.fbx"), use_selection=True, add_leaf_bones=False)
bpy.ops.export_scene.gltf(filepath=str(out / "character_rigged.glb"), export_format="GLB", use_selection=True)
print("RIG_EXPORTS_OK")
''', encoding="utf-8")
    run(["blender", "-b", "--python", str(blender_py)], timeout=900)

    print("=== 5/6 Package and verify deliverables ===", flush=True)
    names = [
        "character.glb", "character.obj", "character.ply", "character.stl",
        "character_rigged.glb", "character_rigged.fbx", "character_rigged.blend",
    ] + extra_files
    for n in names:
        p = OUT / n
        if not p.is_file() or p.stat().st_size < 100:
            raise RuntimeError(f"Missing/empty export: {n}")
    archive = OUT / "character3d_deliverables.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
        for n in names:
            z.write(OUT / n, arcname=n)
        z.write(SOURCE, arcname="portrait_source.jpg")
    manifest = {
        "source": str(SOURCE),
        "source_dimensions": list(im.size),
        "gpu": torch.cuda.get_device_name(0),
        "vertices": len(mesh.vertices),
        "faces": len(mesh.faces),
        "files": {p.name: p.stat().st_size for p in OUT.iterdir() if p.is_file()},
    }
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=2))
    print(json.dumps(manifest, indent=2), flush=True)

    print("=== 6/6 Publish exports to GitHub Release ===", flush=True)
    token = os.environ.get("GH_TOKEN", "").strip()
    if not token:
        raise RuntimeError("GH_TOKEN not forwarded; cannot publish result files.")
    repo = "h776117073-eng/AI-Creative-Studio"
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    tag = "character-3d-" + time.strftime("%Y%m%d-%H%M%S", time.gmtime())
    rr = requests.post(
        f"https://api.github.com/repos/{repo}/releases",
        headers=headers,
        json={
            "tag_name": tag,
            "name": "Character 3D exports",
            "body": "Generated on Google Colab from the character portrait. Includes multi-format mesh and rigged character exports.",
            "draft": False,
            "prerelease": False,
        },
        timeout=60,
    )
    rr.raise_for_status()
    release = rr.json()
    for n in names + ["character3d_deliverables.zip", "manifest.json"]:
        p = OUT / n
        up = requests.post(
            release["upload_url"].split("{")[0] + "?name=" + p.name,
            headers={**headers, "Content-Type": "application/octet-stream"},
            data=p.read_bytes(),
            timeout=300,
        )
        up.raise_for_status()
        print("Published:", p.name, p.stat().st_size, "bytes", flush=True)
    print("RELEASE_URL:", release["html_url"], flush=True)
    print("=== ALL 3D EXPORTS COMPLETED AND PUBLISHED ===", flush=True)


if __name__ == "__main__":
    main()
