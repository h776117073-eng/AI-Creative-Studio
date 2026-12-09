#!/usr/bin/env python3
"""Tala-only Colab build using the repo's TripoSR + Blender + Motius pipeline.
Neutral pose drives geometry; original seated artwork is retained as identity reference.
This task is executed by Colab CLI in a notebook kernel, so it must not depend on __file__.
"""
from pathlib import Path
import subprocess

ROOT = Path("/content/AI-Creative-Studio")
if not (ROOT / "tasks" / "build_character_assets.py").is_file():
    ROOT.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["git", "clone", "--depth", "1", "https://github.com/h776117073-eng/AI-Creative-Studio.git", str(ROOT)],
        check=True
    )
source_path = ROOT / "tasks" / "build_character_assets.py"
source = source_path.read_text(encoding="utf-8")

def replace_once(old: str, new: str, label: str):
    global source
    if old not in source:
        raise RuntimeError(f"Tala adaptation failed: missing source marker: {label}")
    source = source.replace(old, new, 1)

replace_once(
    'import requests\n',
    '''import requests

def download_reference(url: str, path: pathlib.Path) -> None:
    response = requests.get(url, timeout=(30, 180))
    response.raise_for_status()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(response.content)
    from PIL import Image
    with Image.open(path) as im:
        im.verify()
    log(f"Tala reference verified: {path.name} ({path.stat().st_size} bytes)")
''',
    "requests import")
replace_once(
    '    decode_secret("CHAR_01_IMAGE_B64",inputs/"char_01.jpg")\n    decode_secret("CHAR_02_IMAGE_B64",inputs/"char_02.jpg")',
    '''    ref_base = "https://raw.githubusercontent.com/h776117073-eng/AI-Creative-Studio/main/assets/tala_character_references"
    download_reference(ref_base + "/tala_neutral_geometry_reference.webp", inputs/"tala_neutral_geometry_reference.webp")
    download_reference(ref_base + "/tala_identity_reference.webp", inputs/"tala_identity_reference.webp")''',
    "legacy private images")
replace_once(
    '''    names=[
        ("CHAR_01","Character 01 — black suit and red tie",inputs/"char_01.jpg"),
        ("CHAR_02","Character 02 — sage sweatshirt and dark trousers",inputs/"char_02.jpg"),
    ]''',
    '''    names=[
        ("TALA", "Tala — neutral separated-limb geometry, seated original art retained as identity reference", inputs/"tala_neutral_geometry_reference.webp"),
    ]''',
    "two-character worklist")
replace_once(
    '"Two single-image reconstructed character models with baked albedo textures, "',
    '"One Tala single-image reconstructed character model with baked albedo texture, "',
    "release description")
replace_once(
    '''        {"character_id":"CHAR_01","asset":"CHAR_01/CHAR_01_SMPL22_rigged.glb","armature":"Motius_SMPL22_Rig"},
        {"character_id":"CHAR_02","asset":"CHAR_02/CHAR_02_SMPL22_rigged.glb","armature":"Motius_SMPL22_Rig"}''',
    '''        {"character_id":"TALA","asset":"TALA/TALA_SMPL22_rigged.glb","armature":"Motius_SMPL22_Rig"}''',
    "integration character list")
replace_once(
    'OUT/cid/(cid+"_SMPL22_rigged.glb") for cid in ["CHAR_01","CHAR_02"]',
    'OUT/cid/(cid+"_SMPL22_rigged.glb") for cid in ["TALA"]',
    "release model list")
replace_once(
    'OUT/cid/(cid+"_preview.png") for cid in ["CHAR_01","CHAR_02"]',
    'OUT/cid/(cid+"_preview.png") for cid in ["TALA"]',
    "release preview list")
replace_once(
    'bpy.ops.render.render(write_still=True)\nreport={"mesh_count":len(meshes)',
    '''preview_base=Path(preview)
for view_name, offset in [("front",Vector((0,-5.5,0.1))), ("side",Vector((5.5,0,0.1))), ("back",Vector((0,5.5,0.1)))]:
    cam.location=center+offset
    cam.rotation_euler=(center-cam.location).to_track_quat("-Z","Y").to_euler()
    scene.render.filepath=str(preview_base if view_name=="front" else preview_base.with_name(preview_base.stem+"_"+view_name+preview_base.suffix))
    bpy.ops.render.render(write_still=True)
report={"mesh_count":len(meshes)''',
    "front-side-back preview")
replace_once(
    '        qa=postprocess_fbx(rigged_fbx,texture,rigged_glb,blend,preview,qa_file,blender)\n',
    '''        qa=postprocess_fbx(rigged_fbx,texture,rigged_glb,blend,preview,qa_file,blender)
        import trimesh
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
''',
    "strict mesh topology QA")
replace_once(
    '    (OUT/"quality_report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")',
    '''    report["identity_reference"] = {
        "file": "tala_identity_reference.webp",
        "sha256": hashlib.sha256((inputs/"tala_identity_reference.webp").read_bytes()).hexdigest(),
        "purpose": "original seated artwork retained as identity reference; neutral pose alone drives geometry",
        "visual_match_status": "requires visual review; not automatically approved"
    }
    (OUT/"quality_report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")''',
    "identity reference report")
source = source.replace('"draft": False, "prerelease": False', '"draft": True, "prerelease": True')
source = source.replace('"Rigged 3D character assets — " + tag', '"Tala 3D candidate — pending visual approval — " + tag')
source = source.replace('tag="character-assets-"+datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")',
                        'tag="tala-3d-candidate-"+datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")')
replace_once(
    'OUT/cid/(cid+"_preview.png") for cid in ["TALA"]]+[\n        OUT/"quality_report.json"',
    'OUT/cid/(cid+"_preview.png") for cid in ["TALA"]]+[\n        OUT/"TALA"/"TALA_preview_side.png",OUT/"TALA"/"TALA_preview_back.png"]+[\n        OUT/"quality_report.json"',
    "side and back release assets")

exec(compile(source, str(source_path), "exec"), {"__name__":"__main__", "__file__":str(source_path)})
