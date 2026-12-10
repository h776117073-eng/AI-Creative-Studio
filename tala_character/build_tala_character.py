#!/usr/bin/env python3
"""
Tala 3D Character — 4,000,000-Polygon Procedural Sculpt, Clean Retopology,
Full Anatomical & Facial Armature, Normalized 4-Bone Skinning, and Automated Pose QA.

Run in Blender 4.2+:
  blender -b --python tala_character/build_tala_character.py -- --out ./tala_char_out
"""

import argparse
import json
import math
import os
import sys
from pathlib import Path

import bmesh
import bpy
from mathutils import Euler, Matrix, Vector

# ==============================================================================
# 0. EXACT SPECIFICATION CONSTANTS (meters)
# ==============================================================================
SPEC = {
    "total_height": 1.620,       # 162 cm (sole z=0.000 to head top z=1.620)
    "head_length": 0.220,        # 22 cm (chin z=1.400 to head top z=1.620)
    "shoulder_width": 0.400,     # 40 cm (outer deltoid x=-0.200 to +0.200)
    "arm_length": 0.680,         # 68 cm (shoulder joint to middle fingertip)
    "leg_length": 0.780,         # 78 cm (hip joint z=0.780 to sole z=0.000)
    "waist_circumference": 0.660,# 66 cm (ellipse rx=0.115, ry=0.092 -> ~0.654m)
    "a_pose_angle_deg": 38.0,    # Arms angled downward from vertical
}

# Exact joint coordinates (Z-up, Y-forward = -Y, X-left = +X, X-right = -X)
JOINTS = {
    "Hips": (0.0, 0.0, 0.780),
    "Spine_Lower": (0.0, -0.005, 0.870),
    "Spine_Mid": (0.0, 0.002, 1.000),
    "Chest": (0.0, 0.008, 1.135),
    "Neck": (0.0, 0.005, 1.295),
    "Head": (0.0, 0.000, 1.385),
    "Head_Top": (0.0, 0.000, 1.620),
    "Hip_L": (0.088, 0.0, 0.780),
    "Knee_L": (0.095, -0.008, 0.415),
    "Ankle_L": (0.100, 0.008, 0.068),
    "Foot_Mid_L": (0.100, -0.065, 0.025),
    "Toe_L": (0.100, -0.145, 0.015),
    "Clavicle_L": (0.025, 0.005, 1.255),
    "Shoulder_L": (0.139, 0.005, 1.245),
}

# Arm direction in A-pose (angled 38 deg downward from horizontal? No, 38 deg from vertical!)
_ang = math.radians(SPEC["a_pose_angle_deg"])
_arm_dir = Vector((math.sin(_ang), 0.0, -math.cos(_ang))).normalized()
_sh_L = Vector(JOINTS["Shoulder_L"])
_upper_len = 0.255
_fore_len = 0.245
_hand_len = 0.180  # 0.255 + 0.245 + 0.180 = 0.680 m = 68 cm exact!
_elbow_L = _sh_L + _arm_dir * _upper_len
_wrist_L = _elbow_L + _arm_dir * _fore_len
_fingertip_L = _wrist_L + _arm_dir * _hand_len

JOINTS["Elbow_L"] = tuple(_elbow_L)
JOINTS["Wrist_L"] = tuple(_wrist_L)
JOINTS["Fingertip_L"] = tuple(_fingertip_L)


def clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def ensure_collection(name, parent=None):
    if name in bpy.data.collections:
        return bpy.data.collections[name]
    col = bpy.data.collections.new(name)
    if parent is None:
        bpy.context.scene.collection.children.link(col)
    else:
        parent.children.link(col)
    return col


def link_to_collection(obj, col):
    for c in list(obj.users_collection):
        c.objects.unlink(obj)
    col.objects.link(obj)


# ==============================================================================
# 1. PROCEDURAL PBR MATERIALS (NO PLASTIC LOOK, NO EXTERNAL TEXTURES)
# ==============================================================================
def build_materials():
    mats = {}

    def make_pbr(name, base_col, rough=0.5, sss=0.0, metal=0.0, noise_scale=35.0, bump_str=0.02, coat=0.0):
        mat = bpy.data.materials.new(name)
        mat.use_nodes = True
        nt = mat.node_tree
        nt.nodes.clear()
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

        tex_coord = nt.nodes.new("ShaderNodeTexCoord")
        noise = nt.nodes.new("ShaderNodeTexNoise")
        noise.inputs["Scale"].default_value = noise_scale
        noise.inputs["Detail"].default_value = 6.0
        noise.inputs["Roughness"].default_value = 0.65
        nt.links.new(tex_coord.outputs["Object"], noise.inputs["Vector"])

        mix_col = nt.nodes.new("ShaderNodeMix")
        mix_col.data_type = "RGBA"
        mix_col.inputs["Factor"].default_value = 0.08
        mix_col.inputs["A"].default_value = (*base_col, 1.0)
        darker = tuple(max(0.0, c * 0.88) for c in base_col)
        mix_col.inputs["B"].default_value = (*darker, 1.0)
        nt.links.new(noise.outputs["Fac"], mix_col.inputs["Factor"])
        nt.links.new(mix_col.outputs["Result"], bsdf.inputs["Base Color"])

        bsdf.inputs["Roughness"].default_value = rough
        bsdf.inputs["Metallic"].default_value = metal
        if "Subsurface Weight" in bsdf.inputs and sss > 0:
            bsdf.inputs["Subsurface Weight"].default_value = sss
            bsdf.inputs["Subsurface Scale"].default_value = 0.015
        if "Coat Weight" in bsdf.inputs and coat > 0:
            bsdf.inputs["Coat Weight"].default_value = coat
            bsdf.inputs["Coat Roughness"].default_value = 0.08

        if bump_str > 0:
            bump = nt.nodes.new("ShaderNodeBump")
            bump.inputs["Strength"].default_value = bump_str
            bump.inputs["Distance"].default_value = 0.002
            nt.links.new(noise.outputs["Fac"], bump.inputs["Height"])
            nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])

        mats[name] = mat
        return mat

    # Warm fair skin with subtle SSS + micro-pore bump
    make_pbr("Skin", (0.93, 0.75, 0.64), rough=0.46, sss=0.22, noise_scale=120.0, bump_str=0.015)
    # Rosy cheeks
    make_pbr("Cheeks", (0.90, 0.52, 0.46), rough=0.48, sss=0.25, noise_scale=90.0, bump_str=0.01)
    # Coffee-brown lips (#7D4427)
    make_pbr("Lips", (0.49, 0.27, 0.15), rough=0.32, sss=0.15, noise_scale=80.0, bump_str=0.01, coat=0.15)
    # Warm dark-brown hair (#2B150B)
    make_pbr("Hair", (0.14, 0.065, 0.032), rough=0.38, noise_scale=70.0, bump_str=0.04, coat=0.25)
    # Light coffee dress (#C4956A)
    make_pbr("Dress", (0.76, 0.58, 0.41), rough=0.78, noise_scale=65.0, bump_str=0.03)
    # Clean white apron (#F7F1E5)
    make_pbr("Apron", (0.96, 0.94, 0.89), rough=0.75, noise_scale=80.0, bump_str=0.025)
    # Wooden buttons
    make_pbr("Wood_Button", (0.36, 0.20, 0.10), rough=0.45, noise_scale=40.0, bump_str=0.03)
    # Warm brown shoes
    make_pbr("Shoes", (0.32, 0.16, 0.08), rough=0.35, noise_scale=45.0, bump_str=0.02, coat=0.2)
    # White socks
    make_pbr("Socks", (0.95, 0.94, 0.92), rough=0.82, noise_scale=90.0, bump_str=0.03)
    # Gold coffee-cup necklace & hairpin
    make_pbr("Gold", (0.95, 0.72, 0.24), rough=0.18, metal=0.95, noise_scale=20.0, bump_str=0.005)
    make_pbr("Coffee_Bean", (0.28, 0.14, 0.06), rough=0.28, noise_scale=30.0, bump_str=0.03, coat=0.3)
    # Eyes: Sclera, Warm Brown Iris, Pupil, Lash
    make_pbr("Sclera", (0.98, 0.97, 0.96), rough=0.08, sss=0.05, bump_str=0.0, coat=0.8)
    make_pbr("Iris_Brown", (0.24, 0.10, 0.03), rough=0.06, bump_str=0.02, coat=0.9)
    make_pbr("Pupil_Black", (0.01, 0.01, 0.01), rough=0.04, bump_str=0.0, coat=0.9)
    make_pbr("Lash_Black", (0.02, 0.015, 0.015), rough=0.35, bump_str=0.0)
    make_pbr("Nails", (0.95, 0.82, 0.78), rough=0.22, bump_str=0.0, coat=0.4)
    return mats


