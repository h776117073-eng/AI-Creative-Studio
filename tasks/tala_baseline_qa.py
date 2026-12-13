#!/usr/bin/env python3
"""Read-only structural audit and multi-angle preview render for Tala's current BLEND."""
import bpy
import json
import math
import sys
from pathlib import Path
from mathutils import Vector

def parse_args():
    if "--" not in sys.argv:
        raise RuntimeError("Expected -- --out <directory>")
    args = sys.argv[sys.argv.index("--") + 1:]
    if len(args) != 2 or args[0] != "--out":
        raise RuntimeError("Usage: blender file.blend --python tala_baseline_qa.py -- --out DIR")
    return Path(args[1]).resolve()

out = parse_args()
out.mkdir(parents=True, exist_ok=True)
scene = bpy.context.scene
meshes = [o for o in scene.objects if o.type == "MESH"]
rigs = [o for o in scene.objects if o.type == "ARMATURE"]
if not meshes:
    raise RuntimeError("No mesh objects found in the source BLEND.")

def world_bounds(objects):
    pts = [o.matrix_world @ Vector(corner) for o in objects for corner in o.bound_box]
    return {"min": [min(p[i] for p in pts) for i in range(3)],
            "max": [max(p[i] for p in pts) for i in range(3)]}

bounds = world_bounds(meshes)
dims = [bounds["max"][i] - bounds["min"][i] for i in range(3)]
center = Vector([(bounds["max"][i] + bounds["min"][i]) * 0.5 for i in range(3)])
mesh_rows = []
total_vertices = total_faces = total_edges = weighted_vertices = max_influences = 0
material_names = set()
for obj in meshes:
    vcount, fcount, ecount = len(obj.data.vertices), len(obj.data.polygons), len(obj.data.edges)
    total_vertices += vcount
    total_faces += fcount
    total_edges += ecount
    groups = {g.index: g.name for g in obj.vertex_groups}
    weighted = local_max = 0
    for v in obj.data.vertices:
        inf = [g.weight for g in v.groups if g.group in groups and g.weight > 1e-5]
        weighted += bool(inf)
        local_max = max(local_max, len(inf))
    weighted_vertices += weighted
    max_influences = max(max_influences, local_max)
    material_names.update(m.name for m in obj.data.materials if m)
    mesh_rows.append({
        "name": obj.name, "vertices": vcount, "edges": ecount, "faces": fcount,
        "materials": [m.name if m else None for m in obj.data.materials],
        "uv_layers": [uv.name for uv in obj.data.uv_layers],
        "vertex_groups": len(obj.vertex_groups),
        "modifiers": [{"name": m.name, "type": m.type} for m in obj.modifiers],
        "armature_modifiers": sum(1 for m in obj.modifiers if m.type == "ARMATURE"),
        "shape_keys": list(obj.data.shape_keys.key_blocks.keys()) if obj.data.shape_keys else [],
        "weighted_vertices": int(weighted),
        "weighted_ratio": round(weighted / max(1, vcount), 6),
        "max_influences": local_max,
    })

report = {
    "audit_version": "1.0", "blender_version": bpy.app.version_string,
    "source_file": bpy.data.filepath, "scene": scene.name,
    "render_engine_original": scene.render.engine, "object_count": len(scene.objects),
    "mesh_count": len(meshes), "armature_count": len(rigs),
    "total_vertices": total_vertices, "total_edges": total_edges, "total_faces": total_faces,
    "bounds": bounds, "dimensions": [round(v, 5) for v in dims],
    "materials": sorted(material_names),
    "armatures": [{"name": r.name, "bone_count": len(r.data.bones),
                   "bones": [b.name for b in r.data.bones]} for r in rigs],
    "mesh_objects": mesh_rows, "weighted_vertices": weighted_vertices,
    "weighted_ratio": round(weighted_vertices / max(1, total_vertices), 6),
    "max_vertex_influences": max_influences,
}
(out / "tala_baseline_audit.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

# Add only temporary QA cameras; do not save or overwrite the source scene.
cam_data = bpy.data.cameras.new("TALA_QA_Camera")
cam = bpy.data.objects.new("TALA_QA_Camera", cam_data)
scene.collection.objects.link(cam)
cam.data.type = "ORTHO"
cam.data.ortho_scale = max(dims[2] * 1.28, dims[0] * 1.55, dims[1] * 1.55, 1.0)
scene.camera = cam
scene.render.engine = "BLENDER_WORKBENCH"
scene.render.resolution_x, scene.render.resolution_y = 720, 900
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = "PNG"
scene.render.image_settings.color_mode = "RGBA"
scene.display.shading.light = "STUDIO"
scene.display.shading.studiolight_rotate_z = math.radians(25)
scene.display.shading.color_type = "MATERIAL"
scene.display.shading.background_type = "WORLD"
scene.display.shading.show_shadows = True
scene.display.shading.show_cavity = True
scene.display.shading.cavity_type = "BOTH"
scene.display.shading.curvature_ridge_factor = 1.25
scene.display.shading.curvature_valley_factor = 1.1
scene.display.shading.show_specular_highlight = True
scene.world.color = (0.055, 0.055, 0.065)

views = {
    "front": Vector((0.0, -1.0, 0.0)),
    "side": Vector((1.0, 0.0, 0.0)),
    "back": Vector((0.0, 1.0, 0.0)),
    "three_quarter": Vector((1.0, -1.0, 0.0)).normalized(),
}
distance = max(dims) * 3.5 + 2.0
for name, direction in views.items():
    cam.location = center + direction * distance
    cam.rotation_euler = (center - cam.location).to_track_quat("-Z", "Y").to_euler()
    scene.render.filepath = str(out / f"preview_{name}.png")
    bpy.ops.render.render(write_still=True)

face_candidates = [o for o in meshes if any(k in o.name.lower() for k in ("head", "face"))]
if face_candidates:
    face_pts = [o.matrix_world @ Vector(c) for o in face_candidates for c in o.bound_box]
    face_center = sum(face_pts, Vector()) / len(face_pts)
    face_size = max(max(p.z for p in face_pts) - min(p.z for p in face_pts), 0.25)
    cam.data.ortho_scale = face_size * 1.8
    cam.location = face_center + Vector((0, -1, 0)) * face_size * 3
    cam.rotation_euler = (face_center - cam.location).to_track_quat("-Z", "Y").to_euler()
    scene.render.filepath = str(out / "preview_face.png")
    bpy.ops.render.render(write_still=True)

print("TALA_BASELINE_AUDIT_OK")
print(json.dumps({k: report[k] for k in ("blender_version","mesh_count","armature_count","total_vertices","total_faces","weighted_ratio","max_vertex_influences")}, ensure_ascii=False))
