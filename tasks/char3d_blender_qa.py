import bpy
import json
import math
import sys
from pathlib import Path
import numpy as np
from mathutils import Vector

args = sys.argv[sys.argv.index("--") + 1:]
mode = args[0]

if mode == "raw_glb":
    obj_path, tex_path, glb_path = args[1:]
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)
    if hasattr(bpy.ops.wm, "obj_import"):
        bpy.ops.wm.obj_import(filepath=obj_path)
    else:
        bpy.ops.import_scene.obj(filepath=obj_path)
    meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
    if not meshes:
        raise RuntimeError("No mesh imported from OBJ.")
    img = bpy.data.images.load(tex_path, check_existing=True)
    mat = bpy.data.materials.new("Character_Albedo")
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    tex = mat.node_tree.nodes.new("ShaderNodeTexImage")
    tex.image = img
    mat.node_tree.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    for obj in meshes:
        if len(obj.data.uv_layers) == 0:
            bpy.context.view_layer.objects.active = obj
            bpy.ops.object.mode_set(mode="EDIT")
            bpy.ops.mesh.select_all(action="SELECT")
            bpy.ops.uv.smart_project(island_margin=0.02)
            bpy.ops.object.mode_set(mode="OBJECT")
        obj.data.materials.clear()
        obj.data.materials.append(mat)
        for poly in obj.data.polygons:
            poly.material_index = 0
    bpy.ops.export_scene.gltf(
        filepath=glb_path,
        export_format="GLB",
        export_materials="EXPORT",
        export_image_format="AUTO",
        export_skins=True,
        export_animations=False,
    )
    print("RAW_GLB_EXPORT_OK")