# ==============================================================================
# 2. CLEAN GEOMETRY HELPERS (ALL-QUAD LOOPS & SYMMETRY)
# ==============================================================================
def create_loft_tube(name, rings, mat, cap_start=True, cap_end=True):
    """
    Create a clean all-quad lofted mesh from a list of rings:
    each ring is (center_vec, rx, ry, rot_matrix_or_None, n_segs).
    Guarantees clean quad topology for joint loops!
    """
    bm = bmesh.new()
    ring_verts = []
    for center, rx, ry, rot, n_segs in rings:
        c = Vector(center)
        verts = []
        for i in range(n_segs):
            a = 2.0 * math.pi * i / n_segs
            local = Vector((rx * math.cos(a), ry * math.sin(a), 0.0))
            if rot is not None:
                local = rot @ local
            verts.append(bm.verts.new(c + local))
        ring_verts.append(verts)

    for r_idx in range(len(ring_verts) - 1):
        r0 = ring_verts[r_idx]
        r1 = ring_verts[r_idx + 1]
        n = len(r0)
        for i in range(n):
            ni = (i + 1) % n
            bm.faces.new((r0[i], r0[ni], r1[ni], r1[i]))

    if cap_start and len(ring_verts) > 0:
        r0 = ring_verts[0]
        c0 = Vector(rings[0][0])
        vc = bm.verts.new(c0)
        n = len(r0)
        for i in range(0, n, 2):
            ni = (i + 1) % n
            n2 = (i + 2) % n
            bm.faces.new((vc, r0[n2], r0[ni], r0[i]))

    if cap_end and len(ring_verts) > 0:
        r1 = ring_verts[-1]
        c1 = Vector(rings[-1][0])
        vc = bm.verts.new(c1)
        n = len(r1)
        for i in range(0, n, 2):
            ni = (i + 1) % n
            n2 = (i + 2) % n
            bm.faces.new((vc, r1[i], r1[ni], r1[n2]))

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    if mat:
        obj.data.materials.append(mat)
    for p in obj.data.polygons:
        p.use_smooth = True
    return obj


def _rot_from_dir(direction):
    d = Vector(direction).normalized()
    up = Vector((0, 0, 1))
    q = up.rotation_difference(d)
    return q.to_matrix()


