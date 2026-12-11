import bpy
import bmesh
import math
import json
import os
import random
from mathutils import Vector, Matrix, Euler

import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_tala_character as base

SPEC = base.SPEC
JOINTS = base.JOINTS
POSE_TESTS = base.POSE_TESTS


# ==============================================================================
# 1. PROCEDURAL MATERIALS (ZERO IMAGE PASTING - 100% NODE-GENERATED)
# ==============================================================================

def build_matched_materials():
    mats = base.build_materials()

    # Override / enhance Skin with micro-pore bump + soft warmth
    skin = mats["Skin"]
    nt = skin.node_tree
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Base Color"].default_value = (0.89, 0.67, 0.52, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.44
    if "Subsurface Weight" in bsdf.inputs:
        bsdf.inputs["Subsurface Weight"].default_value = 0.25
    tex_coord = nt.nodes.new("ShaderNodeTexCoord")
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 280.0
    noise.inputs["Detail"].default_value = 8.0
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.025
    bump.inputs["Distance"].default_value = 0.001
    nt.links.new(tex_coord.outputs["Object"], noise.inputs["Vector"])
    nt.links.new(noise.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])

    # Warm chestnut-brown hair with directional procedural strand highlights
    hair = mats["Hair"]
    h_nt = hair.node_tree
    h_bsdf = next(n for n in h_nt.nodes if n.type == "BSDF_PRINCIPLED")
    h_bsdf.inputs["Roughness"].default_value = 0.34
    h_tc = h_nt.nodes.new("ShaderNodeTexCoord")
    h_map = h_nt.nodes.new("ShaderNodeMapping")
    h_map.inputs["Scale"].default_value = (12.0, 12.0, 2.5)
    h_noise = h_nt.nodes.new("ShaderNodeTexNoise")
    h_noise.inputs["Scale"].default_value = 18.0
    h_noise.inputs["Detail"].default_value = 8.0
    h_ramp = h_nt.nodes.new("ShaderNodeValToRGB")
    h_ramp.color_ramp.elements[0].position = 0.28
    h_ramp.color_ramp.elements[0].color = (0.12, 0.045, 0.018, 1.0)
    h_ramp.color_ramp.elements[1].position = 0.74
    h_ramp.color_ramp.elements[1].color = (0.44, 0.20, 0.09, 1.0)
    h_nt.links.new(h_tc.outputs["Object"], h_map.inputs["Vector"])
    h_nt.links.new(h_map.outputs["Vector"], h_noise.inputs["Vector"])
    h_nt.links.new(h_noise.outputs["Fac"], h_ramp.inputs["Fac"])
    h_nt.links.new(h_ramp.outputs["Color"], h_bsdf.inputs["Base Color"])

    # Warm coffee-brown lips
    lips = mats["Lips"]
    l_bsdf = next(n for n in lips.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    l_bsdf.inputs["Base Color"].default_value = (0.50, 0.19, 0.13, 1.0)
    l_bsdf.inputs["Roughness"].default_value = 0.32

    # Helper for clean procedural materials
    def make_mat(name, color, roughness=0.5, metallic=0.0, bump_scale=0.0, bump_strength=0.0):
        if name in bpy.data.materials:
            m = bpy.data.materials[name]
        else:
            m = bpy.data.materials.new(name=name)
        m.use_nodes = True
        m.node_tree.nodes.clear()
        out = m.node_tree.nodes.new("ShaderNodeOutputMaterial")
        p = m.node_tree.nodes.new("ShaderNodeBsdfPrincipled")
        p.inputs["Base Color"].default_value = color
        p.inputs["Roughness"].default_value = roughness
        p.inputs["Metallic"].default_value = metallic
        m.node_tree.links.new(p.outputs["BSDF"], out.inputs["Surface"])
        if bump_scale > 0.0 and bump_strength > 0.0:
            tc = m.node_tree.nodes.new("ShaderNodeTexCoord")
            wv = m.node_tree.nodes.new("ShaderNodeTexWave")
            wv.wave_type = "BANDS"
            wv.inputs["Scale"].default_value = bump_scale
            wv.inputs["Distortion"].default_value = 1.5
            bmp = m.node_tree.nodes.new("ShaderNodeBump")
            bmp.inputs["Strength"].default_value = bump_strength
            bmp.inputs["Distance"].default_value = 0.002
            m.node_tree.links.new(tc.outputs["Object"], wv.inputs["Vector"])
            m.node_tree.links.new(wv.outputs["Fac"], bmp.inputs["Height"])
            m.node_tree.links.new(bmp.outputs["Normal"], p.inputs["Normal"])
        return m

    mats["Freckles"] = make_mat("Tala_Freckles", (0.48, 0.22, 0.11, 1.0), roughness=0.55)
    mats["Catchlight"] = make_mat("Tala_Catchlight", (1.0, 1.0, 1.0, 1.0), roughness=0.04)
    mats["Teeth"] = make_mat("Tala_Teeth", (0.96, 0.95, 0.92, 1.0), roughness=0.20)
    mats["Tongue"] = make_mat("Tala_Tongue", (0.72, 0.30, 0.30, 1.0), roughness=0.45)
    mats["Inner_Mouth"] = make_mat("Tala_Inner_Mouth", (0.18, 0.05, 0.05, 1.0), roughness=0.80)
    mats["Shirt_White"] = make_mat("Tala_Shirt_White", (0.94, 0.92, 0.90, 1.0), roughness=0.82, bump_scale=190.0, bump_strength=0.035)
    mats["Tank_Dark"] = make_mat("Tala_Tank_Dark", (0.14, 0.11, 0.10, 1.0), roughness=0.78)
    mats["Text_Coffee"] = make_mat("Tala_Text_Coffee", (0.06, 0.055, 0.055, 1.0), roughness=0.52)
    mats["Pants_Coffee"] = make_mat("Tala_Pants_Coffee", (0.44, 0.23, 0.125, 1.0), roughness=0.85, bump_scale=130.0, bump_strength=0.05)
    mats["Drawstring_White"] = make_mat("Tala_Drawstring_White", (0.90, 0.88, 0.85, 1.0), roughness=0.72)
    mats["Sneaker_White"] = make_mat("Tala_Sneaker_White", (0.95, 0.94, 0.93, 1.0), roughness=0.42, bump_scale=95.0, bump_strength=0.025)
    mats["Sneaker_Sole"] = make_mat("Tala_Sneaker_Sole", (0.89, 0.87, 0.84, 1.0), roughness=0.62)
    mats["Bead_Black"] = make_mat("Tala_Bead_Black", (0.035, 0.03, 0.03, 1.0), roughness=0.20)
    mats["Nail"] = make_mat("Tala_Nail", (0.89, 0.69, 0.61, 1.0), roughness=0.24)
    return mats


def _remove_objects_by_prefix(clean_objs, prefixes):
    to_remove = [k for k in list(clean_objs.keys()) if any(k.startswith(p) for p in prefixes)]
    for k in to_remove:
        obj = clean_objs.pop(k, None)
        if obj and obj.name in bpy.data.objects:
            bpy.data.objects.remove(obj, do_unlink=True)


def _add_tube_from_points(name, pts, radii, mat, col, segs=12):
    rings = []
    for i, p in enumerate(pts):
        if i == 0:
            d = (pts[1] - pts[0]).normalized()
        elif i == len(pts) - 1:
            d = (pts[-1] - pts[-2]).normalized()
        else:
            d = (pts[i + 1] - pts[i - 1]).normalized()
        rot = base._rot_from_dir(d)
        r = radii[i]
        rings.append((p, r, r * 0.85, rot, segs))
    obj = base.create_loft_tube(name, rings, mat, cap_start=True, cap_end=True)
    base.link_to_collection(obj, col)
    return obj


# ==============================================================================
# 2. STEP 1: MODIFY HAIR (HIGH MESSY TOP-KNOT BUN + WISPY BANGS, NO LONG BACK HAIR)
# ==============================================================================
def modify_hair(clean_objs, mats, col):
    _remove_objects_by_prefix(clean_objs, ("Tala_Hair",))

    # 1. Fitted cranial hair cap (hugs scalp, stops cleanly at nape z=1.45)
    cap_rings = [
        ((0.0, 0.025, 1.448), 0.072, 0.068, None, 28),
        ((0.0, 0.014, 1.495), 0.106, 0.100, None, 28),
        ((0.0, 0.004, 1.545), 0.118, 0.114, None, 28),
        ((0.0, 0.004, 1.588), 0.104, 0.106, None, 28),
        ((0.0, 0.006, 1.622), 0.068, 0.070, None, 28),
    ]
    cap = base.create_loft_tube("Tala_Hair_Cap", cap_rings, mats["Hair"])
    base.link_to_collection(cap, col)
    clean_objs["Tala_Hair_Cap"] = cap

    # 2. High Messy Top-Knot Bun on crown (6 intertwined twisted hair coils + core)
    bun_center = Vector((0.0, 0.012, 1.668))
    for bi in range(6):
        ang_offset = bi * (math.pi / 3.0)
        pts = []
        rads = []
        steps = 20
        for s in range(steps + 1):
            t = s / steps
            theta = ang_offset + t * math.pi * 2.25
            rad_ring = 0.056 + 0.016 * math.sin(t * math.pi * 2.0)
            z_off = 0.042 * math.sin(t * math.pi * 2.0 + bi * 0.7) + 0.008 * bi
            pts.append(Vector((
                bun_center.x + rad_ring * math.cos(theta),
                bun_center.y + rad_ring * math.sin(theta) * 0.94,
                bun_center.z + z_off,
            )))
            rads.append(0.018 * (0.75 + 0.35 * math.sin(t * math.pi)))
        coil = _add_tube_from_points(f"Tala_Hair_BunCoil_{bi}", pts, rads, mats["Hair"], col, segs=10)
        clean_objs[coil.name] = coil

    bpy.ops.mesh.primitive_uv_sphere_add(segments=24, ring_count=16, radius=0.068, location=(0.0, 0.012, 1.668))
    bun_core = bpy.context.active_object
    bun_core.name = "Tala_Hair_BunCore"
    bun_core.scale = (1.08, 1.00, 0.88)
    bun_core.data.materials.append(mats["Hair"])
    bpy.ops.object.shade_smooth()
    base.link_to_collection(bun_core, col)
    clean_objs["Tala_Hair_BunCore"] = bun_core

    # 3. Sweeping Forehead Bangs & Side Wispy Strands (asymmetric front lock + cheek tendrils)
    strand_specs = [
        # Sweeping asymmetric front bang locks (characteristic diagonal swoosh across forehead)
        ("Tala_Hair_Bang_MainL", [Vector((0.036, -0.048, 1.615)), Vector((-0.014, -0.098, 1.582)), Vector((-0.068, -0.104, 1.542)), Vector((-0.104, -0.070, 1.494))], [0.025, 0.027, 0.020, 0.009]),
        ("Tala_Hair_Bang_SubL", [Vector((0.022, -0.056, 1.610)), Vector((-0.028, -0.102, 1.572)), Vector((-0.082, -0.098, 1.525)), Vector((-0.112, -0.058, 1.472))], [0.018, 0.020, 0.014, 0.006]),
        ("Tala_Hair_Bang_MainR", [Vector((-0.022, -0.054, 1.614)), Vector((0.028, -0.098, 1.580)), Vector((0.078, -0.100, 1.536)), Vector((0.108, -0.060, 1.488))], [0.022, 0.024, 0.018, 0.008]),
        ("Tala_Hair_Bang_SubR", [Vector((0.005, -0.062, 1.608)), Vector((0.052, -0.096, 1.564)), Vector((0.096, -0.084, 1.512)), Vector((0.114, -0.048, 1.462))], [0.015, 0.016, 0.011, 0.005]),
        # Face-framing loose side tendrils (left & right down past jawline)
        ("Tala_Hair_Tendril_L1", [Vector((0.090, -0.040, 1.572)), Vector((0.116, -0.048, 1.512)), Vector((0.108, -0.042, 1.448)), Vector((0.084, -0.032, 1.392))], [0.015, 0.016, 0.011, 0.004]),
        ("Tala_Hair_Tendril_R1", [Vector((-0.090, -0.040, 1.572)), Vector((-0.116, -0.048, 1.512)), Vector((-0.108, -0.042, 1.448)), Vector((-0.084, -0.032, 1.392))], [0.015, 0.016, 0.011, 0.004]),
        ("Tala_Hair_Tendril_L2", [Vector((0.100, 0.006, 1.545)), Vector((0.120, -0.004, 1.478)), Vector((0.102, -0.014, 1.412)), Vector((0.080, -0.012, 1.368))], [0.012, 0.014, 0.009, 0.003]),
        ("Tala_Hair_Tendril_R2", [Vector((-0.100, 0.006, 1.545)), Vector((-0.120, -0.004, 1.478)), Vector((-0.102, -0.014, 1.412)), Vector((-0.080, -0.012, 1.368))], [0.012, 0.014, 0.009, 0.003]),
        # Loose messy flyaway curls around the bun
        ("Tala_Hair_Flyaway_1", [Vector((0.040, 0.010, 1.712)), Vector((0.078, -0.012, 1.726)), Vector((0.092, -0.025, 1.685))], [0.007, 0.005, 0.002]),
        ("Tala_Hair_Flyaway_2", [Vector((-0.044, 0.015, 1.710)), Vector((-0.080, -0.008, 1.722)), Vector((-0.090, -0.022, 1.678))], [0.007, 0.005, 0.002]),
        ("Tala_Hair_Flyaway_3", [Vector((0.010, 0.032, 1.718)), Vector((0.032, 0.056, 1.735)), Vector((0.054, 0.048, 1.698))], [0.006, 0.004, 0.002]),
    ]
    for sname, pts, rads in strand_specs:
        sobj = _add_tube_from_points(sname, pts, rads, mats["Hair"], col, segs=10)
        clean_objs[sobj.name] = sobj

    return clean_objs


# ==============================================================================
# 3. STEP 2: MODIFY FACE (ROUND FACE, LARGE EYES, LASHES, FULL LIPS, FRECKLES)
# ==============================================================================
def modify_face(clean_objs, mats, col):
    _remove_objects_by_prefix(
        clean_objs,
        ("Tala_Head", "Tala_Ear_", "Tala_Cheek_", "Tala_Nose", "Tala_Nostril_",
         "Tala_Lip_", "Tala_Teeth_", "Tala_Tongue", "Tala_Inner_Mouth",
         "Tala_Eye_", "Tala_Eyelid_", "Tala_Eyelashes_", "Tala_Eyeliner_", "Tala_Eyebrow_", "Tala_Freckle")
    )

    # Round soft face (exact 22 cm height: z=1.400 to z=1.620)
    head_rings = [
        ((0.0, -0.010, 1.400), 0.038, 0.042, None, 36),  # Soft rounded chin
        ((0.0, -0.018, 1.425), 0.072, 0.076, None, 36),  # Jaw / lower cheek
        ((0.0, -0.015, 1.462), 0.097, 0.096, None, 36),  # Full cheeks
        ((0.0, -0.009, 1.502), 0.105, 0.102, None, 36),  # Eye level
        ((0.0, -0.003, 1.546), 0.103, 0.104, None, 36),  # Forehead
        ((0.0, 0.004, 1.586), 0.088, 0.094, None, 36),   # Upper cranium
        ((0.0, 0.006, 1.613), 0.048, 0.052, None, 36),   # Crown
        ((0.0, 0.006, 1.620), 0.010, 0.012, None, 36),   # Exact 1.620m top
    ]
    head = base.create_loft_tube("Tala_Head", head_rings, mats["Skin"])
    base.link_to_collection(head, col)
    clean_objs["Tala_Head"] = head

    # Ears + Rosy Cheeks + Large Expressive Eyes + Eyeliner + Individual Lashes & Brows
    for side, sx in [("L", 1.0), ("R", -1.0)]:
        bpy.ops.mesh.primitive_uv_sphere_add(segments=16, ring_count=12, radius=0.022, location=(sx * 0.104, 0.008, 1.494))
        ear = bpy.context.active_object
        ear.name = f"Tala_Ear_{side}"
        ear.scale = (0.42, 0.76, 1.12)
        ear.data.materials.append(mats["Skin"])
        bpy.ops.object.shade_smooth()
        base.link_to_collection(ear, col)
        clean_objs[ear.name] = ear

        bpy.ops.mesh.primitive_uv_sphere_add(segments=16, ring_count=12, radius=0.030, location=(sx * 0.050, -0.094, 1.472))
        chk = bpy.context.active_object
        chk.name = f"Tala_Cheek_{side}"
        chk.scale = (1.12, 0.30, 0.72)
        chk.data.materials.append(mats["Cheeks"])
        bpy.ops.object.shade_smooth()
        base.link_to_collection(chk, col)
        clean_objs[chk.name] = chk

        # Large wide warm-brown eyes
        ex, ey, ez = sx * 0.040, -0.088, 1.504
        bpy.ops.mesh.primitive_uv_sphere_add(segments=28, ring_count=18, radius=0.0268, location=(ex, ey, ez))
        scl = bpy.context.active_object
        scl.name = f"Tala_Eye_Sclera_{side}"
        scl.scale = (1.08, 0.72, 1.08)
        scl.data.materials.append(mats["Sclera"])
        bpy.ops.object.shade_smooth()
        base.link_to_collection(scl, col)
        clean_objs[scl.name] = scl

        bpy.ops.mesh.primitive_uv_sphere_add(segments=28, ring_count=18, radius=0.0188, location=(ex, ey - 0.013, ez))
        iri = bpy.context.active_object
        iri.name = f"Tala_Eye_Iris_{side}"
        iri.scale = (1.02, 0.42, 1.08)
        iri.data.materials.append(mats["Iris_Brown"])
        bpy.ops.object.shade_smooth()
        base.link_to_collection(iri, col)
        clean_objs[iri.name] = iri

        bpy.ops.mesh.primitive_uv_sphere_add(segments=20, ring_count=14, radius=0.0098, location=(ex, ey - 0.0182, ez))
        pup = bpy.context.active_object
        pup.name = f"Tala_Eye_Pupil_{side}"
        pup.scale = (1.0, 0.32, 1.05)
        pup.data.materials.append(mats["Pupil_Black"])
        bpy.ops.object.shade_smooth()
        base.link_to_collection(pup, col)
        clean_objs[pup.name] = pup

        # Crisp primary + secondary white catchlights
        bpy.ops.mesh.primitive_uv_sphere_add(segments=12, ring_count=8, radius=0.0040, location=(ex + sx * 0.006, ey - 0.0206, ez + 0.006))
        cl = bpy.context.active_object
        cl.name = f"Tala_Eye_Catchlight_{side}"
        cl.scale = (1.0, 0.4, 1.0)
        cl.data.materials.append(mats["Catchlight"])
        bpy.ops.object.shade_smooth()
        base.link_to_collection(cl, col)
        clean_objs[cl.name] = cl

        # Upper eyelid
        bpy.ops.mesh.primitive_uv_sphere_add(segments=24, ring_count=12, radius=0.0282, location=(ex, ey - 0.001, ez + 0.012))
        lid = bpy.context.active_object
        lid.name = f"Tala_Eyelid_{side}"
        lid.scale = (1.10, 0.76, 0.40)
        lid.data.materials.append(mats["Skin"])
        bpy.ops.object.shade_smooth()
        base.link_to_collection(lid, col)
        clean_objs[lid.name] = lid

        # Sculpted winged black upper eyeliner arc
        liner_pts = [
            Vector((ex - sx * 0.025, ey - 0.014, ez + 0.004)),
            Vector((ex - sx * 0.010, ey - 0.019, ez + 0.013)),
            Vector((ex + sx * 0.010, ey - 0.019, ez + 0.014)),
            Vector((ex + sx * 0.026, ey - 0.014, ez + 0.008)),
            Vector((ex + sx * 0.032, ey - 0.010, ez + 0.012)),
        ]
        liner = _add_tube_from_points(f"Tala_Eyeliner_{side}", liner_pts, [0.0018, 0.0028, 0.0032, 0.0030, 0.0012], mats["Lash_Black"], col, segs=8)
        clean_objs[liner.name] = liner

        # Strand-by-strand curved upper eyelashes (20 individual tapered lashes per eye)
        for li in range(20):
            t = li / 19.0
            ang = math.radians(-58 + t * 122)
            lx = ex + sx * 0.025 * math.sin(ang)
            lz = ez + 0.0145 * math.cos(ang * 0.68)
            ly = ey - 0.016 - 0.003 * math.cos(ang)
            lash_pts = [
                Vector((lx, ly, lz)),
                Vector((lx + sx * 0.0045 * (0.4 + t), ly - 0.0065, lz + 0.0045)),
                Vector((lx + sx * 0.0080 * (0.4 + t), ly - 0.0095, lz + 0.0090)),
            ]
            lobj = _add_tube_from_points(f"Tala_Eyelashes_{side}_{li}", lash_pts, [0.0015, 0.0010, 0.0003], mats["Lash_Black"], col, segs=6)
            clean_objs[lobj.name] = lobj

        # Thick arched eyebrow (16 layered brow strands per side)
        for bi in range(16):
            t = bi / 15.0
            bx = ex - sx * 0.021 + sx * (t * 0.044)
            bz = ez + 0.032 + 0.0075 * math.sin(t * math.pi)
            by = ey - 0.011
            brow_pts = [
                Vector((bx, by, bz - 0.0025)),
                Vector((bx + sx * 0.003, by - 0.002, bz + 0.0018)),
                Vector((bx + sx * 0.005, by - 0.001, bz + 0.0035)),
            ]
            thick = 0.0028 * (1.0 - 0.35 * t)
            bobj = _add_tube_from_points(f"Tala_Eyebrow_{side}_{bi}", brow_pts, [thick, thick * 0.9, thick * 0.5], mats["Hair"], col, segs=6)
            clean_objs[bobj.name] = bobj

    # Soft nose
    bpy.ops.mesh.primitive_uv_sphere_add(segments=18, ring_count=12, radius=0.0135, location=(0.0, -0.107, 1.477))
    nose = bpy.context.active_object
    nose.name = "Tala_Nose"
    nose.scale = (0.95, 1.10, 0.82)
    nose.data.materials.append(mats["Skin"])
    bpy.ops.object.shade_smooth()
    base.link_to_collection(nose, col)
    clean_objs["Tala_Nose"] = nose

    # Sculpted smiling coffee-brown lips (Cupid's bow upper lip + full lower lip)
    up_pts = [
        Vector((-0.024, -0.090, 1.448)),
        Vector((-0.012, -0.099, 1.450)),
        Vector((-0.004, -0.102, 1.451)),
        Vector((0.000, -0.102, 1.449)),
        Vector((0.004, -0.102, 1.451)),
        Vector((0.012, -0.099, 1.450)),
        Vector((0.024, -0.090, 1.448)),
    ]
    up_lip = _add_tube_from_points("Tala_Lip_Upper", up_pts, [0.0025, 0.0052, 0.0062, 0.0055, 0.0062, 0.0052, 0.0025], mats["Lips"], col, segs=12)
    clean_objs["Tala_Lip_Upper"] = up_lip

    low_pts = [
        Vector((-0.023, -0.090, 1.446)),
        Vector((-0.011, -0.099, 1.438)),
        Vector((0.000, -0.102, 1.436)),
        Vector((0.011, -0.099, 1.438)),
        Vector((0.023, -0.090, 1.446)),
    ]
    low_lip = _add_tube_from_points("Tala_Lip_Lower", low_pts, [0.0022, 0.0062, 0.0074, 0.0062, 0.0022], mats["Lips"], col, segs=12)
    clean_objs["Tala_Lip_Lower"] = low_lip

    for tname, tz in [("Tala_Teeth_Upper", 1.445), ("Tala_Teeth_Lower", 1.438)]:
        bpy.ops.mesh.primitive_uv_sphere_add(segments=16, ring_count=8, radius=0.013, location=(0.0, -0.090, tz))
        th = bpy.context.active_object
        th.name = tname
        th.scale = (1.1, 0.42, 0.24)
        th.data.materials.append(mats["Teeth"])
        bpy.ops.object.shade_smooth()
        base.link_to_collection(th, col)
        clean_objs[tname] = th

    bpy.ops.mesh.primitive_uv_sphere_add(segments=14, ring_count=8, radius=0.011, location=(0.0, -0.080, 1.439))
    tng = bpy.context.active_object
    tng.name = "Tala_Tongue"
    tng.scale = (0.95, 0.9, 0.35)
    tng.data.materials.append(mats["Tongue"])
    bpy.ops.object.shade_smooth()
    base.link_to_collection(tng, col)
    clean_objs["Tala_Tongue"] = tng

    # Procedural 3D freckles dot-by-dot on nose & cheeks (ZERO image pasting)
    rng = random.Random(42)
    bm_fr = bmesh.new()
    freckle_centers = []
    for _ in range(16):
        fx = rng.uniform(-0.014, 0.014)
        fz = rng.uniform(1.474, 1.488)
        fy = -0.106 + abs(fx) * 0.25
        freckle_centers.append((fx, fy, fz, rng.uniform(0.0012, 0.0020)))
    for sx in (1.0, -1.0):
        for _ in range(22):
            fx = sx * rng.uniform(0.022, 0.068)
            fz = rng.uniform(1.464, 1.486)
            fy = -0.097 + (abs(fx) - 0.022) * 0.36
            freckle_centers.append((fx, fy, fz, rng.uniform(0.0012, 0.0022)))
    for fx, fy, fz, fr in freckle_centers:
        bmesh.ops.create_icosphere(bm_fr, subdivisions=1, radius=fr, matrix=Matrix.Translation((fx, fy, fz)))
    fr_mesh = bpy.data.meshes.new("Tala_Freckles_Mesh")
    bm_fr.to_mesh(fr_mesh)
    bm_fr.free()
    fr_obj = bpy.data.objects.new("Tala_Freckles", fr_mesh)
    fr_obj.data.materials.append(mats["Freckles"])
    base.link_to_collection(fr_obj, col)
    clean_objs["Tala_Freckles"] = fr_obj

    return clean_objs