elif mode == "qa_rig":
    fbx, tex_path, out_glb, out_blend, preview_dir, qa_path = args[1:]
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)
    bpy.ops.import_scene.fbx(filepath=fbx)
    scene = bpy.context.scene
    meshes = [o for o in scene.objects if o.type == "MESH"]
    rigs = [o for o in scene.objects if o.type == "ARMATURE"]
    if not meshes:
        raise RuntimeError("Rigged FBX has no mesh.")
    if not rigs:
        raise RuntimeError("Rigged FBX has no armature.")
    rig = rigs[0]
    img = None
    if tex_path and tex_path != "NONE" and Path(tex_path).is_file():
        img = bpy.data.images.load(tex_path, check_existing=True)
        mat = bpy.data.materials.new("Character_Baked_Albedo")
        mat.use_nodes = True
        bsdf = mat.node_tree.nodes.get("Principled BSDF")
        tex = mat.node_tree.nodes.new("ShaderNodeTexImage")
        tex.image = img
        mat.node_tree.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
        for obj in meshes:
            if len(obj.data.uv_layers) == 0:
                bpy.context.view_layer.objects.active = obj
                bpy.ops.object.mode_set(mode="EDIT")
                bpy.ops.mesh.select_all(action="SELECT")
                bpy.ops.uv.smart_project(island_margin=0.02)
                bpy.ops.object.mode_set(mode="OBJECT")
            obj.data.materials.clear()
            obj.data.materials.append(mat)
            for poly in obj.data.polygons:
                poly.material_index = 0
        img.pack()
    for obj in meshes:
        if not any(m.type == "ARMATURE" for m in obj.modifiers):
            raise RuntimeError(f"Mesh {obj.name} is missing Armature modifier.")
    bones = list(rig.data.bones.keys())
    required = [
        "Pelvis", "L_Hip", "R_Hip", "Spine1", "Spine2", "Neck", "Head",
        "L_Shoulder", "R_Shoulder", "L_Elbow", "R_Elbow", "L_Wrist", "R_Wrist",
        "L_Knee", "R_Knee", "L_Ankle", "R_Ankle",
    ]
    missing = [n for n in required if n not in bones]
    if missing:
        raise RuntimeError("Missing required bones: " + ", ".join(missing))
    weighted_vertices = 0
    total_vertices = 0
    max_influences = 0
    has_nan = False
    for obj in meshes:
        vg = {g.index: g.name for g in obj.vertex_groups}
        for v in obj.data.vertices:
            if not all(math.isfinite(c) for c in v.co):
                has_nan = True
            total_vertices += 1
            inf = [item.weight for item in v.groups if item.group in vg and item.weight > 1e-5]
            if inf:
                weighted_vertices += 1
            max_influences = max(max_influences, len(inf))
    if has_nan:
        raise RuntimeError("NaN/Inf detected in rigged mesh.")
    if total_vertices == 0 or (weighted_vertices / total_vertices) < 0.90:
        raise RuntimeError(f"Insufficient skin weights: {weighted_vertices}/{total_vertices}")
    scene.frame_set(1)
    bpy.context.view_layer.update()

    def sample_verts():
        dg = bpy.context.evaluated_depsgraph_get()
        out = {}
        for obj in meshes:
            eo = obj.evaluated_get(dg)
            vs = eo.data.vertices
            step = max(1, len(vs) // 2000)
            out[obj.name] = np.asarray(
                [tuple(eo.matrix_world @ vs[i].co) for i in range(0, len(vs), step)],
                dtype=np.float64,
            )
        return out

    base = sample_verts()
    deform_delta = 0.0
    for bname in ("L_Elbow", "L_Shoulder"):
        if bname not in rig.pose.bones:
            continue
        pb = rig.pose.bones[bname]
        pb.rotation_mode = "XYZ"
        for axis in (0, 2):
            pb.rotation_euler = (0.0, 0.0, 0.0)
            pb.rotation_euler[axis] = math.radians(20.0)
            bpy.context.view_layer.update()
            moved = sample_verts()
            d = max(float(np.linalg.norm(moved[k] - base[k], axis=1).max()) for k in base)
            deform_delta = max(deform_delta, d)
            pb.rotation_euler = (0.0, 0.0, 0.0)
            bpy.context.view_layer.update()
    if deform_delta < 1e-5:
        raise RuntimeError("Deformation smoke test failed.")

    bpy.ops.wm.save_as_mainfile(filepath=out_blend)
    bpy.ops.export_scene.gltf(
        filepath=out_glb,
        export_format="GLB",
        export_skins=True,
        export_animations=False,
        export_materials="EXPORT",
        export_image_format="AUTO",
    )

    scene.render.engine = "BLENDER_EEVEE_NEXT"
    scene.render.resolution_x = 768
    scene.render.resolution_y = 1024
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.world.color = (0.14, 0.15, 0.18)
    all_pts = []
    for obj in meshes:
        all_pts.extend([obj.matrix_world @ Vector(c) for c in obj.bound_box])
    center = sum(all_pts, Vector()) / len(all_pts)
    height = max((max(p.z for p in all_pts) - min(p.z for p in all_pts)) * 1.22, 1.0)
    for loc, power, size in [((3, -4, 4), 900, 4), ((-3, -2, 2), 600, 3), ((0, 4, 3), 900, 3)]:
        ld = bpy.data.lights.new("Light", "AREA")
        lo = bpy.data.objects.new("Light", ld)
        scene.collection.objects.link(lo)
        lo.location = Vector(loc) + center
        ld.energy = power
        ld.shape = "DISK"
        ld.size = size
        lo.rotation_euler = (center - lo.location).to_track_quat("-Z", "Y").to_euler()
    cam_data = bpy.data.cameras.new("Cam")
    cam_data.type = "ORTHO"
    cam_data.ortho_scale = height
    cam = bpy.data.objects.new("Cam", cam_data)
    scene.collection.objects.link(cam)
    scene.camera = cam
    angles = {
        "preview_front.png": Vector((0, -5.5, 0.05)),
        "preview_side.png": Vector((5.5, 0, 0.05)),
        "preview_back.png": Vector((0, 5.5, 0.05)),
    }
    def safe_render(filepath):
        scene.render.filepath = filepath
        try:
            bpy.ops.render.render(write_still=True)
        except Exception as exc:
            print("Render fallback to CYCLES due to:", exc)
            scene.render.engine = "CYCLES"
            scene.cycles.device = "CPU"
            scene.cycles.samples = 24
            scene.cycles.use_denoising = False
            bpy.ops.render.render(write_still=True)

    for fname, offset in angles.items():
        cam.location = center + offset
        cam.rotation_euler = (center - cam.location).to_track_quat("-Z", "Y").to_euler()
        safe_render(str(Path(preview_dir) / fname))

    rig.show_in_front = True
    for obj in meshes:
        obj.display_type = "WIRE"
    cam.location = center + Vector((0, -5.5, 0.05))
    cam.rotation_euler = (center - cam.location).to_track_quat("-Z", "Y").to_euler()
    scene.render.engine = "BLENDER_WORKBENCH"
    scene.display.shading.light = "STUDIO"
    scene.display.shading.show_xray = True
    safe_render(str(Path(preview_dir) / "preview_rig_wireframe.png"))

    report = {
        "mesh_count": len(meshes),
        "armature_count": len(rigs),
        "bone_count": len(bones),
        "bone_names": bones,
        "missing_required_bones": missing,
        "vertex_count": total_vertices,
        "weighted_vertex_count": weighted_vertices,
        "weighted_vertex_ratio": round(weighted_vertices / max(1, total_vertices), 4),
        "max_vertex_influences": max_influences,
        "arm_deformation_delta": round(deform_delta, 5),
        "deformation_smoke_test": "passed",
        "nan_coordinates": has_nan,
        "texture_packed": bool(img.packed_file) if img else False,
    }
    Path(qa_path).write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("QA_REPORT_OK", json.dumps(report))