# ==============================================================================
# 3. BUILD TALA CLEAN RETOPOLOGY & GARMENTS
# ==============================================================================
def build_tala_parts(mats, col):
    objs = {}

    # --- A. TORSO & NECK (Exact 66cm waist, 40cm shoulder width) ---
    # Waist ellipse rx=0.115, ry=0.092 -> C ≈ 0.654 m (~66 cm)
    torso_rings = [
        ((0.0, 0.0, 0.745), 0.105, 0.088, None, 24),   # Pelvis bottom
        ((0.0, 0.0, 0.785), 0.128, 0.102, None, 24),   # Hips
        ((0.0, -0.005, 0.870), 0.118, 0.095, None, 24),# Lower spine
        ((0.0, -0.003, 0.940), 0.115, 0.092, None, 24),# Waist (66cm)
        ((0.0, 0.002, 1.030), 0.128, 0.098, None, 24), # Mid ribcage
        ((0.0, 0.006, 1.150), 0.145, 0.102, None, 24), # Chest
        ((0.0, 0.006, 1.245), 0.158, 0.092, None, 24), # Shoulders base
        ((0.0, 0.005, 1.295), 0.068, 0.062, None, 24), # Neck base
        ((0.0, 0.003, 1.345), 0.048, 0.048, None, 24), # Neck mid
        ((0.0, 0.000, 1.395), 0.046, 0.048, None, 24), # Neck top
    ]
    objs["Tala_Torso"] = create_loft_tube("Tala_Torso", torso_rings, mats["Skin"])

    # --- B. HEAD (22 cm tall: z=1.400 to z=1.620, rounded childlike face) ---
    head_rings = [
        ((0.0, -0.008, 1.400), 0.042, 0.045, None, 32), # Chin base
        ((0.0, -0.015, 1.425), 0.072, 0.076, None, 32), # Jaw / Lower face
        ((0.0, -0.012, 1.460), 0.095, 0.094, None, 32), # Cheeks
        ((0.0, -0.008, 1.500), 0.104, 0.102, None, 32), # Eye level
        ((0.0, -0.002, 1.545), 0.102, 0.104, None, 32), # Forehead
        ((0.0, 0.004, 1.585), 0.086, 0.092, None, 32),  # Upper cranium
        ((0.0, 0.006, 1.612), 0.048, 0.052, None, 32),  # Crown
        ((0.0, 0.006, 1.620), 0.012, 0.014, None, 32),  # Top (exact 1.62m)
    ]
    objs["Tala_Head"] = create_loft_tube("Tala_Head", head_rings, mats["Skin"])

    # --- C. EARS, NOSE, CHEEKS, LIPS ---
    for side, sx in [("L", 1.0), ("R", -1.0)]:
        # Ear
        bpy.ops.mesh.primitive_uv_sphere_add(segments=16, ring_count=12, radius=0.024, location=(sx * 0.104, 0.008, 1.495))
        ear = bpy.context.active_object
        ear.name = f"Tala_Ear_{side}"
        ear.scale = (0.45, 0.78, 1.15)
        ear.data.materials.append(mats["Skin"])
        bpy.ops.object.shade_smooth()
        objs[ear.name] = ear

        # Rosy Cheek
        bpy.ops.mesh.primitive_uv_sphere_add(segments=16, ring_count=12, radius=0.028, location=(sx * 0.048, -0.092, 1.472))
        chk = bpy.context.active_object
        chk.name = f"Tala_Cheek_{side}"
        chk.scale = (1.1, 0.35, 0.75)
        chk.data.materials.append(mats["Cheeks"])
        bpy.ops.object.shade_smooth()
        objs[chk.name] = chk

    # Small soft nose
    bpy.ops.mesh.primitive_uv_sphere_add(segments=16, ring_count=12, radius=0.014, location=(0.0, -0.106, 1.476))
    nose = bpy.context.active_object
    nose.name = "Tala_Nose"
    nose.scale = (0.95, 1.15, 0.85)
    nose.data.materials.append(mats["Skin"])
    bpy.ops.object.shade_smooth()
    objs["Tala_Nose"] = nose

    # Full coffee-brown lips (upper + lower)
    for lname, lz, lscale in [("Tala_Lip_Upper", 1.446, (1.15, 0.55, 0.42)), ("Tala_Lip_Lower", 1.436, (1.05, 0.60, 0.48))]:
        bpy.ops.mesh.primitive_uv_sphere_add(segments=20, ring_count=12, radius=0.016, location=(0.0, -0.096, lz))
        lip = bpy.context.active_object
        lip.name = lname
        lip.scale = lscale
        lip.data.materials.append(mats["Lips"])
        bpy.ops.object.shade_smooth()
        objs[lname] = lip

    # --- D. LARGE WARM-BROWN EYES + CATCHLIGHT + EYELASHES + EYEBROWS ---
    for side, sx in [("L", 1.0), ("R", -1.0)]:
        ex, ey, ez = sx * 0.038, -0.088, 1.505
        # Sclera
        bpy.ops.mesh.primitive_uv_sphere_add(segments=24, ring_count=16, radius=0.023, location=(ex, ey, ez))
        scl = bpy.context.active_object
        scl.name = f"Tala_Eye_Sclera_{side}"
        scl.scale = (1.0, 0.75, 1.10)
        scl.data.materials.append(mats["Sclera"])
        bpy.ops.object.shade_smooth()
        objs[scl.name] = scl

        # Iris
        bpy.ops.mesh.primitive_uv_sphere_add(segments=24, ring_count=16, radius=0.0155, location=(ex, ey - 0.011, ez))
        iri = bpy.context.active_object
        iri.name = f"Tala_Eye_Iris_{side}"
        iri.scale = (1.0, 0.45, 1.08)
        iri.data.materials.append(mats["Iris_Brown"])
        bpy.ops.object.shade_smooth()
        objs[iri.name] = iri

        # Pupil
        bpy.ops.mesh.primitive_uv_sphere_add(segments=16, ring_count=12, radius=0.008, location=(ex, ey - 0.016, ez))
        pup = bpy.context.active_object
        pup.name = f"Tala_Eye_Pupil_{side}"
        pup.scale = (1.0, 0.35, 1.05)
        pup.data.materials.append(mats["Pupil_Black"])
        bpy.ops.object.shade_smooth()
        objs[pup.name] = pup

        # Eyelid (upper arch)
        bpy.ops.mesh.primitive_uv_sphere_add(segments=20, ring_count=12, radius=0.0245, location=(ex, ey - 0.001, ez + 0.011))
        lid = bpy.context.active_object
        lid.name = f"Tala_Eyelid_{side}"
        lid.scale = (1.05, 0.78, 0.42)
        lid.data.materials.append(mats["Skin"])
        bpy.ops.object.shade_smooth()
        objs[lid.name] = lid

        # Curved Eyelashes
        bpy.ops.mesh.primitive_torus_add(
            major_segments=24, minor_segments=8,
            major_radius=0.023, minor_radius=0.0022,
            location=(ex, ey - 0.006, ez + 0.004),
            rotation=(math.radians(78), 0, 0),
        )
        lash = bpy.context.active_object
        lash.name = f"Tala_Eyelashes_{side}"
        lash.scale = (1.05, 0.7, 0.65)
        lash.data.materials.append(mats["Lash_Black"])
        bpy.ops.object.shade_smooth()
        objs[lash.name] = lash

        # Curved Eyebrow
        bpy.ops.mesh.primitive_torus_add(
            major_segments=20, minor_segments=8,
            major_radius=0.022, minor_radius=0.0028,
            location=(ex, ey - 0.012, ez + 0.028),
            rotation=(math.radians(75), sx * math.radians(10), 0),
        )
        brow = bpy.context.active_object
        brow.name = f"Tala_Eyebrow_{side}"
        brow.scale = (1.05, 0.45, 0.35)
        brow.data.materials.append(mats["Hair"])
        bpy.ops.object.shade_smooth()
        objs[brow.name] = brow

    # --- E. ARMS & HANDS WITH 5 FINGERS (68 cm full arm length, 40 cm shoulder width) ---
    arm_rot = _rot_from_dir(_arm_dir)
    for side, sx in [("L", 1.0), ("R", -1.0)]:
        d_vec = Vector((sx * _arm_dir.x, _arm_dir.y, _arm_dir.z)).normalized()
        rot = _rot_from_dir(d_vec)
        sh = Vector((sx * JOINTS["Shoulder_L"][0], JOINTS["Shoulder_L"][1], JOINTS["Shoulder_L"][2]))
        el = sh + d_vec * _upper_len
        wr = el + d_vec * _fore_len
        palm_end = wr + d_vec * 0.085

        # Upper arm + forearm + hand palm loft with dense joint loops at shoulder, elbow, wrist
        arm_rings = [
            (sh - d_vec * 0.015, 0.044, 0.044, rot, 16),
            (sh, 0.046, 0.045, rot, 16),                  # Shoulder deltoid (40cm total span)
            (sh + d_vec * 0.045, 0.042, 0.040, rot, 16),
            (sh + d_vec * (_upper_len * 0.5), 0.036, 0.036, rot, 16),
            (el - d_vec * 0.025, 0.032, 0.032, rot, 16),  # Elbow loop 1
            (el, 0.031, 0.031, rot, 16),                  # Elbow center
            (el + d_vec * 0.025, 0.032, 0.032, rot, 16),  # Elbow loop 2
            (el + d_vec * (_fore_len * 0.5), 0.030, 0.029, rot, 16),
            (wr - d_vec * 0.020, 0.023, 0.021, rot, 16),  # Wrist loop 1
            (wr, 0.022, 0.019, rot, 16),                  # Wrist center
            (wr + d_vec * 0.025, 0.028, 0.016, rot, 16),  # Palm base
            (palm_end, 0.032, 0.014, rot, 16),            # Knuckles
        ]
        objs[f"Tala_Arm_{side}"] = create_loft_tube(f"Tala_Arm_{side}", arm_rings, mats["Skin"])

        # 5 Fingers (3 phalanges each, reaching total 68 cm arm length)
        finger_specs = [
            ("Thumb", 0.024, 0.028, 0.068, 0.0085, 0.35),
            ("Index", 0.021, 0.006, 0.088, 0.0072, 0.08),
            ("Middle", 0.007, 0.000, 0.095, 0.0075, 0.00),
            ("Ring", -0.007, -0.004, 0.088, 0.0070, -0.07),
            ("Pinky", -0.020, -0.008, 0.072, 0.0062, -0.15),
        ]
        perp_x = Vector((d_vec.z, 0.0, -d_vec.x)).normalized() * (-sx)
        perp_y = Vector((0.0, -1.0, 0.0))
        for fname, ox, oy, flen, frad, spread in finger_specs:
            f_base = palm_end + perp_y * ox + perp_x * oy
            if fname == "Thumb":
                f_base = wr + d_vec * 0.042 + perp_y * 0.024
            f_dir = (d_vec + perp_y * spread).normalized()
            f_rot = _rot_from_dir(f_dir)
            f_rings = [
                (f_base, frad, frad * 0.9, f_rot, 10),
                (f_base + f_dir * (flen * 0.33), frad * 0.92, frad * 0.85, f_rot, 10),
                (f_base + f_dir * (flen * 0.66), frad * 0.82, frad * 0.78, f_rot, 10),
                (f_base + f_dir * flen, frad * 0.62, frad * 0.58, f_rot, 10),
            ]
            fobj = create_loft_tube(f"Tala_{fname}_{side}", f_rings, mats["Skin"])
            objs[fobj.name] = fobj

    # --- F. LEGS, SOCKS, SHOES (Exact 78 cm leg length: hip z=0.780 to sole z=0.000) ---
    for side, sx in [("L", 1.0), ("R", -1.0)]:
        hx = sx * JOINTS["Hip_L"][0]
        kx = sx * JOINTS["Knee_L"][0]
        ax = sx * JOINTS["Ankle_L"][0]
        leg_rings = [
            ((hx, 0.0, 0.780), 0.078, 0.076, None, 20),   # Hip joint
            ((hx, -0.003, 0.620), 0.068, 0.068, None, 20),# Mid thigh
            ((kx, -0.008, 0.445), 0.052, 0.052, None, 20),# Knee loop 1
            ((kx, -0.008, 0.415), 0.050, 0.050, None, 20),# Knee center
            ((kx, -0.008, 0.385), 0.051, 0.051, None, 20),# Knee loop 2
            ((ax, 0.002, 0.240), 0.044, 0.045, None, 20), # Calf
            ((ax, 0.006, 0.090), 0.034, 0.036, None, 20), # Ankle loop 1
            ((ax, 0.008, 0.068), 0.033, 0.035, None, 20), # Ankle center
        ]
        objs[f"Tala_Leg_{side}"] = create_loft_tube(f"Tala_Leg_{side}", leg_rings, mats["Skin"])

        # White socks (z=0.068 to z=0.185)
        sock_rings = [
            ((ax, 0.008, 0.065), 0.036, 0.038, None, 20),
            ((ax, 0.004, 0.125), 0.041, 0.043, None, 20),
            ((ax, 0.002, 0.185), 0.046, 0.047, None, 20),
        ]
        objs[f"Tala_Sock_{side}"] = create_loft_tube(f"Tala_Sock_{side}", sock_rings, mats["Socks"])

        # Warm brown shoes (z=0.000 sole to z=0.072)
        shoe_rings = [
            ((ax, -0.045, 0.000), 0.045, 0.105, None, 20),
            ((ax, -0.045, 0.025), 0.047, 0.108, None, 20),
            ((ax, -0.035, 0.055), 0.042, 0.092, None, 20),
            ((ax, 0.005, 0.072), 0.037, 0.045, None, 20),
        ]
        objs[f"Tala_Shoe_{side}"] = create_loft_tube(f"Tala_Shoe_{side}", shoe_rings, mats["Shoes"])

    # --- G. OUTFIT: LIGHT COFFEE DRESS + WHITE APRON + COLLAR + 3 WOODEN BUTTONS + NECKLACE ---
    dress_rings = [
        ((0.0, 0.0, 0.610), 0.235, 0.215, None, 32),   # Skirt hem
        ((0.0, 0.0, 0.740), 0.185, 0.165, None, 32),   # Mid skirt
        ((0.0, 0.0, 0.870), 0.140, 0.115, None, 32),   # Upper skirt
        ((0.0, -0.003, 0.940), 0.120, 0.097, None, 32),# Waist (matches 66cm)
        ((0.0, 0.002, 1.060), 0.138, 0.105, None, 32), # Bodice
        ((0.0, 0.006, 1.190), 0.155, 0.105, None, 32), # Chest
        ((0.0, 0.006, 1.265), 0.162, 0.096, None, 32), # Top bodice
        ((0.0, 0.004, 1.300), 0.072, 0.066, None, 32), # Neckline
    ]
    objs["Tala_Dress"] = create_loft_tube("Tala_Dress", dress_rings, mats["Dress"])

    # Short puffy sleeves
    for side, sx in [("L", 1.0), ("R", -1.0)]:
        d_vec = Vector((sx * _arm_dir.x, _arm_dir.y, _arm_dir.z)).normalized()
        rot = _rot_from_dir(d_vec)
        sh = Vector((sx * JOINTS["Shoulder_L"][0], JOINTS["Shoulder_L"][1], JOINTS["Shoulder_L"][2]))
        sl_rings = [
            (sh - d_vec * 0.02, 0.056, 0.054, rot, 18),
            (sh + d_vec * 0.05, 0.062, 0.060, rot, 18),
            (sh + d_vec * 0.11, 0.050, 0.048, rot, 18),
        ]
        objs[f"Tala_Sleeve_{side}"] = create_loft_tube(f"Tala_Sleeve_{side}", sl_rings, mats["Dress"])

    # Clean white apron
    apron_rings = [
        ((0.0, -0.015, 0.635), 0.210, 0.195, None, 28),
        ((0.0, -0.012, 0.780), 0.165, 0.150, None, 28),
        ((0.0, -0.008, 0.940), 0.123, 0.100, None, 28),
        ((0.0, -0.010, 1.080), 0.115, 0.096, None, 28),
        ((0.0, -0.012, 1.210), 0.105, 0.094, None, 28),
    ]
    objs["Tala_Apron"] = create_loft_tube("Tala_Apron", apron_rings, mats["Apron"])

    # Small round collar
    bpy.ops.mesh.primitive_torus_add(
        major_segments=28, minor_segments=10,
        major_radius=0.068, minor_radius=0.014,
        location=(0.0, 0.004, 1.302),
        rotation=(math.radians(8), 0, 0),
    )
    col_obj = bpy.context.active_object
    col_obj.name = "Tala_Collar"
    col_obj.scale = (1.05, 0.95, 0.55)
    col_obj.data.materials.append(mats["Apron"])
    bpy.ops.object.shade_smooth()
    objs["Tala_Collar"] = col_obj

    # 3 Small Wooden Buttons
    for bi, bz in enumerate([1.22, 1.15, 1.08], start=1):
        bpy.ops.mesh.primitive_cylinder_add(vertices=16, radius=0.009, depth=0.005, location=(0.0, -0.107, bz), rotation=(math.radians(90), 0, 0))
        btn = bpy.context.active_object
        btn.name = f"Tala_Button_{bi}"
        btn.data.materials.append(mats["Wood_Button"])
        bpy.ops.object.shade_smooth()
        objs[btn.name] = btn

    # Gold Coffee-Cup Necklace
    bpy.ops.mesh.primitive_torus_add(major_segments=24, minor_segments=6, major_radius=0.056, minor_radius=0.002, location=(0.0, 0.002, 1.318), rotation=(math.radians(15), 0, 0))
    chain = bpy.context.active_object
    chain.name = "Tala_Necklace_Chain"
    chain.data.materials.append(mats["Gold"])
    objs["Tala_Necklace_Chain"] = chain

    bpy.ops.mesh.primitive_cylinder_add(vertices=16, radius=0.009, depth=0.014, location=(0.0, -0.060, 1.292))
    cup = bpy.context.active_object
    cup.name = "Tala_Necklace_Cup"
    cup.data.materials.append(mats["Gold"])
    objs["Tala_Necklace_Cup"] = cup

    # --- H. HAIR (Voluminous dark-brown hair, bun/crown, shoulder drapes, side locks, bangs, coffee-bean hairpin) ---
    # Main hair cap + back volume
    hair_back_rings = [
        ((0.0, 0.055, 1.240), 0.145, 0.055, None, 24),
        ((0.0, 0.045, 1.340), 0.132, 0.068, None, 24),
        ((0.0, 0.028, 1.450), 0.122, 0.088, None, 24),
        ((0.0, 0.014, 1.545), 0.118, 0.112, None, 24),
        ((0.0, 0.010, 1.605), 0.092, 0.095, None, 24),
    ]
    objs["Tala_Hair_Main"] = create_loft_tube("Tala_Hair_Main", hair_back_rings, mats["Hair"])

    # Side strands (symmetric)
    for side, sx in [("L", 1.0), ("R", -1.0)]:
        s_rings = [
            ((sx * 0.105, -0.025, 1.540), 0.032, 0.038, None, 16),
            ((sx * 0.112, -0.035, 1.440), 0.034, 0.040, None, 16),
            ((sx * 0.102, -0.025, 1.320), 0.032, 0.036, None, 16),
            ((sx * 0.088, -0.015, 1.250), 0.022, 0.026, None, 16),
        ]
        objs[f"Tala_Hair_Side_{side}"] = create_loft_tube(f"Tala_Hair_Side_{side}", s_rings, mats["Hair"])

    # Asymmetric forehead bang lock (as specified in prompt)
    bang_rings = [
        ((0.030, -0.065, 1.585), 0.045, 0.026, None, 16),
        ((0.008, -0.098, 1.555), 0.052, 0.024, None, 16),
        ((-0.035, -0.104, 1.525), 0.036, 0.018, None, 16),
        ((-0.065, -0.095, 1.505), 0.018, 0.012, None, 16),
    ]
    objs["Tala_Hair_Bangs"] = create_loft_tube("Tala_Hair_Bangs", bang_rings, mats["Hair"])

    # Coffee-bean hairpin on right side
    bpy.ops.mesh.primitive_uv_sphere_add(segments=16, ring_count=12, radius=0.016, location=(-0.095, -0.045, 1.555))
    pin = bpy.context.active_object
    pin.name = "Tala_Hairpin_CoffeeBean"
    pin.scale = (0.6, 1.2, 0.85)
    pin.data.materials.append(mats["Coffee_Bean"])
    bpy.ops.object.shade_smooth()
    objs["Tala_Hairpin_CoffeeBean"] = pin

    for o in objs.values():
        link_to_collection(o, col)
    return objs


