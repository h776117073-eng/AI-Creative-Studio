#!/usr/bin/env python3
"""Build textured, SMPL22-rigged 3D Tala character on Google Colab T4 GPU + Blender 4.2.0."""
import hashlib
import json
import os
import pathlib
import subprocess
import sys
import time
import zipfile
from datetime import datetime, timezone
from urllib.parse import quote

import requests

WORK = pathlib.Path("/content/tala_3d_work")
OUT = WORK / "outputs" / "tala_3d"
TRIPOSR = WORK / "TripoSR"
BLENDER_ROOT = WORK / "blender-4.2.0-linux-x64"
BLENDER = BLENDER_ROOT / "blender"
GH_REPO = "h776117073-eng/AI-Creative-Studio"


def log(message):
    print(f"[tala-3d] {message}", flush=True)


def run(command, cwd=None, env=None):
    log("$ " + " ".join(map(str, command)))
    res = subprocess.run(
        command,
        cwd=str(cwd) if cwd else None,
        env=env,
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        if res.stdout:
            print("=== SUBPROCESS STDOUT ===\n" + res.stdout[-3500:], flush=True)
        if res.stderr:
            print("=== SUBPROCESS STDERR ===\n" + res.stderr[-3500:], file=sys.stderr, flush=True)
        raise RuntimeError(f"Command failed ({res.returncode}): {' '.join(map(str, command))}\nSTDERR:\n{res.stderr[-2000:]}")
    return res


def fetch_tala_image(dest):
    dest.parent.mkdir(parents=True, exist_ok=True)
    token = os.environ.get("GH_TOKEN", "").strip()
    headers = {"Accept": "application/vnd.github.raw+json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    url = f"https://api.github.com/repos/{GH_REPO}/contents/assets/tala_front_apose.jpg"
    log("Fetching assets/tala_front_apose.jpg from GitHub...")
    r = requests.get(url, headers=headers, timeout=60)
    if r.status_code != 200:
        raw_url = f"https://raw.githubusercontent.com/{GH_REPO}/main/assets/tala_front_apose.jpg"
        r = requests.get(raw_url, timeout=60)
    r.raise_for_status()
    dest.write_bytes(r.content)

    # Convert pure white outer background to transparent RGBA via border flood-fill
    import numpy as np
    from collections import deque
    from PIL import Image
    im = Image.open(dest).convert("RGBA")
    arr = np.array(im)
    h, w, _ = arr.shape
    is_bg_cand = (arr[:, :, 0] >= 242) & (arr[:, :, 1] >= 242) & (arr[:, :, 2] >= 242)
    visited = np.zeros((h, w), dtype=bool)
    q = deque()
    for x in range(w):
        if is_bg_cand[0, x]:
            visited[0, x] = True; q.append((0, x))
        if is_bg_cand[h - 1, x]:
            visited[h - 1, x] = True; q.append((h - 1, x))
    for y in range(h):
        if is_bg_cand[y, 0] and not visited[y, 0]:
            visited[y, 0] = True; q.append((y, 0))
        if is_bg_cand[y, w - 1] and not visited[y, w - 1]:
            visited[y, w - 1] = True; q.append((y, w - 1))
    while q:
        cy, cx = q.popleft()
        for dy, dx in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            ny, nx = cy + dy, cx + dx
            if 0 <= ny < h and 0 <= nx < w and not visited[ny, nx] and is_bg_cand[ny, nx]:
                visited[ny, nx] = True
                q.append((ny, nx))
    arr[visited, 3] = 0
    rgba_path = dest.with_name("tala_front_apose_rgba.png")
    Image.fromarray(arr, "RGBA").save(rgba_path, "PNG")
    log(f"Prepared transparent RGBA cutout: {rgba_path} ({int(visited.sum())} bg pixels removed).")
    return rgba_path


def install_blender():
    if BLENDER.exists():
        return BLENDER
    WORK.mkdir(parents=True, exist_ok=True)
    archive = WORK / "blender-4.2.0-linux-x64.tar.xz"
    url = "https://download.blender.org/release/Blender4.2/blender-4.2.0-linux-x64.tar.xz"
    log("Downloading official Blender 4.2.0 runtime...")
    with requests.get(url, stream=True, timeout=(30, 240)) as response:
        response.raise_for_status()
        with archive.open("wb") as f:
            for chunk in response.iter_content(1024 * 1024):
                if chunk:
                    f.write(chunk)
    run(["tar", "-xf", str(archive), "-C", str(WORK)])
    if not BLENDER.exists():
        candidates = list(WORK.glob("blender-4.2*-linux-x64/blender"))
        if not candidates:
            raise RuntimeError("Blender binary was not found after extraction.")
        return candidates[0]
    return BLENDER


def blender_script(path, source):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(source, encoding="utf-8")
    return path


def attach_texture_and_export_obj(obj_path, texture_path, glb_path, blend_path, blender):
    py = r'''
import bpy, os, sys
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
mat = bpy.data.materials.new("Tala_Baked_Albedo")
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


def rig_with_motius(glb, fbx, blender):
    log("Installing Motius template-rigging package...")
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
    }
    if not fbx.is_file() or fbx.stat().st_size < 1000:
        raise RuntimeError("Motius returned without a valid FBX file.")
    return meta


def postprocess_fbx(fbx, texture, out_glb, blend, preview, qa_json, blender):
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
mat=bpy.data.materials.new("Tala_Baked_Albedo")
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
weighted_vertices=0; total_vertices=0; max_influences=0
for obj in meshes:
    vg={g.index:g.name for g in obj.vertex_groups}
    for v in obj.data.vertices:
        total_vertices+=1
        influences=[item.weight for item in v.groups if item.group in vg and item.weight>1e-5]
        if influences: weighted_vertices+=1
        max_influences=max(max_influences,len(influences))
if total_vertices==0 or weighted_vertices/total_vertices < 0.90:
    raise RuntimeError("Insufficient skin weights: %.3f"%(weighted_vertices/max(1,total_vertices)))
scene.frame_set(1); bpy.context.view_layer.update()
def sample_deformed_vertices():
    depsgraph=bpy.context.evaluated_depsgraph_get()
    sampled={}
    for obj in meshes:
        eo=obj.evaluated_get(depsgraph)
        verts=eo.data.vertices
        step=max(1, len(verts)//2500)
        indices=range(0, len(verts), step)
        sampled[obj.name]=np.asarray([tuple(eo.matrix_world @ verts[idx].co) for idx in indices], dtype=np.float64)
    return sampled
base=sample_deformed_vertices()
deformation=0.0
for bone_name in ("L_Elbow", "L_Shoulder"):
    if bone_name not in rig.pose.bones: continue
    pb=rig.pose.bones[bone_name]
    pb.rotation_mode="XYZ"
    for axis in (0, 2):
        pb.rotation_euler=(0.0, 0.0, 0.0)
        pb.rotation_euler[axis]=math.radians(20.0)
        bpy.context.view_layer.update()
        moved=sample_deformed_vertices()
        delta=max(float(np.linalg.norm(moved[name]-base[name], axis=1).max()) for name in base)
        deformation=max(deformation, delta)
        pb.rotation_euler=(0.0, 0.0, 0.0)
        bpy.context.view_layer.update()
if deformation < 1e-5:
    raise RuntimeError("Armature deformation smoke test did not move mesh vertices.")

img.pack()
scene.render.engine="BLENDER_EEVEE_NEXT"
scene.render.resolution_x=640; scene.render.resolution_y=960; scene.render.resolution_percentage=100
scene.render.image_settings.file_format="PNG"; scene.render.filepath=preview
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
bpy.ops.render.render(write_still=True)
report={"mesh_count":len(meshes),"armature_count":len(rigs),"bone_count":len(bones),
        "bone_names":bones,"missing_required_bones":missing,"vertex_count":total_vertices,
        "weighted_vertex_count":weighted_vertices,"weighted_vertex_ratio":weighted_vertices/max(1,total_vertices),
        "max_vertex_influences":max_influences,"arm_deformation_delta":deformation,
        "deformation_smoke_test":"passed","texture_packed":bool(img.packed_file)}
Path(qa_path).write_text(json.dumps(report,indent=2),encoding="utf-8")
print("RIG_QA_OK",json.dumps(report))
'''
    p = blender_script(WORK / "postprocess_rig.py", py)
    run([str(blender), "--background", "--python", str(p), "--",
         str(fbx), str(texture), str(out_glb), str(blend), str(preview), str(qa_json)])
    return json.loads(qa_json.read_text(encoding="utf-8"))


def run_triposr(image, out_dir):
    out_dir.mkdir(parents=True, exist_ok=True)
    cmd = [
        sys.executable, str(TRIPOSR / "run.py"), str(image),
        "--output-dir", str(out_dir), "--device", "cuda:0",
        "--no-remove-bg",
        "--chunk-size", "4096", "--mc-resolution", "256",
        "--model-save-format", "obj", "--bake-texture",
        "--texture-resolution", "1024",
    ]
    run(cmd, cwd=TRIPOSR)
    for d in [out_dir / "0", out_dir]:
        mesh = d / "mesh.obj"
        tex = d / "texture.png"
        if mesh.is_file() and tex.is_file():
            return mesh, tex
    raise RuntimeError(f"TripoSR did not emit mesh.obj and texture.png under {out_dir}.")


def publish_release(files, tag):
    token = os.environ.get("GH_TOKEN", "").strip()
    if not token:
        raise RuntimeError("GH_TOKEN is unavailable; cannot publish verified artifacts.")
    api = "https://api.github.com/repos/" + GH_REPO
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
               "X-GitHub-Api-Version": "2022-11-28"}
    payload = {
        "tag_name": tag, "name": "Tala 3D Standing Rigged Character — " + tag,
        "body": "Tala 3D standing model reconstructed via TripoSR + Blender 4.2.0 + Motius SMPL22 rig (GLB, FBX, BLEND, preview, QA).",
        "draft": False, "prerelease": False, "generate_release_notes": False,
    }
    response = requests.post(api + "/releases", headers=headers, json=payload, timeout=60)
    response.raise_for_status()
    release = response.json()
    upload_base = release["upload_url"].split("{", 1)[0]
    asset_rows = []
    for path in files:
        with path.open("rb") as stream:
            url = upload_base + "?name=" + quote(path.name)
            res = requests.post(url, headers={**headers, "Content-Type": "application/octet-stream"},
                                data=stream, timeout=(60, 900))
        res.raise_for_status()
        item = res.json()
        asset_rows.append({"name": item["name"], "size": item["size"], "url": item["browser_download_url"]})
        log(f"Uploaded {item['name']} ({item['size']} bytes).")
    return {"html_url": release["html_url"], "tag_name": tag, "assets": asset_rows}


def main():
    start = time.time()
    WORK.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)

    import torch
    if not torch.cuda.is_available():
        raise RuntimeError("A CUDA GPU is required. Select T4/L4/A100.")
    log("GPU: " + torch.cuda.get_device_name(0))

    tala_img = fetch_tala_image(WORK / "inputs" / "tala_front_apose.jpg")
    blender = install_blender()

    if not TRIPOSR.exists():
        run(["git", "clone", "--depth", "1", "https://github.com/VAST-AI-Research/TripoSR.git", str(TRIPOSR)])
    bake_py = TRIPOSR / "tsr" / "bake_texture.py"
    bake_src = bake_py.read_text(encoding="utf-8")
    x11_call = "moderngl.create_context(standalone=True)"
    egl_call = "moderngl.create_context(standalone=True, backend='egl')"
    if x11_call in bake_src:
        bake_src = bake_src.replace(x11_call, egl_call)
    cpu_positions = "positions = torch.tensor(positions_texture.reshape(-1, 4)[:, :-1])"
    gpu_positions = "positions = torch.as_tensor(positions_texture.reshape(-1, 4)[:, :-1], device=scene_code.device, dtype=scene_code.dtype)"
    if cpu_positions in bake_src:
        bake_src = bake_src.replace(cpu_positions, gpu_positions)
    cpu_colors = 'queried_grid["color"].numpy()'
    safe_colors = 'queried_grid["color"].detach().float().cpu().numpy()'
    if cpu_colors in bake_src:
        bake_src = bake_src.replace(cpu_colors, safe_colors)
    bake_py.write_text(bake_src, encoding="utf-8")
    os.environ.setdefault("EGL_PLATFORM", "surfaceless")

    run([sys.executable, "-m", "pip", "install", "-q", "--upgrade", "setuptools"])
    requirements = (TRIPOSR / "requirements.txt").read_text(encoding="utf-8").splitlines()
    requirements = [
        line for line in requirements
        if not line.strip().startswith("git+https://github.com/tatsy/torchmcubes")
        and not line.strip().startswith("Pillow==")
        and not line.strip().startswith("xatlas==")
        and line.strip() != "rembg"
        and line.strip() != "gradio"
    ]
    run([sys.executable, "-m", "pip", "install", "-q", "Pillow>=11.0,<13", "xatlas>=0.0.11"])
    filtered_req = WORK / "triposr-req.txt"
    filtered_req.write_text("\n".join(requirements) + "\n", encoding="utf-8")
    run([sys.executable, "-m", "pip", "install", "-q", "-r", str(filtered_req)])
    run([sys.executable, "-m", "pip", "install", "-q", "--upgrade", "rembg[cpu]>=2.0.87", "Pillow>=11.0,<13.0"])
    run([sys.executable, "-m", "pip", "install", "-q", "cmake>=3.24", "ninja", "scikit-build-core>=1.0", "pybind11>=2.10"])
    run([sys.executable, "-m", "pip", "install", "-q", "--no-build-isolation", "git+https://github.com/tatsy/torchmcubes.git"])

    obj, texture = run_triposr(tala_img, WORK / "triposr_tala")
    source_glb = OUT / "Tala_textured_unrigged.glb"
    source_blend = OUT / "Tala_textured_unrigged.blend"
    attach_texture_and_export_obj(obj, texture, source_glb, source_blend, blender)

    rigged_fbx = OUT / "Tala_SMPL22_rigged.fbx"
    motius_meta = rig_with_motius(source_glb, rigged_fbx, blender)

    rigged_glb = OUT / "Tala_SMPL22_rigged.glb"
    rigged_blend = OUT / "Tala_SMPL22_rigged.blend"
    preview_png = OUT / "Tala_preview.png"
    qa_json = OUT / "Tala_qa.json"
    qa = postprocess_fbx(rigged_fbx, texture, rigged_glb, rigged_blend, preview_png, qa_json, blender)

    bundle = WORK / "Tala_3D_Rigged_Bundle.zip"
    with zipfile.ZipFile(bundle, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for p in [rigged_glb, rigged_fbx, rigged_blend, preview_png, qa_json]:
            z.write(p, arcname=p.name)

    tag = "tala-3d-" + datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    release = publish_release([rigged_glb, rigged_fbx, rigged_blend, preview_png, qa_json, bundle], tag)
    log("TALA_3D_RELEASE_JSON=" + json.dumps({
        "elapsed_seconds": round(time.time() - start, 2),
        "release": release,
        "qa": qa,
        "motius": motius_meta,
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
