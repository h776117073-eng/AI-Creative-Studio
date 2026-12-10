#!/usr/bin/env python3
"""Build one TALA candidate from a neutral separated-limb reference and a separate identity reference."""
import base64
import hashlib
import json
import os
import pathlib
import shutil
import subprocess
import sys
import time
import zipfile
from datetime import datetime, timezone
from urllib.parse import quote

import requests

ROOT = pathlib.Path("/content/AI-Creative-Studio")
WORK = pathlib.Path("/content/tala_character_work")
OUT = ROOT / "outputs" / "tala_character_candidate"
TRIPOSR = WORK / "TripoSR"
BLENDER_ROOT = WORK / "blender-4.2.0-linux-x64"
BLENDER = BLENDER_ROOT / "blender"
GH_REPO = "h776117073-eng/AI-Creative-Studio"
SMPL22 = [
    "Pelvis", "L_Hip", "R_Hip", "Spine1", "L_Knee", "R_Knee",
    "Spine2", "L_Ankle", "R_Ankle", "Spine3", "L_Foot", "R_Foot",
    "Neck", "L_Collar", "R_Collar", "Head", "L_Shoulder",
    "R_Shoulder", "L_Elbow", "R_Elbow", "L_Wrist", "R_Wrist",
]

LOG_FILE = WORK / "tala_build.log"

def log(message: str) -> None:
    line = f"[{datetime.now(timezone.utc).isoformat()}] [character-assets] {message}"
    print(line, flush=True)
    WORK.mkdir(parents=True, exist_ok=True)
    with LOG_FILE.open("a", encoding="utf-8") as stream:
        stream.write(line + "\\n")