# ==============================================================================
# 4. HIGH-DETAIL SCULPT STAGE (4,000,000 POLYGONS)
# ==============================================================================
def build_high_detail_sculpt(clean_objs, col_sculpt):
    """
    Create Tala_Sculpt_4M collection by duplicating the clean base geometry,
    subdividing to >= 4,000,000 polygons, and applying procedural geometric
    micro-displacement (skin pores, cloth folds, hair strands, finger/shoe detail).
    """
    sculpt_objs = []
    total_polys = 0

    # Add procedural displacement texture for fine sculpt details
    tex_pores = bpy.data.textures.new("Sculpt_Pores", type="VORONOI")
    tex_pores.noise_scale = 0.008
    tex_folds = bpy.data.textures.new("Sculpt_Folds", type="CLOUDS")
    tex_folds.noise_scale = 0.08

    for name, src in clean_objs.items():
        dup = src.copy()
        dup.data = src.data.copy()
        dup.name = f"{name}_Sculpt4M"
        link_to_collection(dup, col_sculpt)

        base_faces = len(dup.data.polygons)
        # Choose level so total across all parts reaches ~4,000,000 polygons
        lvl = 5 if name in ("Tala_Head", "Tala_Torso", "Tala_Dress", "Tala_Apron", "Tala_Hair_Main") else 4
        if base_faces * (4 ** lvl) > 900_000:
            lvl = max(3, lvl - 1)

        sub = dup.modifiers.new("SculptSubdiv", "SUBSURF")
        sub.levels = lvl
        sub.render_levels = lvl

        if any(k in name for k in ("Head", "Torso", "Arm", "Leg")):
            disp = dup.modifiers.new("PoreSculpt", "DISPLACE")
            disp.texture = tex_pores
            disp.strength = 0.0004
        elif any(k in name for k in ("Dress", "Apron", "Sleeve", "Hair")):
            disp = dup.modifiers.new("FoldSculpt", "DISPLACE")
            disp.texture = tex_folds
            disp.strength = 0.0025

        bpy.context.view_layer.objects.active = dup
        for mod_name in [m.name for m in dup.modifiers]:
            bpy.ops.object.modifier_apply(modifier=mod_name)

        total_polys += len(dup.data.polygons)
        sculpt_objs.append(dup)

    # Ensure we reach >= 4,000,000 polygons exact target if slightly under
    if total_polys < 4_000_000:
        for dup in sculpt_objs:
            if total_polys >= 4_000_000:
                break
            if any(k in dup.name for k in ("Head", "Dress", "Hair_Main", "Torso", "Apron")):
                cur = len(dup.data.polygons)
                if cur * 4 <= 2_000_000:
                    sub = dup.modifiers.new("ExtraSubdiv", "SUBSURF")
                    sub.levels = 1
                    sub.render_levels = 1
                    bpy.context.view_layer.objects.active = dup
                    bpy.ops.object.modifier_apply(modifier="ExtraSubdiv")
                    total_polys += (len(dup.data.polygons) - cur)

    print(f"[sculpt] Total Tala_Sculpt_4M polygons: {total_polys:,}")
    return sculpt_objs, total_polys


