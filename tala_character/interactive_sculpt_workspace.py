#!/usr/bin/env python3
"""Prepare a non-destructive Blender sculpt workspace for Tala in Google Colab."""
import bpy
import os
import sys
import math
from pathlib import Path
from mathutils import Euler, Vector

def args_after_separator():
    if "--" not in sys.argv:
        raise RuntimeError("Expected -- followed by --output and --references.")
    args = sys.argv[sys.argv.index("--") + 1:]
    result = {}
    i = 0
    while i < len(args):
        if args[i].startswith("--") and i + 1 < len(args):
            result[args[i][2:]] = args[i + 1]
            i += 2
        else:
            i += 1
    return result

args = args_after_separator()
output_path = Path(args["output"]).resolve()
refs_root = Path(args["references"]).resolve()
output_path.parent.mkdir(parents=True, exist_ok=True)

# Keep the source scene intact: add a dedicated reference collection and save a new file.
scene = bpy.context.scene
scene.unit_settings.system = "METRIC"
scene.render.film_transparent = False
scene["TALA_STUDIO_VERSION"] = "interactive-sculpt-setup-1.0"
scene["TALA_SOURCE_SCENE_PRESERVED"] = True

def get_or_create_collection(name):
    col = bpy.data.collections.get(name)
    if col is None:
        col = bpy.data.collections.new(name)
        scene.collection.children.link(col)
    elif col.name not in [c.name for c in scene.collection.children]:
        scene.collection.children.link(col)
    return col

refs_col = get_or_create_collection("TALA | Reference Images")
guide_col = get_or_create_collection("TALA | Sculpt Guides")
refs_col.hide_render = True
guide_col.hide_render = True

# Add original repository references as viewport-only image empties.
reference_specs = [
    ("TALA_REF | Full Body Front", refs_root / "tala_front_apose.jpg", (0.0, 0.28, 0.88), 1.72),
    ("TALA_REF | Identity", refs_root / "tala_identity_reference.webp", (1.38, 0.28, 1.15), 0.66),
    ("TALA_REF | Neutral Geometry", refs_root / "tala_neutral_geometry_reference.webp", (-1.38, 0.28, 1.15), 0.66),
]
for name, path, location, size in reference_specs:
    if not path.exists():
        print("REFERENCE_MISSING:", str(path))
        continue
    existing = bpy.data.objects.get(name)
    if existing:
        bpy.data.objects.remove(existing, do_unlink=True)
    image = bpy.data.images.load(str(path), check_existing=True)
    image.pack()
    obj = bpy.data.objects.new(name, None)
    obj.empty_display_type = "IMAGE"
    obj.data = image
    obj.empty_display_size = size
    obj.empty_image_depth = "BACK"
    obj.color[3] = 0.48
    obj.location = location
    obj.rotation_euler = (math.pi / 2.0, 0.0, 0.0)
    obj.hide_render = True
    refs_col.objects.link(obj)

# Identify the primary character mesh without renaming or deleting anything.
meshes = [o for o in scene.objects if o.type == "MESH"]
if not meshes:
    raise RuntimeError("The source .blend contains no mesh objects.")
primary = max(meshes, key=lambda obj: len(obj.data.vertices))
for obj in bpy.context.selected_objects:
    obj.select_set(False)
primary.select_set(True)
bpy.context.view_layer.objects.active = primary
primary["TALA_SCULPT_TARGET"] = True

# Keep the existing armature but make its current deformation state explicit.
armatures = [o for o in scene.objects if o.type == "ARMATURE"]
for arm in armatures:
    arm.show_in_front = True
    arm.display_type = "WIRE"

# Add a persistent in-file guide so the workflow remains documented with the project.
guide_text = bpy.data.texts.get("TALA | Sculpt Production Notes")
if guide_text is None:
    guide_text = bpy.data.texts.new("TALA | Sculpt Production Notes")
else:
    guide_text.clear()
guide_text.write("""TALA INTERACTIVE SCULPT WORKSPACE
================================

SOURCE
- This file is a new working copy. The original rigged .blend remains unchanged.
- Primary sculpt target is tagged TALA_SCULPT_TARGET.
- Repository references are packed into this .blend as viewport image empties.

SCULPT ORDER
1. Save a versioned copy before major edits.
2. Work in anatomical blockout: shoulder width and deltoid transition; rib cage and sternum; waist taper; pelvis/hip volume; thigh-to-knee-to-calf transitions.
3. Hands: palm mass first, then thumb saddle, five separated digits, three phalange segments, knuckles and nail plates. Check silhouette from front, side and 3/4.
4. Hair: scalp cap, bun mass matching the reference silhouette, then layered locks and fine flyaways. Avoid a single smooth helmet.
5. Clothing: separate shirt and trousers as independent meshes; establish thickness, seams, cuffs, folds and collision clearance.
6. Retopology: create deformation-friendly edge flow around shoulders, elbows, wrists, hips, knees, mouth and eyelids. Do not treat a high polygon count as topology quality.
7. Rig: preserve the existing body skeleton as a starting point only. Add facial controls, eyelid/jaw/lip controls, hand/finger bones, IK/FK limbs and tested skin weights.

VALIDATION
- Compare front, side and 3/4 silhouettes against the reference images.
- Test shoulder raise, arm cross, wrist rotation, finger curl, hip bend, knee bend and facial expressions.
- Inspect intersections, pinching, weight coverage and mesh normals.
- Do not label the character production-ready until deformation and visual review pass.
""")

# Set a useful front orthographic view in all available 3D viewports.
for screen in bpy.data.screens:
    for area in screen.areas:
        if area.type == "VIEW_3D":
            space = area.spaces.active
            space.region_3d.view_perspective = "ORTHO"
            space.region_3d.view_location = Vector((0.0, 0.0, 0.88))
            space.region_3d.view_distance = 3.4
            space.region_3d.view_rotation = Euler((math.pi / 2.0, 0.0, 0.0), "XYZ").to_quaternion()
            space.overlay.show_floor = True
            space.shading.type = "MATERIAL"

# Name the current workspace without destroying Blender's standard workspaces.
if bpy.context.workspace:
    bpy.context.workspace.name = "TALA | Sculpt Studio"

bpy.context.preferences.filepaths.save_version = 5
bpy.ops.wm.save_as_mainfile(filepath=str(output_path))
print("TALA_SCULPT_WORKSPACE_READY")
print("OUTPUT:", output_path)
print("PRIMARY_MESH:", primary.name, "VERTICES:", len(primary.data.vertices))
print("ARMATURES:", len(armatures), "MESH_OBJECTS:", len(meshes))
print("PACKED_REFERENCES:", [o.name for o in refs_col.objects])