def checkpoint(stage: str, **details) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    payload = {"stage": stage, "updated_utc": datetime.now(timezone.utc).isoformat(), **details}
    (OUT / "stage_checkpoint.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    log("CHECKPOINT " + json.dumps(payload, ensure_ascii=False))

def run(command: list[str], *, cwd: pathlib.Path | None = None, env=None) -> None:
    # Retry only clearly transient transport failures. Never retry CUDA OOM,
    # invalid model output, rigging/QA failures, or other deterministic errors.
    transient_markers = (
        "temporary failure in name resolution", "name or service not known",
        "connection reset", "connection aborted", "remote end closed connection",
        "read timed out", "connect timeout", "maxretryerror",
        "failed to establish a new connection", "service unavailable",
        "502 bad gateway", "503 service unavailable", "429 too many requests",
        "unexpected eof", "ssl eof",
    )
    max_attempts = 3
    for attempt in range(1, max_attempts + 1):
        log("$ " + " ".join(map(str, command)) + f" (attempt {attempt}/{max_attempts})")
        proc = subprocess.Popen(
            command, cwd=str(cwd) if cwd else None, env=env,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1
        )
        captured = []
        assert proc.stdout is not None
        for line in proc.stdout:
            print(line, end="", flush=True)
            captured.append(line)
            WORK.mkdir(parents=True, exist_ok=True)
            with LOG_FILE.open("a", encoding="utf-8") as stream:
                stream.write(line)
        code = proc.wait()
        if code == 0:
            return
        output = "".join(captured)
        tail = output[-16000:]
        transient = any(marker in output.lower() for marker in transient_markers)
        if transient and attempt < max_attempts:
            if len(command) >= 3 and command[0] == "git" and command[1] == "clone":
                shutil.rmtree(pathlib.Path(command[-1]), ignore_errors=True)
            delay = 20 * attempt
            log(f"Transient network failure detected; retrying command in {delay}s.")
            time.sleep(delay)
            continue
        raise RuntimeError(
            f"Command failed with exit code {code}: {' '.join(map(str, command))}\\n"
            f"Transient network failure: {transient}\\n"
            f"Captured output tail (last 16000 chars):\\n{tail}"
        )

def decode_secret(name: str, path: pathlib.Path) -> None:
    value = os.environ.get(name, "")
    if not value:
        raise RuntimeError(f"Required GitHub Actions secret {name} is missing.")
    raw = base64.b64decode(value, validate=True)
    if len(raw) < 100:
        raise RuntimeError(f"{name} decoded to an implausibly small image.")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    from PIL import Image
    with Image.open(path) as im:
        im.verify()
    log(f"{name}: private input validated ({len(raw)} bytes).")

def download_reference(url: str, path: pathlib.Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    last_error = None
    for attempt in range(1, 5):
        try:
            response = requests.get(url, timeout=(30, 180))
            response.raise_for_status()
            temp = path.with_suffix(path.suffix + ".part")
            temp.write_bytes(response.content)
            from PIL import Image
            with Image.open(temp) as im:
                im.verify()
            temp.replace(path)
            with Image.open(path) as im:
                width, height = im.size
            log(f"Reference verified: {path.name} ({path.stat().st_size} bytes, {width}x{height})")
            return
        except Exception as exc:
            last_error = exc
            log(f"Reference download attempt {attempt}/4 failed: {type(exc).__name__}: {exc}")
            time.sleep(min(8 * (2 ** (attempt - 1)), 45))
    raise RuntimeError(f"Reference unavailable after 4 attempts: {url}: {last_error}") from last_error

def install_blender() -> pathlib.Path:
    if BLENDER.exists():
        return BLENDER
    WORK.mkdir(parents=True, exist_ok=True)
    archive = WORK / "blender-4.2.0-linux-x64.tar.xz"
    url = "https://download.blender.org/release/Blender4.2/blender-4.2.0-linux-x64.tar.xz"
    log("Downloading official Blender 4.2.0 runtime.")
    temp_archive = archive.with_suffix(archive.suffix + ".part")
    last_error = None
    for attempt in range(1, 5):
        try:
            with requests.get(url, stream=True, timeout=(30, 180)) as response:
                response.raise_for_status()
                with temp_archive.open("wb") as f:
                    for chunk in response.iter_content(1024 * 1024):
                        if chunk:
                            f.write(chunk)
            if temp_archive.stat().st_size < 100 * 1024 * 1024:
                raise RuntimeError(f"Blender archive is unexpectedly small: {temp_archive.stat().st_size} bytes")
            temp_archive.replace(archive)
            log(f"Verified Blender archive ({archive.stat().st_size} bytes).")
            break
        except Exception as exc:
            last_error = exc
            temp_archive.unlink(missing_ok=True)
            log(f"Blender download attempt {attempt}/4 failed: {type(exc).__name__}: {exc}")
            if attempt < 4:
                time.sleep(min(15 * (2 ** (attempt - 1)), 60))
    else:
        raise RuntimeError(f"Blender download failed after 4 attempts: {last_error}") from last_error
    run(["tar", "-xf", str(archive), "-C", str(WORK)])
    if not BLENDER.exists():
        candidates = list(WORK.glob("blender-4.2*-linux-x64/blender"))
        if not candidates:
            raise RuntimeError("Blender binary was not found after extraction.")
        return candidates[0]
    return BLENDER

def blender_script(path: pathlib.Path, source: str) -> pathlib.Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(source, encoding="utf-8")
    return path

def attach_texture_and_export_obj(obj_path: pathlib.Path, texture_path: pathlib.Path,
                                  glb_path: pathlib.Path, blend_path: pathlib.Path,
                                  blender: pathlib.Path) -> None:
    py = r'''
import bpy, os, sys
from pathlib import Path
obj_path, tex_path, glb_path, blend_path = sys.argv[sys.argv.index("--")+1:]
bpy.ops.object.select_all(action="SELECT"); bpy.ops.object.delete(use_global=False)
if hasattr(bpy.ops.wm, "obj_import"):
    bpy.ops.wm.obj_import(filepath=obj_path)
else:
    bpy.ops.import_scene.obj(filepath=obj_path)
meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
if not meshes:
    raise RuntimeError("TripoSR OBJ did not import any mesh objects.")
img = bpy.data.images.load(tex_path, check_existing=True)
mat = bpy.data.materials.new("Character_Baked_Albedo")
mat.use_nodes = True
nodes = mat.node_tree.nodes
bsdf = nodes.get("Principled BSDF")
tex = nodes.new("ShaderNodeTexImage"); tex.image = img
mat.node_tree.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
for obj in meshes:
    if len(obj.data.uv_layers) == 0:
        bpy.context.view_layer.objects.active = obj
        bpy.ops.object.mode_set(mode="EDIT")
        bpy.ops.mesh.select_all(action="SELECT")
        bpy.ops.uv.smart_project(island_margin=0.02)
        bpy.ops.object.mode_set(mode="OBJECT")
    obj.data.materials.clear(); obj.data.materials.append(mat)
    for poly in obj.data.polygons: poly.material_index = 0
bpy.ops.wm.save_as_mainfile(filepath=blend_path)
bpy.ops.export_scene.gltf(filepath=glb_path, export_format="GLB", export_materials="EXPORT",
                           export_image_format="AUTO", export_skins=True, export_animations=False)
print("PRE_RIG_EXPORT_OK", len(meshes), sum(len(o.data.vertices) for o in meshes))
'''
    p = blender_script(WORK / "attach_texture.py", py)
    run([str(blender), "--background", "--python", str(p), "--",
         str(obj_path), str(texture_path), str(glb_path), str(blend_path)])

def rig_with_motius(glb: pathlib.Path, fbx: pathlib.Path, blender: pathlib.Path) -> dict:
    log("Installing Motius local template-rigging package.")
    if not (WORK / "Motius").exists():
        run(["git", "clone", "--depth", "1", "https://github.com/ZeyuLing/Motius.git", str(WORK / "Motius")])
    run([sys.executable, "-m", "pip", "install", "-q", "--no-deps", "-e", str(WORK / "Motius")])
    run([sys.executable, "-m", "pip", "install", "-q", "numpy>=2.1,<3", "scipy>=1.14",
         "trimesh>=4", "omegaconf>=2.3", "pydantic>=2", "PyYAML>=6", "imageio>=2.31", "mmengine>=0.7",
         "huggingface_hub>=0.20,<1.0", "requests>=2.31", "Pillow>=10"])
    sys.path.insert(0, str(WORK / "Motius"))
    from motius.motion import auto_rig_character
    result = auto_rig_character(
        str(glb), str(fbx), method="template", blender_executable=str(blender),
        up_axis="auto", top_k=4, weight_falloff=1.75, side_penalty=0.025,
        weight_method="capsules",
    )
    meta = {
        "output_path": str(result.output_path),
        "manifest_path": str(result.manifest_path),
        "armature_name": str(result.armature_name),
        "mesh_names": list(result.mesh_names),
        "joint_names": list(result.joint_names),
        "warnings": [str(x) for x in (result.warnings or [])],
        "metadata": json.loads(json.dumps(result.metadata, default=str)),
    }
    if not fbx.is_file() or fbx.stat().st_size < 1000:
        raise RuntimeError("Motius returned without a valid FBX file.")
    return meta

def postprocess_fbx(fbx: pathlib.Path, texture: pathlib.Path, out_glb: pathlib.Path,
                    blend: pathlib.Path, preview: pathlib.Path, qa_json: pathlib.Path,
                    blender: pathlib.Path) -> dict:
    py = r'''
import bpy, json, sys, math, numpy as np
from pathlib import Path
fbx, texture_path, glb, blend, preview, qa_path = sys.argv[sys.argv.index("--")+1:]
bpy.ops.object.select_all(action="SELECT"); bpy.ops.object.delete(use_global=False)
bpy.ops.import_scene.fbx(filepath=fbx)
scene=bpy.context.scene
meshes=[o for o in scene.objects if o.type=="MESH"]
rigs=[o for o in scene.objects if o.type=="ARMATURE"]
if not meshes: raise RuntimeError("Rigged FBX contains no mesh.")
if not rigs: raise RuntimeError("Rigged FBX contains no armature.")
rig=rigs[0]
img=bpy.data.images.load(texture_path, check_existing=True)
mat=bpy.data.materials.new("Character_Baked_Albedo")
mat.use_nodes=True
nodes=mat.node_tree.nodes; bsdf=nodes.get("Principled BSDF")
tex=nodes.new("ShaderNodeTexImage"); tex.image=img
mat.node_tree.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
for obj in meshes:
    if len(obj.data.uv_layers)==0:
        bpy.context.view_layer.objects.active=obj
        bpy.ops.object.mode_set(mode="EDIT"); bpy.ops.mesh.select_all(action="SELECT")
        bpy.ops.uv.smart_project(island_margin=0.02); bpy.ops.object.mode_set(mode="OBJECT")
    obj.data.materials.clear(); obj.data.materials.append(mat)
    for poly in obj.data.polygons: poly.material_index=0
    if not any(m.type=="ARMATURE" for m in obj.modifiers):
        raise RuntimeError("Mesh has no Armature modifier.")
bones=list(rig.data.bones.keys())
required=["Pelvis","L_Hip","R_Hip","Spine1","Spine2","Neck","Head",
          "L_Shoulder","R_Shoulder","L_Elbow","R_Elbow","L_Wrist","R_Wrist",
          "L_Knee","R_Knee","L_Ankle","R_Ankle"]
missing=[n for n in required if n not in bones]
if missing: raise RuntimeError("Rig missing canonical bones: "+", ".join(missing))
# Count mesh-to-bone weights and check finite values / influence counts.
weighted_vertices=0; total_vertices=0; max_influences=0
for obj in meshes:
    vg={g.index:g.name for g in obj.vertex_groups}
    for v in obj.data.vertices:
        total_vertices+=1
        influences=[]
        for item in v.groups:
            if item.group in vg and item.weight>1e-5: influences.append(item.weight)
        if influences: weighted_vertices+=1
        max_influences=max(max_influences,len(influences))
if total_vertices==0 or weighted_vertices/total_vertices < 0.90:
    raise RuntimeError("Insufficient skin weights: %.3f"%(weighted_vertices/max(1,total_vertices)))
# Deformation smoke test: measure actual per-vertex displacement, not the
# character's global bounding box (which can stay unchanged after a local bend).
scene.frame_set(1); bpy.context.view_layer.update()
def sample_deformed_vertices():
    depsgraph=bpy.context.evaluated_depsgraph_get()
    sampled={}
    for obj in meshes:
        eo=obj.evaluated_get(depsgraph)
        verts=eo.data.vertices
        step=max(1, len(verts)//2500)
        indices=range(0, len(verts), step)
        sampled[obj.name]=np.asarray(
            [tuple(eo.matrix_world @ verts[idx].co) for idx in indices],
            dtype=np.float64
        )
    return sampled
base=sample_deformed_vertices()
deformation=0.0
tested_bones=[]
# Bone-local Y is generally the long axis of a Blender bone (twist), so test
# bend axes X and Z for both elbow and shoulder; reset after each isolated pose.
for bone_name in ("L_Elbow", "L_Shoulder"):
    if bone_name not in rig.pose.bones:
        continue
    pb=rig.pose.bones[bone_name]
    pb.rotation_mode="XYZ"
    for axis in (0, 2):
        pb.rotation_euler=(0.0, 0.0, 0.0)
        pb.rotation_euler[axis]=math.radians(20.0)
        bpy.context.view_layer.update()
        moved=sample_deformed_vertices()
        delta=max(
            float(np.linalg.norm(moved[name]-base[name], axis=1).max())
            for name in base
        )
        deformation=max(deformation, delta)
        tested_bones.append({"bone":bone_name,"axis":"XYZ"[axis],"max_vertex_delta":delta})
        pb.rotation_euler=(0.0, 0.0, 0.0)
        bpy.context.view_layer.update()
if deformation < 1e-5:
    raise RuntimeError("Armature deformation smoke test did not move mesh vertices.")

# Pack image, render a neutral front orthographic preview.
img.pack()
scene.render.engine="BLENDER_EEVEE_NEXT"
scene.render.resolution_x=640; scene.render.resolution_y=960; scene.render.resolution_percentage=100
scene.render.image_settings.file_format="PNG"; scene.render.filepath=preview
# camera looks down local -Z, up +Y; frame all geometry from front-ish direction.
from mathutils import Vector
all_pts=[]
for obj in meshes:
    all_pts.extend([obj.matrix_world @ Vector(corner) for corner in obj.bound_box])
center=sum(all_pts,Vector())/len(all_pts)
cam_data=bpy.data.cameras.new("PreviewCamera"); cam=bpy.data.objects.new("PreviewCamera",cam_data); scene.collection.objects.link(cam)
cam.location=center+Vector((0,-5.5,0.1)); direction=center-cam.location
cam.rotation_euler=direction.to_track_quat("-Z","Y").to_euler(); cam_data.type="ORTHO"
cam_data.ortho_scale=max((max(p.z for p in all_pts)-min(p.z for p in all_pts))*1.18,1.0); scene.camera=cam
for loc,power,size in [((3,-4,4),800,4),((-3,-2,2),500,3),((0,3,3),900,3)]:
    ld=bpy.data.lights.new("StudioLight","AREA"); lo=bpy.data.objects.new("StudioLight",ld); scene.collection.objects.link(lo)
    lo.location=Vector(loc)+center; ld.energy=power; ld.shape="DISK"; ld.size=size
    lo.rotation_euler=(center-lo.location).to_track_quat("-Z","Y").to_euler()
scene.world.color=(0.15,0.15,0.15)
bpy.ops.wm.save_as_mainfile(filepath=blend)
bpy.ops.export_scene.gltf(filepath=glb,export_format="GLB",export_skins=True,
                           export_animations=False,export_materials="EXPORT",
                           export_image_format="AUTO")
preview_path=Path(preview)
for view_name, offset in [("front",Vector((0,-5.5,0.1))),("side",Vector((5.5,0,0.1))),("back",Vector((0,5.5,0.1)))]:
    cam.location=center+offset
    cam.rotation_euler=(center-cam.location).to_track_quat("-Z","Y").to_euler()
    scene.render.filepath=str(preview_path if view_name=="front" else preview_path.with_name(preview_path.stem+"_"+view_name+preview_path.suffix))
    bpy.ops.render.render(write_still=True)
report={"mesh_count":len(meshes),"armature_count":len(rigs),"bone_count":len(bones),
        "bone_names":bones,"missing_required_bones":missing,"vertex_count":total_vertices,
        "weighted_vertex_count":weighted_vertices,"weighted_vertex_ratio":weighted_vertices/max(1,total_vertices),
        "max_vertex_influences":max_influences,"arm_deformation_delta":deformation,
        "deformation_smoke_test":"passed","texture_packed":bool(img.packed_file),
        "uv_mesh_count":sum(1 for o in meshes if len(o.data.uv_layers)>0)}
Path(qa_path).write_text(json.dumps(report,indent=2),encoding="utf-8")
print("RIG_QA_OK",json.dumps(report))
'''
    p = blender_script(WORK / "postprocess_rig.py", py)
    run([str(blender), "--background", "--python", str(p), "--",
         str(fbx), str(texture), str(out_glb), str(blend), str(preview), str(qa_json)])
    return json.loads(qa_json.read_text(encoding="utf-8"))

def run_tripOSR(image: pathlib.Path, out_dir: pathlib.Path) -> tuple[pathlib.Path, pathlib.Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    device = os.environ.get("TALA_DEVICE", "cuda:0")
    if not device.startswith("cuda"):
        raise RuntimeError("Production-quality Tala reconstruction requires a CUDA GPU; CPU fallback is disabled.")
    profile = {
        "chunk_size": int(os.environ["TALA_CHUNK_SIZE"]),
        "mc_resolution": int(os.environ["TALA_MC_RESOLUTION"]),
        "texture_resolution": int(os.environ["TALA_TEXTURE_RESOLUTION"]),
    }
    log("TripoSR quality profile: " + json.dumps(profile))
    cmd = [
        sys.executable, str(TRIPOSR / "run.py"), str(image),
        "--output-dir", str(out_dir), "--device", device,
        "--chunk-size", str(profile["chunk_size"]), "--mc-resolution", str(profile["mc_resolution"]),
        "--model-save-format", "obj", "--bake-texture",
        "--texture-resolution", str(profile["texture_resolution"]),
    ]
    checkpoint("triposr_started", image=str(image), profile=profile)
    run(cmd, cwd=TRIPOSR)
    # TripoSR enumerates each supplied image directory as 0 for a single-image call.
    candidates = [out_dir / "0", out_dir]
    for d in candidates:
        mesh = d / "mesh.obj"
        tex = d / "texture.png"
        if mesh.is_file() and tex.is_file():
            return mesh, tex
    raise RuntimeError(f"TripoSR did not emit both mesh.obj and texture.png under {out_dir}.")

def publish_release(bundle: pathlib.Path, files: list[pathlib.Path], tag: str) -> dict:
    token = os.environ.get("GH_TOKEN", "")
    if not token:
        raise RuntimeError("GH_TOKEN is unavailable; cannot publish verified artifacts.")
    api = "https://api.github.com/repos/" + GH_REPO
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
               "X-GitHub-Api-Version": "2022-11-28"}
    payload = {
        "tag_name": tag, "name": "Tala 3D candidate — pending visual review — " + tag,
        "body": (
            "One TALA model reconstructed from a neutral-pose image with a separate identity reference, "
            "SMPL22 template rigs, GLB/FBX/BLEND exports, previews, and QA reports. "
            "Single-view geometry is inferred on unseen sides; review deformation and anatomy "
            "before production use. Inputs are not included in this release."
        ),
        "draft": True, "prerelease": True, "generate_release_notes": False,
    }
    response = requests.post(api + "/releases", headers=headers, json=payload, timeout=60)
    response.raise_for_status()
    release = response.json()
    upload_base = release["upload_url"].split("{", 1)[0]
    asset_rows=[]
    for path in files:
        with path.open("rb") as stream:
            url = upload_base + "?name=" + quote(path.name)
            res = requests.post(url, headers={**headers,"Content-Type":"application/octet-stream"},
                                data=stream, timeout=(60,900))
        res.raise_for_status()
        item=res.json()
        asset_rows.append({"name":item["name"],"size":item["size"],"url":item["browser_download_url"]})
        log(f"Uploaded {item['name']} ({item['size']} bytes).")
    return {"html_url":release["html_url"],"tag_name":tag,"assets":asset_rows}

def main() -> None:
    start=time.time()
    WORK.mkdir(parents=True,exist_ok=True); OUT.mkdir(parents=True,exist_ok=True)
    inputs=WORK/"private_inputs"; inputs.mkdir(exist_ok=True)
    ref_base = "https://raw.githubusercontent.com/h776117073-eng/AI-Creative-Studio/main/assets/tala_character_references"
    geometry_input = inputs / "tala_front_apose.jpg"
    identity_input = inputs / "tala_identity_reference.webp"
    download_reference("https://raw.githubusercontent.com/h776117073-eng/AI-Creative-Studio/main/assets/tala_front_apose.jpg", geometry_input)
    download_reference(ref_base + "/tala_identity_reference.webp", identity_input)
    from PIL import Image
    with Image.open(geometry_input) as im:
        geometry_dimensions = list(im.size)
    with Image.open(identity_input) as im:
        identity_dimensions = list(im.size)
    if geometry_dimensions[0] < 512 or geometry_dimensions[1] < 512:
        raise RuntimeError(f"Geometry source must be at least 512x512 pixels; received: {geometry_dimensions}")
    geometry_hash = hashlib.sha256(geometry_input.read_bytes()).hexdigest()
    identity_hash = hashlib.sha256(identity_input.read_bytes()).hexdigest()
    log("Geometry master: " + json.dumps({"file": geometry_input.name, "dimensions": geometry_dimensions, "sha256": geometry_hash}))
    log("Identity audit sheet: " + json.dumps({"file": identity_input.name, "dimensions": identity_dimensions, "sha256": identity_hash}))
    import torch
    if not torch.cuda.is_available():
        raise RuntimeError("No CUDA GPU was attached. This high-quality build will not silently downgrade to the low-detail CPU pipeline.")
    DEVICE = "cuda:0"
    GPU_NAME = torch.cuda.get_device_name(0)
    VRAM_BYTES = torch.cuda.get_device_properties(0).total_memory
    VRAM_GB = VRAM_BYTES / 1024**3
    log(f"GPU: {GPU_NAME} | VRAM: {VRAM_GB:.2f} GiB | Torch: {torch.__version__} | CUDA: {torch.version.cuda}")
    if VRAM_GB >= 60:
        profile = {"chunk": 8192, "mc": 384, "texture": 2048, "conditioning": 512}
    elif VRAM_GB >= 32:
        profile = {"chunk": 8192, "mc": 320, "texture": 1536, "conditioning": 512}
    elif VRAM_GB >= 20:
        profile = {"chunk": 6144, "mc": 288, "texture": 1536, "conditioning": 512}
    elif VRAM_GB >= 12:
        profile = {"chunk": 4096, "mc": 256, "texture": 1024, "conditioning": 512}
    else:
        profile = {"chunk": 2048, "mc": 224, "texture": 768, "conditioning": 512}
    os.environ["TALA_DEVICE"] = DEVICE
    os.environ["TALA_CHUNK_SIZE"] = str(profile["chunk"])
    os.environ["TALA_MC_RESOLUTION"] = str(profile["mc"])
    os.environ["TALA_TEXTURE_RESOLUTION"] = str(profile["texture"])
    checkpoint("preflight_passed", gpu=GPU_NAME, vram_gib=round(VRAM_GB, 2), profile=profile,
               geometry_sha256=geometry_hash, identity_sha256=identity_hash)
    log("Selected production GPU and quality profile: " + json.dumps(profile))
    blender=install_blender()
    if not TRIPOSR.exists():
        run(["git","clone","--depth","1","https://github.com/VAST-AI-Research/TripoSR.git",str(TRIPOSR)])
    # Keep TripoSR's native 512px conditioning for the full-resolution reference and GPU run.
    run_py = TRIPOSR / "run.py"
    run_src = run_py.read_text(encoding="utf-8")
    cpu_marker = '''    model = TSR.from_pretrained(
        args.pretrained_model_name_or_path,
        config_name="config.yaml",
        weight_name="model.ckpt",
    )
    model.renderer.set_chunk_size(args.chunk_size)'''
    cpu_patch = '''    model = TSR.from_pretrained(
        args.pretrained_model_name_or_path,
        config_name="config.yaml",
        weight_name="model.ckpt",
    )
    model.renderer.set_chunk_size(args.chunk_size)'''
    if cpu_marker in run_src:
        run_src = run_src.replace(cpu_marker, cpu_patch, 1)
    elif cpu_patch not in run_src:
        raise RuntimeError("Cannot apply TripoSR 256px CPU ViT memory patch.")
    run_py.write_text(run_src, encoding="utf-8")
    # Colab is headless: force ModernGL texture baking to use EGL rather than X11.
    bake_py = TRIPOSR / "tsr" / "bake_texture.py"
    bake_src = bake_py.read_text(encoding="utf-8")
    x11_call = "moderngl.create_context(standalone=True)"
    egl_call = "moderngl.create_context(standalone=True, backend='egl')"
    if x11_call in bake_src:
        bake_src = bake_src.replace(x11_call, egl_call)
    elif egl_call not in bake_src:
        raise RuntimeError("Could not locate ModernGL standalone context call for EGL patch.")
    # Upstream TripoSR currently creates the UV-atlas sample grid on CPU, while
    # scene_code is on CUDA. Move both the sample coordinates and returned RGB
    # to explicit devices before grid_sample / NumPy conversion.
    cpu_positions = "positions = torch.tensor(positions_texture.reshape(-1, 4)[:, :-1])"
    gpu_positions = (
        "positions = torch.as_tensor(positions_texture.reshape(-1, 4)[:, :-1], "
        "device=scene_code.device, dtype=scene_code.dtype)"
    )
    cpu_colors = 'queried_grid["color"].numpy()'
    safe_colors = 'queried_grid["color"].detach().float().cpu().numpy()'
    if cpu_positions in bake_src:
        bake_src = bake_src.replace(cpu_positions, gpu_positions)
    elif gpu_positions not in bake_src:
        raise RuntimeError("Could not locate TripoSR CPU UV-sample tensor creation.")
    if cpu_colors in bake_src:
        bake_src = bake_src.replace(cpu_colors, safe_colors)
    elif safe_colors not in bake_src:
        raise RuntimeError("Could not locate TripoSR GPU-to-NumPy texture conversion.")
    bake_py.write_text(bake_src, encoding="utf-8")
    os.environ.setdefault("EGL_PLATFORM", "surfaceless")
    run([sys.executable,"-m","pip","install","-q","--upgrade","setuptools"])
    # torchmcubes' pyproject dynamically reads the installed torch version.
    # Install the remaining TripoSR dependencies first, then compile torchmcubes
    # without PEP-517 build isolation so it sees Colab's preinstalled CUDA PyTorch.
    requirements = (TRIPOSR / "requirements.txt").read_text(encoding="utf-8").splitlines()
    requirements = [
        line for line in requirements
        if not line.strip().startswith("git+https://github.com/tatsy/torchmcubes")
        and not line.strip().startswith("Pillow==")
        and not line.strip().startswith("xatlas==")
        and line.strip() != "rembg"
        and line.strip() != "gradio"
    ]
    # The upstream pins Pillow 10.1 and xatlas 0.0.9 predate the Colab
    # Python 3.13 runtime. Install their Python 3.13 wheels explicitly.
    run([sys.executable,"-m","pip","install","-q","Pillow>=11.0,<13","xatlas>=0.0.11"])
    filtered_requirements = WORK / "triposr-requirements-no-torchmcubes.txt"
    filtered_requirements.write_text("\n".join(requirements) + "\n", encoding="utf-8")
    run([sys.executable,"-m","pip","install","-q","-r",str(filtered_requirements)])
    # TripoSR imports rembg at startup; the package's base install leaves ONNX Runtime optional.
    # Use the CPU extra for background removal while the 3D model inference remains on CUDA.
    run([sys.executable,"-m","pip","install","-q","--upgrade","rembg[cpu]>=2.0.87","Pillow>=11.0,<13.0"])
    run([sys.executable,"-m","pip","install","-q","cmake>=3.24","ninja","scikit-build-core>=1.0","pybind11>=2.10"])
    run([sys.executable,"-m","pip","install","-q","--no-build-isolation","git+https://github.com/tatsy/torchmcubes.git"])
    import torchmcubes
    checkpoint("dependencies_ready", python=sys.version, torch=str(__import__("torch").__version__), torchmcubes="import_ok")
    log("torchmcubes import verified after build against Colab PyTorch.")
    from PIL import Image
    names=[
        ("TALA", "Tala — verified repository front A-pose geometry source", geometry_input),
    ]
    results=[]
    for index,(char_id,label,image) in enumerate(names,1):
        log(f"=== {char_id}: {label} ({index}/1) ===")
        base=OUT/char_id; base.mkdir(parents=True,exist_ok=True)
        trip_dir=WORK/"triposr"/char_id
        obj,texture=run_tripOSR(image,trip_dir)
        checkpoint("triposr_complete", character_id=char_id, mesh_bytes=obj.stat().st_size, texture_bytes=texture.stat().st_size)
        source_glb=base/(char_id+"_textured_unrigged.glb")
        source_blend=base/(char_id+"_textured_unrigged.blend")
        attach_texture_and_export_obj(obj,texture,source_glb,source_blend,blender)
        rigged_fbx=base/(char_id+"_SMPL22_rigged.fbx")
        motius=rig_with_motius(source_glb,rigged_fbx,blender)
        checkpoint("rigging_complete", character_id=char_id, fbx_bytes=rigged_fbx.stat().st_size, joints=len(motius.get("joint_names", [])))
        # Reject poses that Motius itself diagnoses as too narrow or excessively deep.
        # A rig can pass weight/deformation tests while still having arms fused to the torso.
        def find_fit_diagnostics(value):
            if isinstance(value, dict):
                candidate = value.get("fit_diagnostics")
                if isinstance(candidate, dict):
                    return candidate
                for child in value.values():
                    found = find_fit_diagnostics(child)
                    if found:
                        return found
            elif isinstance(value, (list, tuple)):
                for child in value:
                    found = find_fit_diagnostics(child)
                    if found:
                        return found
            return {}
        fit = find_fit_diagnostics(motius.get("metadata", {}))
        if not fit:
            manifest = rigged_fbx.with_suffix(rigged_fbx.suffix + ".json")
            if manifest.is_file():
                fit = find_fit_diagnostics(json.loads(manifest.read_text(encoding="utf-8")))
        if fit:
            width_ratio = float(fit.get("pose_width_ratio", 0.0))
            depth_ratio = float(fit.get("depth_height_ratio", 99.0))
            pose_gate = {
                "pose_width_ratio": width_ratio,
                "depth_height_ratio": depth_ratio,
                "minimum_pose_width_ratio": 0.34,
                "maximum_depth_height_ratio": 0.75,
                "passed": width_ratio >= 0.34 and depth_ratio <= 0.75,
            }
            log("TALA separated-limb pose gate: " + json.dumps(pose_gate))
            if not pose_gate["passed"]:
                raise RuntimeError(
                    "TALA rejected: pose geometry is too narrow or too deep; "
                    "the arms may be fused with the torso or non-character geometry may be present. "
                    + json.dumps(pose_gate)
                )
        else:
            raise RuntimeError("TALA rejected: rigging package did not provide fit diagnostics for separated-limb QA.")

        import trimesh  # Installed by rig_with_motius before this QA stage.
        rigged_glb=base/(char_id+"_SMPL22_rigged.glb")
        blend=base/(char_id+"_SMPL22_rigged.blend")
        preview=base/(char_id+"_preview.png")
        qa_file=base/(char_id+"_qa.json")
        qa=postprocess_fbx(rigged_fbx,texture,rigged_glb,blend,preview,qa_file,blender)
        checkpoint("rig_qa_complete", character_id=char_id, weighted_vertex_ratio=qa.get("weighted_vertex_ratio"), deformation=qa.get("deformation_smoke_test"))
        # Strict structural QA: reject empty, fragmented, or degenerate geometry.
        loaded=trimesh.load(rigged_glb, force="scene")
        geometry=[g for g in loaded.geometry.values() if isinstance(g,trimesh.Trimesh)]
        if not geometry:
            raise RuntimeError("TALA rejected: no triangle geometry in rigged GLB.")
        merged=trimesh.util.concatenate(geometry)
        merged.remove_unreferenced_vertices()
        components=merged.split(only_watertight=False)
        areas=sorted([float(part.area) for part in components], reverse=True)
        largest_ratio=areas[0]/max(sum(areas),1e-9)
        degenerate=len(merged.faces)-len(merged.nondegenerate_faces())
        topology={"connected_components":len(components),"largest_component_area_ratio":largest_ratio,
                  "degenerate_faces":degenerate,"faces":len(merged.faces),
                  "watertight":bool(merged.is_watertight),"winding_consistent":bool(merged.is_winding_consistent),
                  "dimensions_xyz":merged.extents.astype(float).tolist()}
        qa["mesh_topology_QA"]=topology
        qa_file.write_text(json.dumps(qa,indent=2),encoding="utf-8")
        log("TALA topology QA: "+json.dumps(topology))
        if len(components)>30:
            raise RuntimeError("TALA rejected: more than 30 disconnected mesh islands.")
        if largest_ratio<0.70:
            raise RuntimeError("TALA rejected: no dominant connected character surface.")
        if degenerate>max(100,int(len(merged.faces)*0.01)):
            raise RuntimeError("TALA rejected: excessive degenerate triangles.")
        for p in [rigged_fbx,rigged_glb,blend,preview,qa_file]:
            if not p.is_file() or p.stat().st_size<100:
                raise RuntimeError(f"Missing/empty expected output: {p}")
        # GLB sanity check: valid GLB magic, length field, and JSON chunk.
        raw=rigged_glb.read_bytes()
        # GLB v2 header: magic[0:4], version[4:8], total byte length[8:12].
        # This validation is intentionally strict: reject truncated or malformed exports.
        # The previous check mistakenly compared the version field (2) to the
        # file size, causing every otherwise valid GLB to fail validation.
        glb_version = int.from_bytes(raw[4:8], "little") if len(raw) >= 8 else None
        declared_length = int.from_bytes(raw[8:12], "little") if len(raw) >= 12 else None
        if raw[:4] != b"glTF" or glb_version != 2 or declared_length != len(raw):
            raise RuntimeError(
                f"{char_id} GLB validation failed: magic={raw[:4]!r}, "
                f"version={glb_version}, declared_length={declared_length}, actual_length={len(raw)}."
            )
        results.append({"character_id":char_id,"label":label,"source":"single verified repository front-view image",
                        "rig_method":"Motius local template + capsule skin weights",
                        "tripo_source_mesh_vertices":None,"motius":motius,"qa":qa,
                        "files":[str(p.relative_to(OUT)) for p in [rigged_fbx,rigged_glb,blend,preview,qa_file]]})
        log(f"{char_id} passed structural GLB/rig/weight/deformation checks.")
        del obj,texture
        if torch.cuda.is_available(): torch.cuda.empty_cache()
    identity_hash = hashlib.sha256(identity_input.read_bytes()).hexdigest()
    geometry_hash = hashlib.sha256(geometry_input.read_bytes()).hexdigest()
    integration={
      "schema_version":"1.0",
      "coordinate_contract":"Motius SMPL22 canonical bones; source motion keypoints COCO-17",
      "characters":[
        {"character_id":"TALA","asset":"TALA/TALA_SMPL22_rigged.glb","armature":"Motius_SMPL22_Rig"}
      ],
      "smpl22_to_coco17_landmark_map":{
        "Pelvis":"mid_hip (derived from left_hip/right_hip)",
        "L_Hip":"left_hip","R_Hip":"right_hip",
        "Spine1":"mid_torso (interpolated; not a COCO landmark)",
        "Spine2":"mid_torso (interpolated; not a COCO landmark)",
        "Spine3":"mid_torso (interpolated; not a COCO landmark)",
        "Neck":"mid_shoulder (derived from left_shoulder/right_shoulder)",
        "Head":"nose (approximate head anchor; not facial rig)",
        "L_Collar":"left_shoulder","R_Collar":"right_shoulder",
        "L_Shoulder":"left_shoulder","R_Shoulder":"right_shoulder",
        "L_Elbow":"left_elbow","R_Elbow":"right_elbow",
        "L_Wrist":"left_wrist","R_Wrist":"right_wrist",
        "L_Knee":"left_knee","R_Knee":"right_knee",
        "L_Ankle":"left_ankle","R_Ankle":"right_ankle",
        "L_Foot":"left_ankle (foot orientation unavailable in COCO-17)",
        "R_Foot":"right_ankle (foot orientation unavailable in COCO-17)"
      },
      "notes":["This map defines approximate correspondence only; it does not assign either model to video tracks.",
               "COCO-17 has no finger, toe, heel, eye, or ear rig landmarks.",
               "Single-image inference hallucinates unseen rear/side geometry and texture.",
               "Template rigging is structural and requires visual deformation review before production."]
    }
    (OUT/"reverse_analysis_character_map.json").write_text(json.dumps(integration,ensure_ascii=False,indent=2),encoding="utf-8")
    report={"schema_version":"1.0","created_utc":datetime.now(timezone.utc).isoformat(),
            "geometry_reference":{"file":"tala_front_apose.jpg","sha256":geometry_hash,
             "dimensions":geometry_dimensions,"purpose":"exclusive geometry input: one full-body front A-pose with visibly separated arms and legs"},
            "identity_reference":{"file":"tala_identity_reference.webp","sha256":identity_hash,
             "dimensions":identity_dimensions,"purpose":"separate identity-only visual reference; never fed to single-image geometry reconstruction",
             "identity_features":["large brown eyes","visible freckles","dark-brown messy bun and fringe",
                                  "white COFFEE IS MY BFF T-shirt","brown joggers","white sneakers","wrist bracelets"],
             "visual_match_status":"PENDING_VISUAL_REVIEW"},
            "compute":{"gpu":GPU_NAME,"vram_gib":round(VRAM_GB,2),"quality_profile":profile},
            "pipeline":"Single-image TripoSR geometry -> Blender material/UV -> Motius SMPL22 capsule-skin rig",
            "input_images_not_included":True,"characters":results,
            "overall_validation":"passed_structural_checks_requires_visual_review",
            "elapsed_seconds":round(time.time()-start,2),
            "known_limitations":["single-view shape completion on unseen sides","not a facial or finger rig",
             "rest pose inferred from a neutral separated-limb image","joint smoke test is not a substitute for animator review"]}
    (OUT/"quality_report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    sums={}
    for p in sorted(OUT.rglob("*")):
        if p.is_file() and p.name not in {"SHA256SUMS.json"}:
            sums[str(p.relative_to(OUT))]=hashlib.sha256(p.read_bytes()).hexdigest()
    (OUT/"SHA256SUMS.json").write_text(json.dumps(sums,indent=2),encoding="utf-8")
    bundle=ROOT/"TALA_3D_CANDIDATE.zip"
    with zipfile.ZipFile(bundle,"w",zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        for p in sorted(OUT.rglob("*")):
            if p.is_file(): z.write(p,arcname=str(pathlib.Path("tala_character_candidate")/p.relative_to(OUT)))
    tag="tala-3d-candidate-"+datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    publish=[bundle]+[OUT/"TALA"/"TALA_SMPL22_rigged.glb",OUT/"TALA"/"TALA_SMPL22_rigged.fbx",OUT/"TALA"/"TALA_SMPL22_rigged.blend"]+[
        OUT/"TALA"/"TALA_preview.png",OUT/"TALA"/"TALA_preview_side.png",OUT/"TALA"/"TALA_preview_back.png"]+[
        OUT/"TALA"/"TALA_qa.json",OUT/"quality_report.json",OUT/"reverse_analysis_character_map.json",LOG_FILE]
    release=publish_release(bundle,publish,tag)
    (OUT/"github_release.json").write_text(json.dumps(release,indent=2),encoding="utf-8")
    log("ALL CHARACTER TASKS FINISHED SUCCESSFULLY.")
    log(json.dumps({"release":release["html_url"],"bundle_bytes":bundle.stat().st_size,
                    "character_count":len(results),"visual_approval":"PENDING_VISUAL_REVIEW","quality_report":str(OUT/"quality_report.json")},ensure_ascii=False))

if __name__=="__main__":
    try:
        main()
    except Exception as exc:
        import traceback
        WORK.mkdir(parents=True, exist_ok=True)
        diagnostic = {
            "status": "failed",
            "failed_utc": datetime.now(timezone.utc).isoformat(),
            "error_type": type(exc).__name__,
            "error": str(exc),
            "traceback": traceback.format_exc(),
        }
        OUT.mkdir(parents=True, exist_ok=True)
        (OUT / "failure_report.json").write_text(json.dumps(diagnostic, ensure_ascii=False, indent=2), encoding="utf-8")
        log("FATAL " + json.dumps(diagnostic, ensure_ascii=False))
        raise