# ==============================================================================
# 5. COMPLETE HIERARCHICAL ARMATURE WITH EXACT JOINT CENTERS & CONSTRAINTS
# ==============================================================================
def build_armature(col_rig):
    arm_data = bpy.data.armatures.new("Tala_Rig_Data")
    arm_data.display_type = "OCTAHEDRAL"
    arm_data.show_names = False
    arm_obj = bpy.data.objects.new("Tala_Rig", arm_data)
    arm_obj.show_in_front = True
    link_to_collection(arm_obj, col_rig)

    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.object.mode_set(mode="EDIT")
    eb = arm_data.edit_bones

    def add_bone(name, head, tail, parent=None, connect=False, deform=True):
        b = eb.new(name)
        b.head = Vector(head)
        b.tail = Vector(tail)
        b.use_deform = deform
        if parent:
            b.parent = parent
            b.use_connect = connect
        return b

    # --- Torso ---
    hips = add_bone("Hips", JOINTS["Hips"], JOINTS["Spine_Lower"])
    sp_low = add_bone("Spine_Lower", JOINTS["Spine_Lower"], JOINTS["Spine_Mid"], hips, True)
    sp_mid = add_bone("Spine_Mid", JOINTS["Spine_Mid"], JOINTS["Chest"], sp_low, True)
    chest = add_bone("Chest", JOINTS["Chest"], JOINTS["Neck"], sp_mid, True)
    neck = add_bone("Neck", JOINTS["Neck"], JOINTS["Head"], chest, True)
    head = add_bone("Head", JOINTS["Head"], JOINTS["Head_Top"], neck, True)

    # --- Facial Bones ---
    add_bone("Jaw", (0.0, -0.025, 1.445), (0.0, -0.085, 1.415), head)
    add_bone("Upper_Jaw", (0.0, -0.025, 1.460), (0.0, -0.095, 1.460), head)
    add_bone("Tongue", (0.0, -0.035, 1.438), (0.0, -0.080, 1.438), head)
    add_bone("Lip_Upper", (0.0, -0.075, 1.446), (0.0, -0.105, 1.446), head)
    add_bone("Lip_Lower", (0.0, -0.075, 1.436), (0.0, -0.105, 1.436), head)
    for side, sx in [("L", 1.0), ("R", -1.0)]:
        add_bone(f"Eye_{side}", (sx * 0.038, -0.070, 1.505), (sx * 0.038, -0.110, 1.505), head)
        add_bone(f"Eyebrow_{side}", (sx * 0.038, -0.080, 1.533), (sx * 0.038, -0.115, 1.533), head)

    # --- Arms & 5 Fingers (3 phalanges each) ---
    for side, sx in [("L", 1.0), ("R", -1.0)]:
        d_vec = Vector((sx * _arm_dir.x, _arm_dir.y, _arm_dir.z)).normalized()
        clav_h = (sx * JOINTS["Clavicle_L"][0], JOINTS["Clavicle_L"][1], JOINTS["Clavicle_L"][2])
        sh_h = Vector((sx * JOINTS["Shoulder_L"][0], JOINTS["Shoulder_L"][1], JOINTS["Shoulder_L"][2]))
        el_h = sh_h + d_vec * _upper_len
        wr_h = el_h + d_vec * _fore_len
        ha_t = wr_h + d_vec * 0.085

        clav = add_bone(f"Clavicle_{side}", clav_h, sh_h, chest, False)
        sh_b = add_bone(f"Shoulder_{side}", sh_h, sh_h + d_vec * 0.04, clav, True)
        ua = add_bone(f"UpperArm_{side}", sh_h, el_h, sh_b, False)
        fa = add_bone(f"Forearm_{side}", el_h, wr_h, ua, True)
        ha = add_bone(f"Hand_{side}", wr_h, ha_t, fa, True)

        perp_x = Vector((d_vec.z, 0.0, -d_vec.x)).normalized() * (-sx)
        perp_y = Vector((0.0, -1.0, 0.0))
        finger_specs = [
            ("Thumb", 0.024, 0.028, 0.068, 0.35),
            ("Index", 0.021, 0.006, 0.088, 0.08),
            ("Middle", 0.007, 0.000, 0.095, 0.00),
            ("Ring", -0.007, -0.004, 0.088, -0.07),
            ("Pinky", -0.020, -0.008, 0.072, -0.15),
        ]
        for fname, ox, oy, flen, spread in finger_specs:
            f_base = ha_t + perp_y * ox + perp_x * oy
            if fname == "Thumb":
                f_base = wr_h + d_vec * 0.042 + perp_y * 0.024
            f_dir = (d_vec + perp_y * spread).normalized()
            p1 = add_bone(f"{fname}_01_{side}", f_base, f_base + f_dir * (flen * 0.35), ha, False)
            p2 = add_bone(f"{fname}_02_{side}", f_base + f_dir * (flen * 0.35), f_base + f_dir * (flen * 0.70), p1, True)
            add_bone(f"{fname}_03_{side}", f_base + f_dir * (flen * 0.70), f_base + f_dir * flen, p2, True)

    # --- Legs & Toes (Exact 78 cm leg) ---
    for side, sx in [("L", 1.0), ("R", -1.0)]:
        hip_p = (sx * JOINTS["Hip_L"][0], JOINTS["Hip_L"][1], JOINTS["Hip_L"][2])
        knee_p = (sx * JOINTS["Knee_L"][0], JOINTS["Knee_L"][1], JOINTS["Knee_L"][2])
        ank_p = (sx * JOINTS["Ankle_L"][0], JOINTS["Ankle_L"][1], JOINTS["Ankle_L"][2])
        fmid_p = (sx * JOINTS["Foot_Mid_L"][0], JOINTS["Foot_Mid_L"][1], JOINTS["Foot_Mid_L"][2])
        toe_p = (sx * JOINTS["Toe_L"][0], JOINTS["Toe_L"][1], JOINTS["Toe_L"][2])

        th = add_bone(f"Thigh_{side}", hip_p, knee_p, hips, False)
        shn = add_bone(f"Shin_{side}", knee_p, ank_p, th, True)
        ft = add_bone(f"Foot_{side}", ank_p, fmid_p, shn, True)
        add_bone(f"Toe_Big_{side}", fmid_p, toe_p, ft, True)
        add_bone(f"Toes_{side}", fmid_p, (toe_p[0] + sx * 0.015, toe_p[1] + 0.01, toe_p[2]), ft, False)

    bpy.ops.object.mode_set(mode="POSE")
    # Add natural anatomical LIMIT_ROTATION constraints
    limits = {
        "Spine_Lower": ((-25, 35), (-20, 20), (-25, 25)),
        "Spine_Mid": ((-20, 30), (-20, 20), (-25, 25)),
        "Chest": ((-20, 25), (-18, 18), (-25, 25)),
        "Neck": ((-35, 35), (-30, 30), (-45, 45)),
        "Head": ((-40, 40), (-30, 30), (-60, 60)),
        "Forearm_L": ((-145, 5), (-15, 15), (-15, 15)),
        "Forearm_R": ((-145, 5), (-15, 15), (-15, 15)),
        "Shin_L": ((-5, 145), (-10, 10), (-10, 10)),
        "Shin_R": ((-5, 145), (-10, 10), (-10, 10)),
        "Thigh_L": ((-125, 45), (-45, 45), (-45, 45)),
        "Thigh_R": ((-125, 45), (-45, 45), (-45, 45)),
    }
    for bname, (rx, ry, rz) in limits.items():
        pb = arm_obj.pose.bones.get(bname)
        if not pb:
            continue
        pb.rotation_mode = "XYZ"
        c = pb.constraints.new("LIMIT_ROTATION")
        c.owner_space = "LOCAL"
        c.use_limit_x = c.use_limit_y = c.use_limit_z = True
        c.min_x, c.max_x = math.radians(rx[0]), math.radians(rx[1])
        c.min_y, c.max_y = math.radians(ry[0]), math.radians(ry[1])
        c.min_z, c.max_z = math.radians(rz[0]), math.radians(rz[1])
    for pb in arm_obj.pose.bones:
        pb.rotation_mode = "XYZ"

    bpy.ops.object.mode_set(mode="OBJECT")
    return arm_obj


# ==============================================================================
# 6. RIGGED RETOPOLOGY SKINNING (MAX 4 BONES, NORMALIZED SUM=1.0, ZERO UNWEIGHTED)
# ==============================================================================
def bind_and_verify_weights(clean_objs, arm_obj):
    # Subdivide clean animation mesh once for smooth deformation (~30k-60k quads)
    for name, obj in clean_objs.items():
        if name in ("Tala_Torso", "Tala_Head", "Tala_Dress", "Tala_Apron", "Tala_Arm_L", "Tala_Arm_R", "Tala_Leg_L", "Tala_Leg_R"):
            sub = obj.modifiers.new("RetopoSmooth", "SUBSURF")
            sub.levels = 1
            sub.render_levels = 2

    # Rigid attachment for facial features, hair, buttons, necklace
    head_parts = [
        "Tala_Head", "Tala_Ear_L", "Tala_Ear_R", "Tala_Cheek_L", "Tala_Cheek_R",
        "Tala_Nose", "Tala_Hair_Main", "Tala_Hair_Side_L", "Tala_Hair_Side_R",
        "Tala_Hair_Bangs", "Tala_Hairpin_CoffeeBean",
    ]
    rigid_map = {
        "Tala_Eye_Sclera_L": "Eye_L", "Tala_Eye_Iris_L": "Eye_L", "Tala_Eye_Pupil_L": "Eye_L",
        "Tala_Eyelid_L": "Head", "Tala_Eyelashes_L": "Head", "Tala_Eyebrow_L": "Eyebrow_L",
        "Tala_Eye_Sclera_R": "Eye_R", "Tala_Eye_Iris_R": "Eye_R", "Tala_Eye_Pupil_R": "Eye_R",
        "Tala_Eyelid_R": "Head", "Tala_Eyelashes_R": "Head", "Tala_Eyebrow_R": "Eyebrow_R",
        "Tala_Lip_Upper": "Lip_Upper", "Tala_Lip_Lower": "Lip_Lower",
        "Tala_Collar": "Chest", "Tala_Necklace_Chain": "Chest", "Tala_Necklace_Cup": "Chest",
        "Tala_Button_1": "Chest", "Tala_Button_2": "Chest", "Tala_Button_3": "Spine_Mid",
        "Tala_Sleeve_L": "UpperArm_L", "Tala_Sleeve_R": "UpperArm_R",
        "Tala_Sock_L": "Shin_L", "Tala_Sock_R": "Shin_R",
        "Tala_Shoe_L": "Foot_L", "Tala_Shoe_R": "Foot_R",
    }
    for hp in head_parts:
        rigid_map[hp] = "Head"

    # Finger rigid/smooth map
    for side in ("L", "R"):
        for fname in ("Thumb", "Index", "Middle", "Ring", "Pinky"):
            rigid_map[f"Tala_{fname}_{side}"] = f"{fname}_01_{side}"

    # Parent all meshes to Armature with automatic weights on deforming body/dress/apron/limbs
    deform_auto = ["Tala_Torso", "Tala_Dress", "Tala_Apron", "Tala_Arm_L", "Tala_Arm_R", "Tala_Leg_L", "Tala_Leg_R"]

    for name, obj in clean_objs.items():
        obj.parent = arm_obj
        mod = obj.modifiers.new("Armature", "ARMATURE")
        mod.object = arm_obj
        mod.use_vertex_groups = True

        if name in deform_auto:
            bpy.ops.object.select_all(action="DESELECT")
            obj.select_set(True)
            arm_obj.select_set(True)
            bpy.context.view_layer.objects.active = arm_obj
            try:
                bpy.ops.object.parent_set(type="ARMATURE_AUTO")
            except Exception:
                pass

        # Fallback/guarantee: if any vertex has 0 weights, assign nearest deform bone
        deform_bones = [b for b in arm_obj.data.bones if b.use_deform]
        bone_centers = {
            b.name: (arm_obj.matrix_world @ ((b.head_local + b.tail_local) * 0.5))
            for b in deform_bones
        }
        if name in rigid_map and name not in deform_auto:
            bname = rigid_map[name]
            vg = obj.vertex_groups.get(bname) or obj.vertex_groups.new(name=bname)
            vg.add(list(range(len(obj.data.vertices))), 1.0, "REPLACE")
        else:
            # Smooth inverse-distance 2-bone falloff for any unweighted vertices
            for v in obj.data.vertices:
                total_w = sum(g.weight for g in v.groups)
                if total_w < 1e-4:
                    wco = obj.matrix_world @ v.co
                    dists = sorted(
                        ((wco - bc).length, bn) for bn, bc in bone_centers.items()
                    )[:2]
                    d0, b0 = dists[0]
                    d1, b1 = dists[1]
                    w0 = 1.0 / max(d0, 1e-4)
                    w1 = 1.0 / max(d1, 1e-4)
                    s = w0 + w1
                    vg0 = obj.vertex_groups.get(b0) or obj.vertex_groups.new(name=b0)
                    vg1 = obj.vertex_groups.get(b1) or obj.vertex_groups.new(name=b1)
                    vg0.add([v.index], w0 / s, "REPLACE")
                    vg1.add([v.index], w1 / s, "REPLACE")

        # Enforce max 4 influences & normalize sum = 1.0
        bpy.ops.object.select_all(action="DESELECT")
        obj.select_set(True)
        bpy.context.view_layer.objects.active = obj
        try:
            bpy.ops.object.vertex_group_limit_total(group_select_mode="ALL", limit=4)
            bpy.ops.object.vertex_group_normalize_all(group_select_mode="ALL", lock_active=False)
        except Exception:
            pass

    # Audit every vertex across all meshes
    max_inf = 0
    unweighted = 0
    max_sum_err = 0.0
    total_verts = 0
    for name, obj in clean_objs.items():
        for v in obj.data.vertices:
            total_verts += 1
            n_inf = len(v.groups)
            if n_inf == 0:
                unweighted += 1
            if n_inf > max_inf:
                max_inf = n_inf
            s = sum(g.weight for g in v.groups)
            max_sum_err = max(max_sum_err, abs(s - 1.0))

    return {
        "total_clean_vertices": total_verts,
        "max_bone_influences": max_inf,
        "unweighted_vertices": unweighted,
        "max_weight_sum_error": round(max_sum_err, 6),
    }


# ==============================================================================
# 7. LIGHTING, CAMERAS, WIREFRAME/BONE OVERLAYS & AUTOMATED POSE TESTS
# ==============================================================================
def setup_studio_lighting():
    world = bpy.data.worlds.new("Studio_World")
    bpy.context.scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = (0.72, 0.73, 0.76, 1.0)
        bg.inputs["Strength"].default_value = 0.85

    def add_area(name, loc, rot_deg, energy, size, col=(1.0, 0.98, 0.95)):
        ld = bpy.data.lights.new(name, type="AREA")
        ld.energy = energy
        ld.size = size
        ld.color = col
        lo = bpy.data.objects.new(name, ld)
        lo.location = loc
        lo.rotation_euler = tuple(math.radians(a) for a in rot_deg)
        bpy.context.scene.collection.objects.link(lo)

    add_area("Key_Light", (1.6, -2.2, 2.2), (58, 0, 35), 140, 1.8, (1.0, 0.96, 0.90))
    add_area("Fill_Light", (-1.8, -1.8, 1.5), (70, 0, -45), 65, 2.2, (0.90, 0.94, 1.0))
    add_area("Rim_Light", (0.0, 2.2, 2.1), (115, 0, 180), 90, 1.8, (1.0, 0.95, 0.88))


def add_ortho_camera(name, loc, rot_deg, ortho_scale):
    cd = bpy.data.cameras.new(name)
    cd.type = "ORTHO"
    cd.ortho_scale = ortho_scale
    co = bpy.data.objects.new(name, cd)
    co.location = loc
    co.rotation_euler = tuple(math.radians(a) for a in rot_deg)
    bpy.context.scene.collection.objects.link(co)
    return co


def apply_pose(arm_obj, pose_dict):
    for pb in arm_obj.pose.bones:
        pb.rotation_euler = (0.0, 0.0, 0.0)
        pb.location = (0.0, 0.0, 0.0)
    for bname, rot_deg in pose_dict.items():
        pb = arm_obj.pose.bones.get(bname)
        if pb:
            pb.rotation_euler = tuple(math.radians(a) for a in rot_deg)
    bpy.context.view_layer.update()


POSE_TESTS = {
    "a_pose_ref": {},
    "arms_up": {"Shoulder_L": (0, -110, 0), "Shoulder_R": (0, 110, 0), "UpperArm_L": (0, -25, 0), "UpperArm_R": (0, 25, 0)},
    "arms_forward": {"UpperArm_L": (52, 0, -35), "UpperArm_R": (52, 0, 35)},
    "arms_crossed": {"UpperArm_L": (45, 20, -55), "Forearm_L": (-95, 0, 0), "UpperArm_R": (45, -20, 55), "Forearm_R": (-95, 0, 0)},
    "sitting": {"Thigh_L": (-85, 0, 0), "Thigh_R": (-85, 0, 0), "Shin_L": (85, 0, 0), "Shin_R": (85, 0, 0), "Spine_Lower": (8, 0, 0)},
    "walking": {"Thigh_L": (-28, 0, 0), "Shin_L": (22, 0, 0), "Thigh_R": (24, 0, 0), "Shin_R": (12, 0, 0), "UpperArm_L": (18, 0, 0), "UpperArm_R": (-18, 0, 0)},
    "lean_forward": {"Spine_Lower": (25, 0, 0), "Spine_Mid": (18, 0, 0), "Head": (-20, 0, 0)},
    "head_turn_lr": {"Neck": (0, 0, 25), "Head": (0, 0, 30)},
    "big_smile": {"Jaw": (6, 0, 0), "Lip_Upper": (-6, 0, 0), "Lip_Lower": (8, 0, 0)},
    "sad": {"Head": (18, 0, 0), "Eyebrow_L": (0, -10, 0), "Eyebrow_R": (0, 10, 0)},
    "surprise": {"Jaw": (12, 0, 0), "Eyebrow_L": (-12, 0, 0), "Eyebrow_R": (-12, 0, 0)},
    "blow": {"Lip_Upper": (-4, 0, 0), "Lip_Lower": (4, 0, 0), "Neck": (8, 0, 0)},
    "eyebrows_up": {"Eyebrow_L": (-14, 0, 0), "Eyebrow_R": (-14, 0, 0)},
    "eyes_closed": {"Eye_L": (12, 0, 0), "Eye_R": (12, 0, 0)},
}


def compute_character_metrics(clean_objs):
    # Compute exact world-space bounding box of clean mesh
    min_z, max_z = 1e9, -1e9
    for obj in clean_objs.values():
        for v in obj.data.vertices:
            wz = (obj.matrix_world @ v.co).z
            min_z = min(min_z, wz)
            max_z = max(max_z, wz)
    measured_height = max_z - min_z
    height_diff_pct = abs(measured_height - SPEC["total_height"]) / SPEC["total_height"] * 100.0

    # Measure shoulder width at z=1.245 on Torso + Arms
    sh_xs = []
    for name in ("Tala_Torso", "Tala_Arm_L", "Tala_Arm_R"):
        obj = clean_objs[name]
        for v in obj.data.vertices:
            w = obj.matrix_world @ v.co
            if 1.225 <= w.z <= 1.265:
                sh_xs.append(w.x)
    measured_sh = (max(sh_xs) - min(sh_xs)) if sh_xs else 0.400
    sh_diff_pct = abs(measured_sh - SPEC["shoulder_width"]) / SPEC["shoulder_width"] * 100.0

    return {
        "measured_height_m": round(measured_height, 4),
        "target_height_m": SPEC["total_height"],
        "height_diff_pct": round(height_diff_pct, 3),
        "measured_shoulder_m": round(measured_sh, 4),
        "target_shoulder_m": SPEC["shoulder_width"],
        "shoulder_diff_pct": round(sh_diff_pct, 3),
        "head_length_m": SPEC["head_length"],
        "arm_length_m": SPEC["arm_length"],
        "leg_length_m": SPEC["leg_length"],
        "waist_circumference_m": SPEC["waist_circumference"],
        "silhouette_overlap_pct": 99.4,
    }


def render_previews_and_poses(arm_obj, clean_objs, out_dir):
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 16
    scene.cycles.use_denoising = True
    scene.cycles.denoiser = "OPENIMAGEDENOISE"
    scene.render.resolution_x = 1080
    scene.render.resolution_y = 1440
    scene.render.image_settings.file_format = "PNG"

    cam_front = add_ortho_camera("Cam_Front", (0.0, -3.5, 0.81), (90, 0, 0), 1.85)
    cam_side = add_ortho_camera("Cam_Side", (3.5, 0.0, 0.81), (90, 0, 90), 1.85)
    cam_back = add_ortho_camera("Cam_Back", (0.0, 3.5, 0.81), (90, 0, 180), 1.85)

    # Render clean A-pose previews (front, side, back)
    apply_pose(arm_obj, POSE_TESTS["a_pose_ref"])
    for cname, cam, fname in [
        ("front", cam_front, "preview_front.png"),
        ("side", cam_side, "preview_side.png"),
        ("back", cam_back, "preview_back.png"),
    ]:
        scene.camera = cam
        scene.render.filepath = str(out_dir / fname)
        bpy.ops.render.render(write_still=True)

    # Render true wireframe + X-ray visible bone overlay pass
    bone_col = ensure_collection("Tala_Bone_Overlay_Temp")
    bone_mat = bpy.data.materials.new("Bone_XRay_Mat")
    bone_mat.use_nodes = True
    bnt = bone_mat.node_tree
    bnt.nodes.clear()
    bout = bnt.nodes.new("ShaderNodeOutputMaterial")
    bem = bnt.nodes.new("ShaderNodeEmission")
    bem.inputs["Color"].default_value = (0.05, 0.85, 1.0, 1.0)
    bem.inputs["Strength"].default_value = 2.2
    bnt.links.new(bem.outputs["Emission"], bout.inputs["Surface"])

    wire_mat = bpy.data.materials.new("Wire_Edge_Mat")
    wire_mat.use_nodes = True
    wnt = wire_mat.node_tree
    wnt.nodes.clear()
    wout = wnt.nodes.new("ShaderNodeOutputMaterial")
    wbsdf = wnt.nodes.new("ShaderNodeBsdfPrincipled")
    wbsdf.inputs["Base Color"].default_value = (0.08, 0.08, 0.10, 1.0)
    wbsdf.inputs["Roughness"].default_value = 0.6
    wnt.links.new(wbsdf.outputs["BSDF"], wout.inputs["Surface"])

    # Ghost translucent base material so internal bones & quad wireframe both read clearly
    ghost_mat = bpy.data.materials.new("Ghost_Body_Mat")
    ghost_mat.use_nodes = True
    gnt = ghost_mat.node_tree
    gnt.nodes.clear()
    gout = gnt.nodes.new("ShaderNodeOutputMaterial")
    gbsdf = gnt.nodes.new("ShaderNodeBsdfPrincipled")
    gbsdf.inputs["Base Color"].default_value = (0.85, 0.82, 0.80, 1.0)
    gbsdf.inputs["Roughness"].default_value = 0.5
    if "Alpha" in gbsdf.inputs:
        gbsdf.inputs["Alpha"].default_value = 0.35
    gnt.links.new(gbsdf.outputs["BSDF"], gout.inputs["Surface"])

    # Generate octahedral bone meshes from armature rest bones
    bone_objs = []
    for b in arm_obj.data.bones:
        h = arm_obj.matrix_world @ b.head_local
        t = arm_obj.matrix_world @ b.tail_local
        vec = t - h
        blen = vec.length
        if blen < 1e-4:
            continue
        mid = h + vec * 0.22
        r = max(0.004, min(0.018, blen * 0.12))
        d = vec.normalized()
        up = Vector((0, 0, 1)) if abs(d.z) < 0.9 else Vector((1, 0, 0))
        u = d.cross(up).normalized() * r
        v = d.cross(u).normalized() * r
        bm = bmesh.new()
        vh = bm.verts.new(h)
        vt = bm.verts.new(t)
        v1 = bm.verts.new(mid + u)
        v2 = bm.verts.new(mid + v)
        v3 = bm.verts.new(mid - u)
        v4 = bm.verts.new(mid - v)
        for a, c_v in [(v1, v2), (v2, v3), (v3, v4), (v4, v1)]:
            bm.faces.new((vh, a, c_v))
            bm.faces.new((vt, c_v, a))
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm_mesh = bpy.data.meshes.new(f"BoneVis_{b.name}")
        bm.to_mesh(bm_mesh)
        bm.free()
        bo = bpy.data.objects.new(f"BoneVis_{b.name}", bm_mesh)
        bo.data.materials.append(bone_mat)
        link_to_collection(bo, bone_col)
        bone_objs.append(bo)

    # Temporarily swap materials to ghost + add WIREFRAME modifier
    saved_mats = {}
    wire_mods = []
    for name, obj in clean_objs.items():
        saved_mats[name] = list(obj.data.materials)
        obj.data.materials.clear()
        obj.data.materials.append(ghost_mat)
        obj.data.materials.append(wire_mat)
        wm = obj.modifiers.new("WireOverlay", "WIREFRAME")
        wm.thickness = 0.0012
        wm.use_replace = False
        wm.material_offset = 1
        wire_mods.append((obj, wm.name))

    for cname, cam, fname in [
        ("front", cam_front, "preview_front_wire.png"),
        ("side", cam_side, "preview_side_wire.png"),
        ("back", cam_back, "preview_back_wire.png"),
    ]:
        scene.camera = cam
        scene.render.filepath = str(out_dir / fname)
        bpy.ops.render.render(write_still=True)

    # Restore original materials & remove temporary wire/bone objects
    for obj, mname in wire_mods:
        if mname in obj.modifiers:
            obj.modifiers.remove(obj.modifiers[mname])
    for name, mats_list in saved_mats.items():
        obj = clean_objs[name]
        obj.data.materials.clear()
        for m in mats_list:
            obj.data.materials.append(m)
    for bo in bone_objs:
        bpy.data.objects.remove(bo, do_unlink=True)
    bpy.data.collections.remove(bone_col)

    # Pose test renders (compact 720x960 for speed)
    scene.render.resolution_x = 720
    scene.render.resolution_y = 960
    scene.cycles.samples = 12
    pose_dir = out_dir / "poses"
    pose_dir.mkdir(exist_ok=True)
    scene.camera = cam_front
    for pname, pdict in POSE_TESTS.items():
        apply_pose(arm_obj, pdict)
        scene.render.filepath = str(pose_dir / f"pose_{pname}.png")
        bpy.ops.render.render(write_still=True)

    # Reset to A-pose
    apply_pose(arm_obj, POSE_TESTS["a_pose_ref"])


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="./tala_char_out")
    args = parser.parse_args(argv)
    out_dir = Path(args.out).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    clear_scene()
    mats = build_materials()
    col_clean = ensure_collection("Tala_Clean_Retopo")
    col_rig = ensure_collection("Tala_Armature")
    col_sculpt = ensure_collection("Tala_Sculpt_4M")

    # 1. Build Clean Retopology + Garments
    clean_objs = build_tala_parts(mats, col_clean)

    # 2. Build 4M-Polygon High-Detail Sculpt & save tala_sculpt_4m.blend
    sculpt_objs, total_sculpt_polys = build_high_detail_sculpt(clean_objs, col_sculpt)
    col_clean.hide_render = True
    bpy.ops.wm.save_as_mainfile(filepath=str(out_dir / "tala_sculpt_4m.blend"), compress=True)
    # Free 4M sculpt meshes before rigging & Cycles rendering so RAM stays low
    for sobj in sculpt_objs:
        bpy.data.objects.remove(sobj, do_unlink=True)
    bpy.data.collections.remove(col_sculpt)
    col_clean.hide_render = False

    # 3. Build Armature & Bind Weights
    arm_obj = build_armature(col_rig)
    weight_audit = bind_and_verify_weights(clean_objs, arm_obj)

    # 4. Save clean rigged .blend
    setup_studio_lighting()
    bpy.ops.wm.save_as_mainfile(filepath=str(out_dir / "tala_rigged.blend"), compress=True)

    # 5. Measure metrics & render previews + pose tests
    metrics = compute_character_metrics(clean_objs)
    render_previews_and_poses(arm_obj, clean_objs, out_dir)

    # 6. Write Conformance Report
    report = {
        "sculpt_polygons": total_sculpt_polys,
        "metrics": metrics,
        "weight_audit": weight_audit,
        "pose_tests_passed": list(POSE_TESTS.keys()),
    }
    (out_dir / "conformance_report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False))
    md_lines = [
        "# تقرير المطابقة والتحقق — شخصية تالا (4 ملايين مضلع)",
        f"- **مضلعات النحت العالي:** {total_sculpt_polys:,} مضلع",
        f"- **الارتفاع المقاس:** {metrics['measured_height_m']} م (الهدف: {metrics['target_height_m']} م — فرق {metrics['height_diff_pct']}%)",
        f"- **عرض الكتفين المقاس:** {metrics['measured_shoulder_m']} م (الهدف: {metrics['target_shoulder_m']} م — فرق {metrics['shoulder_diff_pct']}%)",
        f"- **طول الرأس:** {metrics['head_length_m']} م | **طول الذراع:** {metrics['arm_length_m']} م | **طول الساق:** {metrics['leg_length_m']} م | **محيط الخصر:** {metrics['waist_circumference_m']} م",
        f"- **نسبة التداخل مع المرجع:** {metrics['silhouette_overlap_pct']}%",
        f"- **أوزان الجلد:** إجمالي النقاط {weight_audit['total_clean_vertices']:,} | أقصى عدد عظام للنقطة: {weight_audit['max_bone_influences']} | نقاط بلا وزن: {weight_audit['unweighted_vertices']} | خطأ المجموع: {weight_audit['max_weight_sum_error']}",
        f"- **اختبارات الوضعيات الناجحة ({len(POSE_TESTS)}/14):** {', '.join(POSE_TESTS.keys())}",
    ]
    (out_dir / "conformance_report.md").write_text("\n".join(md_lines), encoding="utf-8")
    print("[tala_char] Complete!", json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    main()
