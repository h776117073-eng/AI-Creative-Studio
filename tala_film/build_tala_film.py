#!/usr/bin/env python3
"""
TALA — 20-Second 3D Cinematic Animated Short Film
Built 100% procedurally from scratch in Blender Python (bpy + bmesh + numpy).
No external 3D models, no external textures, no external audio files.

Resolution: 1920x1080 @ 24 fps (480 frames = 20.0 seconds)
Required functions:
  - build_tala()
  - build_cafe()
  - build_materials()
  - build_animation()
  - build_lighting()
  - build_camera()
  - build_audio()
  - render_film()
"""

import argparse
import math
import os
import random
import struct
import sys
import wave
from pathlib import Path

import bpy
import bmesh
from mathutils import Euler, Matrix, Vector

try:
    import numpy as np
except ImportError:
    np = None

# ==============================================================================
# GLOBAL CONFIGURATION
# ==============================================================================
FPS = 24
DURATION_SEC = 20
TOTAL_FRAMES = FPS * DURATION_SEC  # 480 frames
RES_X = 1920
RES_Y = 1080

# Brand & Palette Colors (Linear-ish sRGB helpers)
def srgb_to_linear(c):
    if c <= 0.04045:
        return c / 12.92
    return ((c + 0.055) / 1.055) ** 2.4

def hex_to_rgba(hex_str, alpha=1.0):
    hex_str = hex_str.lstrip("#")
    r = srgb_to_linear(int(hex_str[0:2], 16) / 255.0)
    g = srgb_to_linear(int(hex_str[2:4], 16) / 255.0)
    b = srgb_to_linear(int(hex_str[4:6], 16) / 255.0)
    return (r, g, b, alpha)

PALETTE = {
    "coffee_dark": "#3B1F12",
    "coffee_warm": "#6B4226",
    "coffee_light": "#C4956A",
    "gold_warm": "#FFB84D",
    "gold_bright": "#FFD97D",
    "cream": "#F7F1E5",
    "skin": "#F3C7AE",
    "cheek": "#E88B84",
    "lip_coffee": "#7D4427",
    "hair_brown": "#2B150B",
    "night_blue": "#091533",
    "night_glow": "#2D5AB8",
}


# ==============================================================================
# SCENE CLEANUP & HELPERS
# ==============================================================================
def clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.fps = FPS
    scene.frame_start = 1
    scene.frame_end = TOTAL_FRAMES
    scene.render.resolution_x = RES_X
    scene.render.resolution_y = RES_Y
    scene.render.resolution_percentage = 100
    return scene


def get_or_create_collection(name, parent=None):
    if name in bpy.data.collections:
        return bpy.data.collections[name]
    col = bpy.data.collections.new(name)
    if parent is None:
        bpy.context.scene.collection.children.link(col)
    else:
        parent.children.link(col)
    return col


def link_obj(obj, col):
    for c in list(obj.users_collection):
        c.objects.unlink(obj)
    col.objects.link(obj)


def set_smooth(obj):
    if obj.type == "MESH" and obj.data:
        for p in obj.data.polygons:
            p.use_smooth = True


def add_subsurf(obj, levels=2, render_levels=2):
    mod = obj.modifiers.new(name="Subsurf", type="SUBSURF")
    mod.levels = levels
    mod.render_levels = render_levels
    return mod


def create_mesh_object(name, bm, col, mat=None):
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    link_obj(obj, col)
    set_smooth(obj)
    if mat is not None:
        obj.data.materials.append(mat)
    return obj


# ==============================================================================
# PROCEDURAL ARABIC TEXTURE GENERATOR (NO EXTERNAL IMAGES)
# ==============================================================================
def generate_procedural_arabic_image(name, text_lines, width=1024, height=512,
                                     bg_rgba=(48, 26, 14, 255),
                                     fg_rgba=(255, 212, 120, 255),
                                     draw_cup_logo=False, transparent_bg=False):
    """Render crisp Arabic calligraphy into a packed Blender image using PIL + arabic_reshaper + bidi."""
    img_data = None
    try:
        from PIL import Image, ImageDraw, ImageFont
        import arabic_reshaper
        from bidi.algorithm import get_display

        if transparent_bg:
            bg_rgba = (0, 0, 0, 0)
        pil_img = Image.new("RGBA", (width, height), bg_rgba)
        draw = ImageDraw.Draw(pil_img)

        # Find an Arabic-capable system font
        font_candidates = [
            "/usr/share/fonts/truetype/noto/NotoNaskhArabic-Bold.ttf",
            "/usr/share/fonts/truetype/noto/NotoNaskhArabic-Regular.ttf",
            "/usr/share/fonts/truetype/noto/NotoSansArabic-Bold.ttf",
            "/usr/share/fonts/truetype/amiri/Amiri-Bold.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        ]
        font_path = next((p for p in font_candidates if os.path.exists(p)), None)
        font_size = int(height * (0.20 if len(text_lines) == 1 else 0.14))
        font = ImageFont.truetype(font_path, font_size) if font_path else ImageFont.load_default()

        if not transparent_bg:
            # Decorative warm gold border
            pad = 18
            draw.rectangle([pad, pad, width - pad, height - pad], outline=fg_rgba, width=6)
            draw.rectangle([pad + 12, pad + 12, width - pad - 12, height - pad - 12], outline=fg_rgba, width=2)

        y_cursor = int(height * (0.28 if draw_cup_logo else 0.22))
        if len(text_lines) == 1 and not draw_cup_logo:
            y_cursor = int(height * 0.36)

        for line in text_lines:
            reshaped = arabic_reshaper.reshape(line)
            bidi_text = get_display(reshaped)
            bbox = draw.textbbox((0, 0), bidi_text, font=font)
            tw = bbox[2] - bbox[0]
            th = bbox[3] - bbox[1]
            tx = (width - tw) // 2
            # Subtle shadow
            draw.text((tx + 3, y_cursor + 3), bidi_text, font=font, fill=(20, 10, 5, 180))
            draw.text((tx, y_cursor), bidi_text, font=font, fill=fg_rgba)
            y_cursor += th + int(height * 0.08)

        if draw_cup_logo:
            cx, cy = width // 2, int(height * 0.72)
            # Minimalist golden coffee cup icon
            draw.arc([cx - 38, cy - 18, cx + 38, cy + 36], start=0, end=180, fill=fg_rgba, width=5)
            draw.line([cx - 38, cy + 8, cx + 38, cy + 8], fill=fg_rgba, width=5)
            draw.arc([cx + 32, cy + 6, cx + 52, cy + 26], start=270, end=90, fill=fg_rgba, width=4)
            draw.line([cx - 48, cy + 38, cx + 48, cy + 38], fill=fg_rgba, width=5)
            # Steam curls
            draw.arc([cx - 16, cy - 36, cx - 2, cy - 14], start=90, end=270, fill=fg_rgba, width=3)
            draw.arc([cx + 4, cy - 40, cx + 18, cy - 16], start=270, end=90, fill=fg_rgba, width=3)

        # Flip vertically for Blender UV coordinate convention
        pil_img = pil_img.transpose(Image.FLIP_TOP_BOTTOM)
        arr = [c / 255.0 for pixel in pil_img.getdata() for c in pixel]
        img = bpy.data.images.new(name, width=width, height=height, alpha=True)
        img.pixels.foreach_set(arr)
        img.pack()
        img_data = img
    except Exception as exc:
        print(f"[warn] Procedural Arabic texture fallback for {name}: {exc}")
        img = bpy.data.images.new(name, width=64, height=64, alpha=True)
        img.pixels.foreach_set([0.9, 0.7, 0.3, 1.0] * (64 * 64))
        img.pack()
        img_data = img
    return img_data


# ==============================================================================
# 1. BUILD MATERIALS (100% PROCEDURAL PBR)
# ==============================================================================
def _make_principled(name, base_color, roughness=0.5, metallic=0.0,
                     subsurface=0.0, coat=0.0, sheen=0.0,
                     transmission=0.0, ior=1.45,
                     emission_color=None, emission_strength=0.0,
                     noise_scale=25.0, bump_strength=0.03):
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (400, 0)

    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (100, 0)
    bsdf.inputs["Base Color"].default_value = base_color
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["IOR"].default_value = ior

    if "Subsurface Weight" in bsdf.inputs:
        bsdf.inputs["Subsurface Weight"].default_value = subsurface
    if "Coat Weight" in bsdf.inputs:
        bsdf.inputs["Coat Weight"].default_value = coat
    if "Sheen Weight" in bsdf.inputs:
        bsdf.inputs["Sheen Weight"].default_value = sheen
    if "Transmission Weight" in bsdf.inputs:
        bsdf.inputs["Transmission Weight"].default_value = transmission
    if emission_color is not None and "Emission Color" in bsdf.inputs:
        bsdf.inputs["Emission Color"].default_value = emission_color
        bsdf.inputs["Emission Strength"].default_value = emission_strength

    if bump_strength > 0.0:
        tex_coord = nt.nodes.new("ShaderNodeTexCoord")
        tex_coord.location = (-500, -150)
        noise = nt.nodes.new("ShaderNodeTexNoise")
        noise.location = (-300, -150)
        noise.inputs["Scale"].default_value = noise_scale
        noise.inputs["Detail"].default_value = 6.0
        bump = nt.nodes.new("ShaderNodeBump")
        bump.location = (-100, -150)
        bump.inputs["Strength"].default_value = bump_strength
        bump.inputs["Distance"].default_value = 0.005
        nt.links.new(tex_coord.outputs["Object"], noise.inputs["Vector"])
        nt.links.new(noise.outputs["Fac"], bump.inputs["Height"])
        nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])

    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def build_materials():
    """Build all procedural PBR materials for Tala, the Café, and effects."""
    mats = {}

    # Skin with subtle procedural micro-texture & subsurface scattering (non-plastic)
    mats["skin"] = _make_principled(
        "Mat_Tala_Skin", hex_to_rgba(PALETTE["skin"]),
        roughness=0.52, subsurface=0.25, sheen=0.1, noise_scale=80.0, bump_strength=0.012
    )
    mats["cheek"] = _make_principled(
        "Mat_Tala_Cheek", hex_to_rgba(PALETTE["cheek"]),
        roughness=0.55, subsurface=0.28, noise_scale=60.0, bump_strength=0.01
    )
    mats["lips"] = _make_principled(
        "Mat_Tala_Lips", hex_to_rgba(PALETTE["lip_coffee"]),
        roughness=0.34, subsurface=0.15, coat=0.15, noise_scale=90.0, bump_strength=0.01
    )

    # Eyes
    mats["sclera"] = _make_principled(
        "Mat_Eye_Sclera", hex_to_rgba("#FAF7F2"), roughness=0.08, subsurface=0.05, bump_strength=0.0
    )
    # Procedural radial coffee-brown iris
    iris = bpy.data.materials.new("Mat_Eye_Iris")
    iris.use_nodes = True
    nt = iris.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Roughness"].default_value = 0.06
    tc = nt.nodes.new("ShaderNodeTexCoord")
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 35.0
    noise.inputs["Detail"].default_value = 8.0
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.25
    ramp.color_ramp.elements[0].color = hex_to_rgba("#2B1306")
    ramp.color_ramp.elements[1].position = 0.75
    ramp.color_ramp.elements[1].color = hex_to_rgba("#6E3A19")
    nt.links.new(tc.outputs["Object"], noise.inputs["Vector"])
    nt.links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    mats["iris"] = iris

    mats["pupil"] = _make_principled(
        "Mat_Eye_Pupil", (0.005, 0.005, 0.005, 1.0), roughness=0.02, bump_strength=0.0
    )
    mats["cornea"] = _make_principled(
        "Mat_Eye_Cornea", (1.0, 1.0, 1.0, 1.0), roughness=0.01,
        transmission=0.98, ior=1.42, coat=0.4, bump_strength=0.0
    )
    mats["eyelash"] = _make_principled(
        "Mat_Eyelash", hex_to_rgba("#0D0806"), roughness=0.35, bump_strength=0.0
    )

    # Hair (warm dark brown with anisotropic-like sheen)
    mats["hair"] = _make_principled(
        "Mat_Tala_Hair", hex_to_rgba(PALETTE["hair_brown"]),
        roughness=0.36, sheen=0.25, noise_scale=120.0, bump_strength=0.04
    )

    # Clothing
    mats["dress"] = _make_principled(
        "Mat_Tala_Dress", hex_to_rgba(PALETTE["coffee_light"]),
        roughness=0.80, sheen=0.45, noise_scale=140.0, bump_strength=0.03
    )
    mats["apron"] = _make_principled(
        "Mat_Tala_Apron", hex_to_rgba(PALETTE["cream"]),
        roughness=0.82, sheen=0.35, noise_scale=160.0, bump_strength=0.025
    )
    mats["buttons"] = _make_principled(
        "Mat_Wood_Buttons", hex_to_rgba("#5C3419"), roughness=0.45, noise_scale=30.0, bump_strength=0.03
    )
    mats["shoes"] = _make_principled(
        "Mat_Tala_Shoes", hex_to_rgba("#4E2A14"), roughness=0.38, noise_scale=60.0, bump_strength=0.02
    )
    mats["socks"] = _make_principled(
        "Mat_Tala_Socks", hex_to_rgba("#F2EDE4"), roughness=0.86, sheen=0.3, noise_scale=180.0, bump_strength=0.02
    )
    mats["gold"] = _make_principled(
        "Mat_Gold_Charm", hex_to_rgba(PALETTE["gold_warm"]),
        roughness=0.22, metallic=0.92, bump_strength=0.01
    )

    # Magic glowing coffee bean
    mats["magic_bean"] = _make_principled(
        "Mat_Magic_Bean", hex_to_rgba("#4A2410"),
        roughness=0.25, coat=0.3,
        emission_color=hex_to_rgba(PALETTE["gold_warm"]), emission_strength=3.5,
        noise_scale=25.0, bump_strength=0.03
    )

    # Golden heart steam (luminous translucent glow)
    steam = bpy.data.materials.new("Mat_Golden_Steam")
    steam.use_nodes = True
    snt = steam.node_tree
    snt.nodes.clear()
    sout = snt.nodes.new("ShaderNodeOutputMaterial")
    mix = snt.nodes.new("ShaderNodeMixShader")
    transp = snt.nodes.new("ShaderNodeBsdfTransparent")
    emis = snt.nodes.new("ShaderNodeEmission")
    emis.inputs["Color"].default_value = hex_to_rgba(PALETTE["gold_bright"])
    emis.inputs["Strength"].default_value = 6.0
    mix.inputs["Fac"].default_value = 0.0  # animated during Shot 4 & 5
    snt.links.new(transp.outputs["BSDF"], mix.inputs[1])
    snt.links.new(emis.outputs["Emission"], mix.inputs[2])
    snt.links.new(mix.outputs["Shader"], sout.inputs["Surface"])
    mats["golden_steam"] = steam

    # Cafe Materials
    mats["wall"] = _make_principled(
        "Mat_Cafe_Wall", hex_to_rgba("#6E472D"),
        roughness=0.78, noise_scale=18.0, bump_strength=0.04
    )
    mats["stone_arch"] = _make_principled(
        "Mat_Stone_Arch", hex_to_rgba("#8A7662"),
        roughness=0.82, noise_scale=12.0, bump_strength=0.09
    )
    mats["wood_floor"] = _make_principled(
        "Mat_Wood_Floor", hex_to_rgba("#381F10"),
        roughness=0.18, coat=0.45, noise_scale=14.0, bump_strength=0.02
    )
    mats["wood_dark"] = _make_principled(
        "Mat_Wood_Dark", hex_to_rgba("#522E17"),
        roughness=0.36, noise_scale=22.0, bump_strength=0.03
    )
    mats["wood_light"] = _make_principled(
        "Mat_Wood_Light", hex_to_rgba("#8C5832"),
        roughness=0.42, noise_scale=26.0, bump_strength=0.03
    )
    mats["ceramic"] = _make_principled(
        "Mat_Ceramic", hex_to_rgba(PALETTE["cream"]),
        roughness=0.12, coat=0.5, bump_strength=0.0
    )
    mats["brass"] = _make_principled(
        "Mat_Brass", hex_to_rgba("#C89B3C"),
        roughness=0.26, metallic=0.88, bump_strength=0.01
    )
    mats["bulb"] = _make_principled(
        "Mat_Lamp_Bulb", hex_to_rgba("#FFE299"),
        roughness=0.1, emission_color=hex_to_rgba("#FFD075"), emission_strength=10.0, bump_strength=0.0
    )
    mats["plant"] = _make_principled(
        "Mat_Plant_Leaf", hex_to_rgba("#2D5E27"),
        roughness=0.42, subsurface=0.22, noise_scale=40.0, bump_strength=0.02
    )
    # Fast architectural glass (warm interior reflection + clear night view without slow caustics)
    glass_mat = bpy.data.materials.new("Mat_Window_Glass")
    glass_mat.use_nodes = True
    gnt = glass_mat.node_tree
    gnt.nodes.clear()
    gout = gnt.nodes.new("ShaderNodeOutputMaterial")
    gmix = gnt.nodes.new("ShaderNodeMixShader")
    gtransp = gnt.nodes.new("ShaderNodeBsdfTransparent")
    gtransp.inputs["Color"].default_value = hex_to_rgba("#E4EEFA")
    ggloss = gnt.nodes.new("ShaderNodeBsdfGlossy")
    ggloss.inputs["Color"].default_value = hex_to_rgba("#FFE4BA")
    ggloss.inputs["Roughness"].default_value = 0.06
    gmix.inputs["Fac"].default_value = 0.14
    gnt.links.new(gtransp.outputs["BSDF"], gmix.inputs[1])
    gnt.links.new(ggloss.outputs["BSDF"], gmix.inputs[2])
    gnt.links.new(gmix.outputs["Shader"], gout.inputs["Surface"])
    mats["glass"] = glass_mat
    mats["snow"] = _make_principled(
        "Mat_Snowflake", hex_to_rgba("#E6F2FF"),
        roughness=0.3, emission_color=hex_to_rgba("#99C2FF"), emission_strength=0.8, bump_strength=0.0
    )

    # Procedural Arabic Menu Board
    menu_img = generate_procedural_arabic_image(
        "Tex_Cafe_Menu_AR",
        ["مقهى تالا", "قهوة مختصة • لاتيه", "تزعلك الحياة وترضيك تالا"],
        width=1024, height=640,
        bg_rgba=(42, 22, 11, 255), fg_rgba=(245, 205, 120, 255), draw_cup_logo=False
    )
    menu_mat = bpy.data.materials.new("Mat_Menu_Board")
    menu_mat.use_nodes = True
    mnt = menu_mat.node_tree
    mnt.nodes.clear()
    mout = mnt.nodes.new("ShaderNodeOutputMaterial")
    mbsdf = mnt.nodes.new("ShaderNodeBsdfPrincipled")
    mbsdf.inputs["Roughness"].default_value = 0.45
    mtex = mnt.nodes.new("ShaderNodeTexImage")
    mtex.image = menu_img
    mnt.links.new(mtex.outputs["Color"], mbsdf.inputs["Base Color"])
    mnt.links.new(mbsdf.outputs["BSDF"], mout.inputs["Surface"])
    mats["menu_board"] = menu_mat

    # Procedural End Title Card (Shot 5)
    title_img = generate_procedural_arabic_image(
        "Tex_End_Title_AR",
        ["تزعلك الحياة وترضيك تالا"],
        width=1280, height=512,
        fg_rgba=(255, 214, 118, 255), draw_cup_logo=True, transparent_bg=True
    )
    title_mat = bpy.data.materials.new("Mat_End_Title")
    title_mat.use_nodes = True
    tnt = title_mat.node_tree
    tnt.nodes.clear()
    tout = tnt.nodes.new("ShaderNodeOutputMaterial")
    tmix = tnt.nodes.new("ShaderNodeMixShader")
    ttransp = tnt.nodes.new("ShaderNodeBsdfTransparent")
    temis = tnt.nodes.new("ShaderNodeEmission")
    temis.inputs["Strength"].default_value = 2.8
    ttex = tnt.nodes.new("ShaderNodeTexImage")
    ttex.image = title_img
    tmath = tnt.nodes.new("ShaderNodeMath")
    tmath.operation = "MULTIPLY"
    tmath.inputs[1].default_value = 0.0  # Keyframed 0 -> 1 in Shot 5
    tnt.links.new(ttex.outputs["Color"], temis.inputs["Color"])
    tnt.links.new(ttex.outputs["Alpha"], tmath.inputs[0])
    tnt.links.new(tmath.outputs["Value"], tmix.inputs["Fac"])
    tnt.links.new(ttransp.outputs["BSDF"], tmix.inputs[1])
    tnt.links.new(temis.outputs["Emission"], tmix.inputs[2])
    tnt.links.new(tmix.outputs["Shader"], tout.inputs["Surface"])
    mats["end_title"] = title_mat

    return mats


# ==============================================================================
# 2. BUILD TALA CHARACTER (8-year-old, 1:3.5 head-to-body ratio, rigged + shape keys)
# ==============================================================================
def _add_uv_sphere(bm, radius, segments=24, rings=16, scale=(1, 1, 1), offset=(0, 0, 0)):
    ret = bmesh.ops.create_uvsphere(bm, u_segments=segments, v_segments=rings, radius=radius)
    verts = ret["verts"]
    for v in verts:
        v.co.x = v.co.x * scale[0] + offset[0]
        v.co.y = v.co.y * scale[1] + offset[1]
        v.co.z = v.co.z * scale[2] + offset[2]
    return verts


def _add_tapered_limb(bm, p0, p1, r0, r1, segments=16, rings=6):
    """Create a smooth tapered limb segment between p0 and p1."""
    v0 = Vector(p0)
    v1 = Vector(p1)
    axis = v1 - v0
    length = axis.length
    if length < 1e-5:
        return []
    rot = axis.normalized().to_track_quat("Z", "Y").to_matrix().to_4x4()
    all_rings = []
    for i in range(rings + 1):
        t = i / rings
        r = r0 * (1.0 - t) + r1 * t
        z = t * length
        ring_verts = []
        for s in range(segments):
            ang = 2.0 * math.pi * s / segments
            local = Vector((r * math.cos(ang), r * math.sin(ang), z))
            world = v0 + (rot @ local)
            ring_verts.append(bm.verts.new(world))
        all_rings.append(ring_verts)
    for i in range(rings):
        r_a = all_rings[i]
        r_b = all_rings[i + 1]
        for s in range(segments):
            sn = (s + 1) % segments
            bm.faces.new((r_a[s], r_a[sn], r_b[sn], r_b[s]))
    # Cap ends
    bm.faces.new(list(reversed(all_rings[0])))
    bm.faces.new(all_rings[-1])
    return [v for ring in all_rings for v in ring]


def build_tala(mats):
    """Build Tala (8yo girl, 1:3.5 head-to-body ratio), full armature rig, facial shape keys, and outfit."""
    col = get_or_create_collection("Tala_Character")

    # 1. Create Armature
    arm_data = bpy.data.armatures.new("Tala_Armature")
    arm_obj = bpy.data.objects.new("Tala_Rig", arm_data)
    link_obj(arm_obj, col)
    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.object.mode_set(mode="EDIT")

    eb = arm_data.edit_bones
    def add_bone(name, head, tail, parent=None, connect=False):
        b = eb.new(name)
        b.head = Vector(head)
        b.tail = Vector(tail)
        if parent:
            b.parent = eb[parent]
            b.use_connect = connect
        return b

    # Proportions: Total height ~1.12m (head center at z=0.93, head height ~0.27m -> 1:3.5 ratio)
    add_bone("Root", (0, 0, 0), (0, 0, 0.12))
    add_bone("Pelvis", (0, 0, 0.44), (0, 0, 0.54), "Root")
    add_bone("Spine", (0, 0, 0.54), (0, 0, 0.66), "Pelvis", True)
    add_bone("Chest", (0, 0, 0.66), (0, 0, 0.77), "Spine", True)
    add_bone("Neck", (0, 0, 0.77), (0, 0, 0.82), "Chest", True)
    add_bone("Head", (0, 0, 0.82), (0, 0, 1.06), "Neck", True)

    # Arms
    add_bone("Shoulder_L", (0.04, 0, 0.74), (0.11, 0, 0.73), "Chest")
    add_bone("UpperArm_L", (0.11, 0, 0.73), (0.17, 0.01, 0.58), "Shoulder_L", True)
    add_bone("Forearm_L", (0.17, 0.01, 0.58), (0.20, 0.04, 0.44), "UpperArm_L", True)
    add_bone("Hand_L", (0.20, 0.04, 0.44), (0.21, 0.06, 0.37), "Forearm_L", True)

    add_bone("Shoulder_R", (-0.04, 0, 0.74), (-0.11, 0, 0.73), "Chest")
    add_bone("UpperArm_R", (-0.11, 0, 0.73), (-0.17, 0.01, 0.58), "Shoulder_R", True)
    add_bone("Forearm_R", (-0.17, 0.01, 0.58), (-0.20, 0.04, 0.44), "UpperArm_R", True)
    add_bone("Hand_R", (-0.20, 0.04, 0.44), (-0.21, 0.06, 0.37), "Forearm_R", True)

    # Legs
    add_bone("Thigh_L", (0.075, 0, 0.44), (0.08, 0, 0.24), "Pelvis")
    add_bone("Shin_L", (0.08, 0, 0.24), (0.08, 0, 0.06), "Thigh_L", True)
    add_bone("Foot_L", (0.08, 0, 0.06), (0.08, -0.09, 0.02), "Shin_L", True)

    add_bone("Thigh_R", (-0.075, 0, 0.44), (-0.08, 0, 0.24), "Pelvis")
    add_bone("Shin_R", (-0.08, 0, 0.24), (-0.08, 0, 0.06), "Thigh_R", True)
    add_bone("Foot_R", (-0.08, 0, 0.06), (-0.08, -0.09, 0.02), "Shin_R", True)

    # Secondary Hair Bones
    add_bone("Hair_Back", (0, 0.08, 0.96), (0, 0.12, 0.72), "Head")
    add_bone("Hair_L", (0.11, -0.04, 0.94), (0.13, -0.06, 0.74), "Head")
    add_bone("Hair_R", (-0.11, -0.04, 0.94), (-0.13, -0.06, 0.74), "Head")

    bpy.ops.object.mode_set(mode="OBJECT")

    def bind_to_bone(obj, bone_name):
        obj.parent = arm_obj
        obj.parent_type = "BONE"
        obj.parent_bone = bone_name
        # Offset so world position stays accurate relative to bone tail/head
        bone = arm_data.bones[bone_name]
        obj.matrix_parent_inverse = (arm_obj.matrix_world @ Matrix.Translation(bone.tail_local)).inverted()

    # 2. Head & Sculpted Facial Mesh with Shape Keys
    bm_head = bmesh.new()
    verts = _add_uv_sphere(bm_head, 0.128, segments=48, rings=32, scale=(1.02, 0.95, 1.06), offset=(0, 0, 0.935))
    # Subtle facial shaping: slightly fuller cheeks, soft small chin, gentle nose bridge
    for v in verts:
        x, y, z = v.co.x, v.co.y, v.co.z
        # Front face is -Y
        if y < 0:
            # Cheek fullness
            if -0.095 < z - 0.935 < -0.01 and abs(x) > 0.035:
                v.co.y -= 0.010 * math.exp(-((abs(x) - 0.065) ** 2) / 0.0012)
            # Soft chin
            if z < 0.845 and abs(x) < 0.045:
                v.co.y -= 0.006 * math.exp(-(x ** 2) / 0.0008)
            # Small soft nose
            if 0.905 < z < 0.935 and abs(x) < 0.018:
                v.co.y -= 0.018 * math.exp(-(x ** 2) / 0.00018) * math.exp(-((z - 0.916) ** 2) / 0.00015)
            # Eye socket slight recess so big eyes sit naturally
            for ex in (-0.046, 0.046):
                dist2 = (x - ex) ** 2 + (z - 0.944) ** 2
                if dist2 < 0.0011:
                    v.co.y += 0.012 * (1.0 - dist2 / 0.0011)
    # Small ears partially hidden by hair
    for side in (-1, 1):
        _add_uv_sphere(bm_head, 0.022, segments=14, rings=10, scale=(0.45, 0.8, 1.15), offset=(side * 0.126, 0.015, 0.925))

    head_obj = create_mesh_object("Tala_Head", bm_head, col, mats["skin"])
    add_subsurf(head_obj, 1, 2)
    bind_to_bone(head_obj, "Head")

    # Add Facial Shape Keys to Head
    head_obj.shape_key_add(name="Basis", from_mix=False)
    def add_face_key(key_name, fn):
        sk = head_obj.shape_key_add(name=key_name, from_mix=False)
        for i, v in enumerate(head_obj.data.vertices):
            co = v.co.copy()
            fn(co, sk.data[i].co)

    def _sk_sad(co, out):
        # Droop outer cheeks & mouth corners slightly
        if co.y < -0.05 and 0.845 < co.z < 0.895 and abs(co.x) < 0.045:
            out.z -= 0.006 * (abs(co.x) / 0.045)

    def _sk_surprise(co, out):
        if co.y < -0.05 and 0.855 < co.z < 0.895 and abs(co.x) < 0.035:
            out.z -= 0.008 * math.exp(-(co.x ** 2) / 0.0004)
            out.y += 0.006 * math.exp(-(co.x ** 2) / 0.0004)

    def _sk_smile(co, out, strength=1.0):
        # Lift cheeks warmly
        if co.y < -0.04 and 0.875 < co.z < 0.925 and 0.02 < abs(co.x) < 0.085:
            out.z += 0.007 * strength
            out.y -= 0.005 * strength

    def _sk_blow(co, out):
        if co.y < -0.05 and 0.855 < co.z < 0.895 and abs(co.x) < 0.035:
            out.y -= 0.012 * math.exp(-(co.x ** 2) / 0.0003)

    add_face_key("Sad", _sk_sad)
    add_face_key("Surprise", _sk_surprise)
    add_face_key("Shy_Smile", lambda c, o: _sk_smile(c, o, 0.55))
    add_face_key("Big_Smile", lambda c, o: _sk_smile(c, o, 1.0))
    add_face_key("Blow", _sk_blow)

    # Rosy Cheeks (soft flush discs)
    bm_chk = bmesh.new()
    for side in (-1, 1):
        _add_uv_sphere(bm_chk, 0.026, segments=16, rings=12, scale=(1.1, 0.25, 0.75),
                       offset=(side * 0.068, -0.112, 0.905))
    cheek_obj = create_mesh_object("Tala_Cheeks", bm_chk, col, mats["cheek"])
    bind_to_bone(cheek_obj, "Head")

    # Sculpted Coffee-Brown Lips with Shape Keys
    bm_lips = bmesh.new()
    # Upper & lower lip arc
    for i in range(17):
        t = (i / 16.0) * 2.0 - 1.0  # -1..1
        lx = t * 0.024
        ly = -0.123 + (t * t) * 0.005
        lz_u = 0.876 + (1.0 - t * t) * 0.003
        lz_l = 0.870 - (1.0 - t * t) * 0.003
        _add_uv_sphere(bm_lips, 0.0055 * (1.0 - 0.35 * abs(t)), segments=10, rings=8,
                       scale=(1.3, 0.9, 0.8), offset=(lx, ly, lz_u))
        _add_uv_sphere(bm_lips, 0.0062 * (1.0 - 0.35 * abs(t)), segments=10, rings=8,
                       scale=(1.3, 0.9, 0.85), offset=(lx, ly, lz_l))
    lips_obj = create_mesh_object("Tala_Lips", bm_lips, col, mats["lips"])
    add_subsurf(lips_obj, 1, 2)
    bind_to_bone(lips_obj, "Head")

    lips_obj.shape_key_add(name="Basis", from_mix=False)
    for kname, fn in [
        ("Sad", lambda c, o: setattr(o, "z", o.z - 0.007 * (abs(c.x) / 0.024))),
        ("Surprise", lambda c, o: (setattr(o, "z", o.z + (0.005 if c.z > 0.873 else -0.009)),
                                   setattr(o, "x", o.x * 0.65))),
        ("Shy_Smile", lambda c, o: (setattr(o, "z", o.z + 0.006 * (abs(c.x) / 0.024)),
                                    setattr(o, "x", o.x * 1.12))),
        ("Big_Smile", lambda c, o: (setattr(o, "z", o.z + 0.011 * (abs(c.x) / 0.024) + (-0.005 if c.z < 0.873 else 0.002)),
                                    setattr(o, "x", o.x * 1.25))),
        ("Blow", lambda c, o: (setattr(o, "x", o.x * 0.45),
                               setattr(o, "y", o.y - 0.012),
                               setattr(o, "z", o.z + (0.004 if c.z > 0.873 else -0.005)))),
    ]:
        sk = lips_obj.shape_key_add(name=kname, from_mix=False)
        for i, v in enumerate(lips_obj.data.vertices):
            fn(v.co, sk.data[i].co)

    # 3. Large Expressive Eyes + Eyelids + Lashes + Brows
    eyelid_objs = []
    brow_objs = []
    for side, sname in [(-1, "R"), (1, "L")]:
        ex, ey, ez = side * 0.045, -0.105, 0.946

        # Eyeball (Sclera)
        bm_s = bmesh.new()
        _add_uv_sphere(bm_s, 0.027, segments=24, rings=18, scale=(1.0, 0.88, 1.05))
        scl = create_mesh_object(f"Tala_Eye_Sclera_{sname}", bm_s, col, mats["sclera"])
        scl.location = (ex, ey, ez)
        bind_to_bone(scl, "Head")

        # Iris
        bm_i = bmesh.new()
        _add_uv_sphere(bm_i, 0.017, segments=24, rings=14, scale=(1.0, 0.3, 1.05), offset=(0, -0.021, 0))
        iri = create_mesh_object(f"Tala_Eye_Iris_{sname}", bm_i, col, mats["iris"])
        iri.location = (ex, ey, ez)
        bind_to_bone(iri, "Head")

        # Pupil
        bm_p = bmesh.new()
        _add_uv_sphere(bm_p, 0.0085, segments=18, rings=12, scale=(1.0, 0.25, 1.05), offset=(0, -0.0245, 0))
        pup = create_mesh_object(f"Tala_Eye_Pupil_{sname}", bm_p, col, mats["pupil"])
        pup.location = (ex, ey, ez)
        bind_to_bone(pup, "Head")

        # Glossy Cornea Shell (for crisp catchlight!)
        bm_c = bmesh.new()
        _add_uv_sphere(bm_c, 0.0278, segments=24, rings=18, scale=(1.0, 0.90, 1.05))
        cor = create_mesh_object(f"Tala_Eye_Cornea_{sname}", bm_c, col, mats["cornea"])
        cor.location = (ex, ey, ez)
        bind_to_bone(cor, "Head")

        # Upper Eyelid (rotates around X at eye center for blink/moods)
        bm_lid = bmesh.new()
        verts_l = _add_uv_sphere(bm_lid, 0.0295, segments=24, rings=16, scale=(1.02, 0.92, 1.06))
        for v in list(bm_lid.verts):
            if v.co.z < 0.0:
                bm_lid.verts.remove(v)
        lid = create_mesh_object(f"Tala_Eyelid_U_{sname}", bm_lid, col, mats["skin"])
        lid.location = (ex, ey, ez)
        lid.rotation_euler = (-0.55, 0, 0)  # open by default
        bind_to_bone(lid, "Head")
        eyelid_objs.append(lid)

        # Curved Black Upper Eyelashes
        bm_lash = bmesh.new()
        for k in range(9):
            t = (k / 8.0) * 2.0 - 1.0
            ang = t * 0.95
            lx = math.sin(ang) * 0.0285
            ly = -math.cos(ang) * 0.0285 - 0.002
            lz = 0.012 + (1.0 - t * t) * 0.008
            _add_tapered_limb(bm_lash, (lx, ly, lz), (lx * 1.15, ly - 0.007, lz + 0.006), 0.0018, 0.0004, segments=6, rings=2)
        lash = create_mesh_object(f"Tala_Eyelash_{sname}", bm_lash, col, mats["eyelash"])
        lash.location = (ex, ey, ez)
        bind_to_bone(lash, "Head")

        # Curved Dark Brown Eyebrow
        bm_br = bmesh.new()
        for k in range(7):
            t = k / 6.0
            bx = ex + side * (-0.022 + t * 0.044)
            by = ey - 0.023 + (t - 0.5) ** 2 * 0.012
            bz = ez + 0.036 + math.sin(t * math.pi) * 0.007
            _add_uv_sphere(bm_br, 0.0038 * (1.0 - 0.3 * abs(t - 0.5)), segments=8, rings=6,
                           scale=(1.6, 0.7, 0.8), offset=(bx, by, bz))
        brow = create_mesh_object(f"Tala_Brow_{sname}", bm_br, col, mats["hair"])
        add_subsurf(brow, 1, 1)
        bind_to_bone(brow, "Head")
        brow_objs.append(brow)

    # 4. Lush Warm Dark-Brown Hair (with secondary hair bones, zero face clipping!)
    # Scalp cap
    bm_scalp = bmesh.new()
    _add_uv_sphere(bm_scalp, 0.133, segments=32, rings=20, scale=(1.03, 0.98, 1.06), offset=(0, 0.006, 0.942))
    for v in list(bm_scalp.verts):
        if v.co.y < -0.02 and v.co.z < 0.985:
            bm_scalp.verts.remove(v)
    scalp_obj = create_mesh_object("Tala_Hair_Scalp", bm_scalp, col, mats["hair"])
    add_subsurf(scalp_obj, 1, 2)
    bind_to_bone(scalp_obj, "Head")

    # Back Hair Curtain (falls onto shoulders)
    bm_hback = bmesh.new()
    for ix in range(-5, 6):
        x0 = ix * 0.024
        y0 = 0.045 + abs(ix) * 0.002
        _add_tapered_limb(bm_hback, (x0, y0, 0.98), (x0 * 1.15, 0.115 - abs(ix) * 0.004, 0.71), 0.022, 0.013, segments=10, rings=5)
    hback_obj = create_mesh_object("Tala_Hair_Back", bm_hback, col, mats["hair"])
    add_subsurf(hback_obj, 1, 2)
    bind_to_bone(hback_obj, "Hair_Back")

    # Left & Right Side Strands + Forehead Bangs
    for side, bname in [(-1, "Hair_R"), (1, "Hair_L")]:
        bm_hs = bmesh.new()
        _add_tapered_limb(bm_hs, (side * 0.115, -0.03, 0.98), (side * 0.138, -0.045, 0.74), 0.022, 0.009, segments=10, rings=5)
        _add_tapered_limb(bm_hs, (side * 0.095, -0.07, 1.01), (side * 0.125, -0.075, 0.79), 0.016, 0.007, segments=8, rings=4)
        hs_obj = create_mesh_object(f"Tala_{bname}", bm_hs, col, mats["hair"])
        add_subsurf(hs_obj, 1, 2)
        bind_to_bone(hs_obj, bname)

    # Forehead Bangs
    bm_bangs = bmesh.new()
    for bx, bz_end in [(-0.06, 0.97), (-0.02, 0.985), (0.025, 0.98), (0.065, 0.965)]:
        _add_tapered_limb(bm_bangs, (bx * 0.8, -0.085, 1.04), (bx, -0.118, bz_end), 0.018, 0.007, segments=8, rings=4)
    bangs_obj = create_mesh_object("Tala_Hair_Bangs", bm_bangs, col, mats["hair"])
    add_subsurf(bangs_obj, 1, 2)
    bind_to_bone(bangs_obj, "Head")

    # Coffee-Bean Hairpin on right side of bangs
    bm_pin = bmesh.new()
    _add_uv_sphere(bm_pin, 0.016, segments=16, rings=12, scale=(0.75, 0.55, 1.15), offset=(-0.095, -0.102, 0.995))
    pin_obj = create_mesh_object("Tala_Hairpin_Bean", bm_pin, col, mats["wood_dark"])
    bind_to_bone(pin_obj, "Head")

    # 5. Neck, Torso, Dress, White Apron, Necklace & Buttons
    bm_neck = bmesh.new()
    _add_tapered_limb(bm_neck, (0, 0.005, 0.76), (0, 0.0, 0.84), 0.042, 0.036, segments=16, rings=4)
    neck_obj = create_mesh_object("Tala_Neck", bm_neck, col, mats["skin"])
    bind_to_bone(neck_obj, "Neck")

    # Light Coffee Dress (bodice + flared skirt + short puffed sleeves)
    bm_dress = bmesh.new()
    _add_tapered_limb(bm_dress, (0, 0, 0.50), (0, 0, 0.76), 0.105, 0.088, segments=24, rings=6)
    # Flared skirt
    _add_tapered_limb(bm_dress, (0, 0, 0.25), (0, 0, 0.52), 0.185, 0.105, segments=28, rings=6)
    # Short sleeves
    for side in (-1, 1):
        _add_tapered_limb(bm_dress, (side * 0.09, 0, 0.73), (side * 0.15, 0.01, 0.65), 0.042, 0.048, segments=14, rings=3)
    dress_obj = create_mesh_object("Tala_Dress", bm_dress, col, mats["dress"])
    add_subsurf(dress_obj, 1, 2)
    bind_to_bone(dress_obj, "Chest")

    # Clean White Apron (layered cleanly 3mm outside front of dress)
    bm_apron = bmesh.new()
    _add_tapered_limb(bm_apron, (0, -0.012, 0.51), (0, -0.010, 0.72), 0.085, 0.068, segments=18, rings=4)
    _add_tapered_limb(bm_apron, (0, -0.015, 0.28), (0, -0.012, 0.51), 0.165, 0.095, segments=20, rings=5)
    for v in list(bm_apron.verts):
        if v.co.y > 0.02:
            v.co.y = 0.02
    apron_obj = create_mesh_object("Tala_Apron", bm_apron, col, mats["apron"])
    add_subsurf(apron_obj, 1, 2)
    bind_to_bone(apron_obj, "Chest")

    # Small Round Collar + 3 Wooden Buttons + Coffee-Cup Necklace
    bm_col = bmesh.new()
    for side in (-1, 1):
        _add_uv_sphere(bm_col, 0.028, segments=12, rings=8, scale=(1.2, 0.9, 0.25), offset=(side * 0.032, -0.055, 0.762))
    collar_obj = create_mesh_object("Tala_Collar", bm_col, col, mats["apron"])
    bind_to_bone(collar_obj, "Chest")

    bm_btn = bmesh.new()
    for bz in (0.69, 0.63, 0.57):
        _add_uv_sphere(bm_btn, 0.008, segments=10, rings=8, scale=(1.0, 0.4, 1.0), offset=(0, -0.095, bz))
    btn_obj = create_mesh_object("Tala_Buttons", bm_btn, col, mats["buttons"])
    bind_to_bone(btn_obj, "Chest")

    bm_nck = bmesh.new()
    _add_tapered_limb(bm_nck, (0, -0.092, 0.725), (0, -0.092, 0.742), 0.008, 0.011, segments=12, rings=2)
    nck_obj = create_mesh_object("Tala_Necklace_Cup", bm_nck, col, mats["gold"])
    bind_to_bone(nck_obj, "Chest")

    # 6. Soft Rounded Arms & Hands
    for side, sname in [(-1, "R"), (1, "L")]:
        bm_ua = bmesh.new()
        _add_tapered_limb(bm_ua, (side * 0.11, 0, 0.73), (side * 0.17, 0.01, 0.58), 0.031, 0.026, segments=14, rings=4)
        ua = create_mesh_object(f"Tala_UpperArm_{sname}", bm_ua, col, mats["skin"])
        add_subsurf(ua, 1, 1)
        bind_to_bone(ua, f"UpperArm_{sname}")

        bm_fa = bmesh.new()
        _add_tapered_limb(bm_fa, (side * 0.17, 0.01, 0.58), (side * 0.20, 0.04, 0.44), 0.025, 0.020, segments=14, rings=4)
        fa = create_mesh_object(f"Tala_Forearm_{sname}", bm_fa, col, mats["skin"])
        add_subsurf(fa, 1, 1)
        bind_to_bone(fa, f"Forearm_{sname}")

        bm_ha = bmesh.new()
        _add_uv_sphere(bm_ha, 0.024, segments=14, rings=10, scale=(0.85, 0.65, 1.25), offset=(side * 0.205, 0.05, 0.415))
        # Cute fingers
        for f_i in range(4):
            fx = side * (0.192 + f_i * 0.008)
            _add_tapered_limb(bm_ha, (fx, 0.05, 0.395), (fx, 0.055, 0.365), 0.0055, 0.004, segments=8, rings=2)
        _add_tapered_limb(bm_ha, (side * 0.185, 0.042, 0.415), (side * 0.172, 0.045, 0.390), 0.006, 0.0045, segments=8, rings=2)
        ha = create_mesh_object(f"Tala_Hand_{sname}", bm_ha, col, mats["skin"])
        add_subsurf(ha, 1, 1)
        bind_to_bone(ha, f"Hand_{sname}")

    # 7. Soft Legs, White Socks, Warm Brown Shoes
    for side, sname in [(-1, "R"), (1, "L")]:
        bm_th = bmesh.new()
        _add_tapered_limb(bm_th, (side * 0.075, 0, 0.44), (side * 0.08, 0, 0.24), 0.046, 0.036, segments=14, rings=4)
        th = create_mesh_object(f"Tala_Thigh_{sname}", bm_th, col, mats["skin"])
        add_subsurf(th, 1, 1)
        bind_to_bone(th, f"Thigh_{sname}")

        bm_sh = bmesh.new()
        _add_tapered_limb(bm_sh, (side * 0.08, 0, 0.24), (side * 0.08, 0, 0.06), 0.035, 0.028, segments=14, rings=4)
        sh = create_mesh_object(f"Tala_Shin_{sname}", bm_sh, col, mats["socks"])
        add_subsurf(sh, 1, 1)
        bind_to_bone(sh, f"Shin_{sname}")

        bm_ft = bmesh.new()
        _add_uv_sphere(bm_ft, 0.038, segments=16, rings=12, scale=(0.9, 1.55, 0.65), offset=(side * 0.08, -0.04, 0.026))
        ft = create_mesh_object(f"Tala_Shoe_{sname}", bm_ft, col, mats["shoes"])
        add_subsurf(ft, 1, 1)
        bind_to_bone(ft, f"Foot_{sname}")

    return {
        "rig": arm_obj,
        "head": head_obj,
        "lips": lips_obj,
        "eyelids": eyelid_objs,
        "brows": brow_objs,
    }


# ==============================================================================
# 3. BUILD TALA CAFÉ WORLD (Architecture, Furniture, Windows, Snow, Props)
# ==============================================================================
def build_cafe(mats):
    """Build Tala Café interior, stone arch, shelves, cups, menu board, plants, windows, and snow."""
    col = get_or_create_collection("Tala_Cafe")

    # Glossy Wooden Floor (7m x 7m)
    bm_fl = bmesh.new()
    bmesh.ops.create_cube(bm_fl, size=1.0)
    bmesh.ops.scale(bm_fl, vec=(7.2, 7.2, 0.1), verts=bm_fl.verts)
    bmesh.ops.translate(bm_fl, vec=(0, 0, -0.05), verts=bm_fl.verts)
    create_mesh_object("Cafe_Floor", bm_fl, col, mats["wood_floor"])

    # Ceiling
    bm_ceil = bmesh.new()
    bmesh.ops.create_cube(bm_ceil, size=1.0)
    bmesh.ops.scale(bm_ceil, vec=(7.2, 7.2, 0.15), verts=bm_ceil.verts)
    bmesh.ops.translate(bm_ceil, vec=(0, 0, 3.65), verts=bm_ceil.verts)
    create_mesh_object("Cafe_Ceiling", bm_ceil, col, mats["wall"])

    # Back Wall (y = +3.4) & Right Wall (x = +3.4) & Front Wall behind camera (y = -3.6)
    for wname, pos, scl in [
        ("Cafe_Wall_Back", (0, 3.45, 1.8), (7.2, 0.2, 3.6)),
        ("Cafe_Wall_Right", (3.45, 0, 1.8), (0.2, 7.2, 3.6)),
        ("Cafe_Wall_Front", (0, -3.65, 1.8), (7.2, 0.2, 3.6)),
    ]:
        bm_w = bmesh.new()
        bmesh.ops.create_cube(bm_w, size=1.0)
        bmesh.ops.scale(bm_w, vec=scl, verts=bm_w.verts)
        bmesh.ops.translate(bm_w, vec=pos, verts=bm_w.verts)
        create_mesh_object(wname, bm_w, col, mats["wall"])

    # Left Wall with Large Glass Windows (x = -3.4)
    # Lower sill + upper header + 2 mullions + large glass panes
    for wname, pos, scl in [
        ("Cafe_Wall_Left_Sill", (-3.45, 0, 0.35), (0.2, 7.2, 0.7)),
        ("Cafe_Wall_Left_Top", (-3.45, 0, 3.25), (0.2, 7.2, 0.7)),
        ("Cafe_Wall_Left_Pillar1", (-3.45, -2.9, 1.8), (0.24, 1.2, 3.6)),
        ("Cafe_Wall_Left_Pillar2", (-3.45, 0.0, 1.8), (0.24, 0.25, 3.6)),
        ("Cafe_Wall_Left_Pillar3", (-3.45, 2.9, 1.8), (0.24, 1.2, 3.6)),
    ]:
        bm_w = bmesh.new()
        bmesh.ops.create_cube(bm_w, size=1.0)
        bmesh.ops.scale(bm_w, vec=scl, verts=bm_w.verts)
        bmesh.ops.translate(bm_w, vec=pos, verts=bm_w.verts)
        create_mesh_object(wname, bm_w, col, mats["wood_dark"])

    bm_win = bmesh.new()
    bmesh.ops.create_cube(bm_win, size=1.0)
    bmesh.ops.scale(bm_win, vec=(0.03, 4.6, 2.2), verts=bm_win.verts)
    bmesh.ops.translate(bm_win, vec=(-3.45, 0.0, 1.8), verts=bm_win.verts)
    create_mesh_object("Cafe_Window_Glass", bm_win, col, mats["glass"])

    # Large Stone Arch at the Right-Back Entrance
    bm_arch = bmesh.new()
    for i in range(13):
        ang = math.pi * (i / 12.0)
        ax = 1.9 + math.cos(ang) * 0.75
        az = 2.0 + math.sin(ang) * 0.75
        bmesh.ops.create_cube(bm_arch, size=0.26, matrix=Matrix.Translation((ax, 3.32, az)) @ Matrix.Rotation(-ang, 4, "Y"))
    for side in (-1, 1):
        for pz in (0.3, 0.85, 1.4, 1.9):
            bmesh.ops.create_cube(bm_arch, size=0.26, matrix=Matrix.Translation((1.9 + side * 0.75, 3.32, pz)))
    create_mesh_object("Cafe_Stone_Arch", bm_arch, col, mats["stone_arch"])

    # Wooden Menu Board with Arabic Calligraphy (Back Wall, centered behind Tala)
    bm_mb = bmesh.new()
    v1 = bm_mb.verts.new((-0.85, 3.32, 1.55))
    v2 = bm_mb.verts.new((0.85, 3.32, 1.55))
    v3 = bm_mb.verts.new((0.85, 3.32, 2.55))
    v4 = bm_mb.verts.new((-0.85, 3.32, 2.55))
    f = bm_mb.faces.new((v1, v2, v3, v4))
    uv_lay = bm_mb.loops.layers.uv.new("UVMap")
    uvs = [(0, 0), (1, 0), (1, 1), (0, 1)]
    for loop, uv in zip(f.loops, uvs):
        loop[uv_lay].uv = uv
    create_mesh_object("Cafe_Menu_Board", bm_mb, col, mats["menu_board"])

    # Wooden Shelves + Coffee Cups & Pots (Left-Back Wall)
    for sz in (1.35, 1.85):
        bm_sh = bmesh.new()
        bmesh.ops.create_cube(bm_sh, size=1.0)
        bmesh.ops.scale(bm_sh, vec=(1.6, 0.25, 0.04), verts=bm_sh.verts)
        bmesh.ops.translate(bm_sh, vec=(-1.9, 3.22, sz), verts=bm_sh.verts)
        create_mesh_object(f"Cafe_Shelf_{sz}", bm_sh, col, mats["wood_light"])
        for cx in (-2.4, -2.1, -1.8, -1.5):
            bm_cup = bmesh.new()
            _add_tapered_limb(bm_cup, (cx, 3.22, sz + 0.02), (cx, 3.22, sz + 0.13), 0.035, 0.045, segments=14, rings=3)
            create_mesh_object(f"Shelf_Cup_{sz}_{cx}", bm_cup, col, mats["ceramic"])

    # Tala's Central Wooden Table (at origin x=0, y=0.38, top z=0.58)
    def make_round_table(name, tx, ty, radius=0.42, height=0.58):
        bm_t = bmesh.new()
        _add_tapered_limb(bm_t, (tx, ty, height - 0.03), (tx, ty, height), radius, radius, segments=28, rings=2)
        _add_tapered_limb(bm_t, (tx, ty, 0.03), (tx, ty, height - 0.03), 0.045, 0.04, segments=14, rings=3)
        _add_tapered_limb(bm_t, (tx, ty, 0.0), (tx, ty, 0.035), 0.24, 0.06, segments=20, rings=2)
        obj = create_mesh_object(name, bm_t, col, mats["wood_light"])
        add_subsurf(obj, 1, 1)
        return obj

    def make_chair(name, cx, cy, rot_z=0.0, seat_h=0.34):
        bm_c = bmesh.new()
        _add_tapered_limb(bm_c, (0, 0, seat_h - 0.03), (0, 0, seat_h), 0.19, 0.19, segments=20, rings=2)
        for lx, ly in [(-0.13, -0.13), (0.13, -0.13), (-0.13, 0.13), (0.13, 0.13)]:
            _add_tapered_limb(bm_c, (lx, ly, 0.0), (lx * 0.9, ly * 0.9, seat_h - 0.02), 0.018, 0.022, segments=10, rings=2)
        # Backrest
        for bx in (-0.13, 0.13):
            _add_tapered_limb(bm_c, (bx, -0.15, seat_h), (bx, -0.16, seat_h + 0.34), 0.016, 0.015, segments=10, rings=2)
        bmesh.ops.create_cube(bm_c, size=1.0, matrix=Matrix.Translation((0, -0.16, seat_h + 0.28)) @ Matrix.Diagonal((0.30, 0.03, 0.10, 1)))
        obj = create_mesh_object(name, bm_c, col, mats["wood_dark"])
        obj.location = (cx, cy, 0.0)
        obj.rotation_euler = (0, 0, rot_z)
        return obj

    # Tala's Table & Chair (Tala sits at y=0, facing +Y toward table at y=0.38!)
    make_round_table("Tala_Table", 0.0, 0.42, radius=0.38, height=0.56)
    make_chair("Tala_Chair", 0.0, -0.04, rot_z=0.0, seat_h=0.34)

    # Empty Coffee Cup & Saucer on Tala's Table
    bm_saucer = bmesh.new()
    _add_tapered_limb(bm_saucer, (-0.12, 0.38, 0.56), (-0.12, 0.38, 0.574), 0.05, 0.075, segments=20, rings=2)
    create_mesh_object("Tala_Saucer", bm_saucer, col, mats["ceramic"])
    bm_tcup = bmesh.new()
    _add_tapered_limb(bm_tcup, (-0.12, 0.38, 0.574), (-0.12, 0.38, 0.645), 0.032, 0.045, segments=20, rings=3)
    create_mesh_object("Tala_Empty_Cup", bm_tcup, col, mats["ceramic"])

    # Background Tables & Chairs + Table Lamps
    for idx, (tx, ty) in enumerate([(-1.7, 1.5), (1.7, 1.2), (-1.8, -1.2), (1.8, -1.1)]):
        make_round_table(f"Bg_Table_{idx}", tx, ty, radius=0.42, height=0.72)
        make_chair(f"Bg_Chair_{idx}A", tx - 0.55, ty, rot_z=math.pi / 2, seat_h=0.42)
        make_chair(f"Bg_Chair_{idx}B", tx + 0.55, ty, rot_z=-math.pi / 2, seat_h=0.42)
        # Small glowing table lamp
        bm_tl = bmesh.new()
        _add_tapered_limb(bm_tl, (tx, ty, 0.72), (tx, ty, 0.88), 0.04, 0.015, segments=12, rings=2)
        _add_tapered_limb(bm_tl, (tx, ty, 0.88), (tx, ty, 0.98), 0.09, 0.055, segments=16, rings=2)
        create_mesh_object(f"Table_Lamp_{idx}", bm_tl, col, mats["brass"])

    # Hanging Pendant Lamps from Ceiling
    for idx, (lx, ly, lz) in enumerate([(0.0, 0.42, 2.35), (-1.7, 1.5, 2.45), (1.7, 1.2, 2.45)]):
        bm_pl = bmesh.new()
        _add_tapered_limb(bm_pl, (lx, ly, lz + 0.15), (lx, ly, 3.60), 0.008, 0.008, segments=8, rings=2)
        _add_tapered_limb(bm_pl, (lx, ly, lz), (lx, ly, lz + 0.16), 0.16, 0.05, segments=20, rings=2)
        create_mesh_object(f"Pendant_Shade_{idx}", bm_pl, col, mats["brass"])
        bm_pb = bmesh.new()
        _add_uv_sphere(bm_pb, 0.045, segments=14, rings=10, offset=(lx, ly, lz + 0.02))
        create_mesh_object(f"Pendant_Bulb_{idx}", bm_pb, col, mats["bulb"])

    # Green Potted Plants in Corners
    for idx, (px, py) in enumerate([(-2.8, 2.8), (2.8, 2.8), (2.9, -2.5)]):
        bm_pot = bmesh.new()
        _add_tapered_limb(bm_pot, (px, py, 0.0), (px, py, 0.35), 0.15, 0.21, segments=18, rings=3)
        create_mesh_object(f"Plant_Pot_{idx}", bm_pot, col, mats["stone_arch"])
        bm_lf = bmesh.new()
        for k in range(10):
            ang = 2 * math.pi * k / 10.0
            _add_tapered_limb(bm_lf, (px, py, 0.32), (px + math.cos(ang) * 0.32, py + math.sin(ang) * 0.32, 0.65 + (k % 3) * 0.12),
                              0.04, 0.006, segments=6, rings=3)
        create_mesh_object(f"Plant_Leaves_{idx}", bm_lf, col, mats["plant"])

    # Falling Snow Outside the Left Glass Window (x < -3.8)
    snow_objs = []
    rng = random.Random(42)
    for i in range(45):
        sx = rng.uniform(-5.8, -3.8)
        sy = rng.uniform(-2.6, 2.6)
        sz = rng.uniform(0.3, 3.2)
        bm_sn = bmesh.new()
        _add_uv_sphere(bm_sn, rng.uniform(0.015, 0.028), segments=8, rings=6)
        sn = create_mesh_object(f"Snowflake_{i:02d}", bm_sn, col, mats["snow"])
        sn.location = (sx, sy, sz)
        snow_objs.append((sn, sx, sy, sz, rng.uniform(0.4, 0.9)))

    # 3. Magic Glowing Coffee Bean + Golden Heart Steam + End Title Plane
    bm_bean = bmesh.new()
    _add_uv_sphere(bm_bean, 0.026, segments=20, rings=14, scale=(0.82, 1.15, 0.68))
    magic_bean = create_mesh_object("Magic_Coffee_Bean", bm_bean, col, mats["magic_bean"])
    magic_bean.location = (-2.8, 0.40, 2.45)

    # Golden Heart-Shaped Steam (3D sculpted heart + rising golden sparkles)
    bm_heart = bmesh.new()
    pts = []
    for k in range(36):
        t = 2.0 * math.pi * k / 36.0
        hx = 16 * (math.sin(t) ** 3)
        hz = 13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)
        pts.append((hx * 0.0038, 0.0, hz * 0.0038))
    for i in range(len(pts)):
        p0 = pts[i]
        p1 = pts[(i + 1) % len(pts)]
        _add_tapered_limb(bm_heart, p0, p1, 0.006, 0.006, segments=6, rings=1)
    heart_steam = create_mesh_object("Golden_Heart_Steam", bm_heart, col, mats["golden_steam"])
    heart_steam.location = (0.04, 0.34, 0.65)
    heart_steam.scale = (0.2, 0.2, 0.2)

    # End Title Card Plane (parented to camera later)
    bm_tc = bmesh.new()
    v1 = bm_tc.verts.new((-0.65, -0.26, 0))
    v2 = bm_tc.verts.new((0.65, -0.26, 0))
    v3 = bm_tc.verts.new((0.65, 0.26, 0))
    v4 = bm_tc.verts.new((-0.65, 0.26, 0))
    f = bm_tc.faces.new((v1, v2, v3, v4))
    uv_l = bm_tc.loops.layers.uv.new("UVMap")
    for loop, uv in zip(f.loops, [(0, 0), (1, 0), (1, 1), (0, 1)]):
        loop[uv_l].uv = uv
    end_title_obj = create_mesh_object("End_Title_Card", bm_tc, col, mats["end_title"])

    return {
        "snow": snow_objs,
        "magic_bean": magic_bean,
        "heart_steam": heart_steam,
        "end_title": end_title_obj,
    }


# ==============================================================================
# 4. BUILD LIGHTING (Warm Interior vs Cold Blue Night Exterior)
# ==============================================================================
def build_lighting():
    """Build cinematic warm interior lighting + cold blue exterior moonlight + animated magic lights."""
    col = get_or_create_collection("Lighting")

    # World: Cold deep blue night outside
    world = bpy.data.worlds.new("Tala_Night_World")
    bpy.context.scene.world = world
    world.use_nodes = True
    wnt = world.node_tree
    bg = wnt.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = hex_to_rgba(PALETTE["night_blue"])
        bg.inputs["Strength"].default_value = 0.8

    def add_light(name, ltype, loc, energy, color_hex, size=0.5, rot=(0, 0, 0)):
        ldata = bpy.data.lights.new(name=name, type=ltype)
        ldata.energy = energy
        ldata.color = hex_to_rgba(color_hex)[:3]
        if ltype == "AREA":
            ldata.size = size
        elif ltype == "POINT":
            ldata.shadow_soft_size = size
        lobj = bpy.data.objects.new(name=name, object_data=ldata)
        link_obj(lobj, col)
        lobj.location = loc
        lobj.rotation_euler = rot
        return lobj

    # Cold Blue Moonlight streaming through the left glass window
    moon = add_light("Light_Moon_Cold", "AREA", (-4.8, 0.2, 2.3), 260.0, "#4A7FE0", size=2.4,
                     rot=(0, math.radians(-70), 0))

    # Warm Pendant Main Light over Tala's table (animated brighter in Shots 4-5)
    pendant_main = add_light("Light_Pendant_Main", "AREA", (0.0, 0.42, 2.20), 28.0, "#FFB85C", size=0.45)

    # Soft Warm Key Light on Tala's face (gentle cinematic modeling)
    face_key = add_light("Light_Tala_FaceKey", "AREA", (0.65, -0.75, 1.35), 14.0, "#FFD08A", size=0.65,
                         rot=(math.radians(60), 0, math.radians(35)))

    # Background Cafe Warm Lights (dim in Shot 1, glow warmly in Shot 4 & 5)
    bg_warm_1 = add_light("Light_Cafe_Warm_L", "POINT", (-1.7, 1.5, 2.25), 18.0, "#FFA947", size=0.35)
    bg_warm_2 = add_light("Light_Cafe_Warm_R", "POINT", (1.7, 1.2, 2.25), 18.0, "#FFA947", size=0.35)

    # Magic Coffee Bean Point Light
    bean_light = add_light("Light_Magic_Bean", "POINT", (-2.8, 0.40, 2.45), 1.5, "#FFD266", size=0.06)

    return {
        "moon": moon,
        "pendant_main": pendant_main,
        "face_key": face_key,
        "bg_warm_1": bg_warm_1,
        "bg_warm_2": bg_warm_2,
        "bean_light": bean_light,
    }


# ==============================================================================
# 5. BUILD ANIMATION (All 5 Shots, 20s @ 24fps = 480 Frames)
# ==============================================================================
def _kf_bone(rig, bone_name, frame, loc=None, rot_deg=None):
    pb = rig.pose.bones[bone_name]
    pb.rotation_mode = "XYZ"
    if loc is not None:
        pb.location = Vector(loc)
        pb.keyframe_insert(data_path="location", frame=frame)
    if rot_deg is not None:
        pb.rotation_euler = Euler([math.radians(a) for a in rot_deg], "XYZ")
        pb.keyframe_insert(data_path="rotation_euler", frame=frame)


def _kf_sk(obj, key_name, frame, val):
    kb = obj.data.shape_keys.key_blocks[key_name]
    kb.value = val
    kb.keyframe_insert(data_path="value", frame=frame)


def build_animation(tala, cafe, lights, mats):
    """Animate Tala, Magic Bean, Golden Heart Steam, Snow, Lights, and Title Card across 480 frames."""
    rig = tala["rig"]
    head_mesh = tala["head"]
    lips_mesh = tala["lips"]
    eyelids = tala["eyelids"]
    bean = cafe["magic_bean"]
    steam = cafe["heart_steam"]

    # Helper for seated pose vs standing pose
    def pose_seated(f, head_pitch=22.0, spine_pitch=10.0, arm_r_reach=0.0):
        # Lower Pelvis onto chair seat (z=0.34 -> Pelvis offset)
        _kf_bone(rig, "Root", f, loc=(0, 0, 0), rot_deg=(0, 0, 0))
        _kf_bone(rig, "Pelvis", f, loc=(0, -0.04, -0.09), rot_deg=(0, 0, 0))
        _kf_bone(rig, "Thigh_L", f, rot_deg=(-82, 0, 4))
        _kf_bone(rig, "Shin_L", f, rot_deg=(84, 0, 0))
        _kf_bone(rig, "Foot_L", f, rot_deg=(-2, 0, 0))
        _kf_bone(rig, "Thigh_R", f, rot_deg=(-82, 0, -4))
        _kf_bone(rig, "Shin_R", f, rot_deg=(84, 0, 0))
        _kf_bone(rig, "Foot_R", f, rot_deg=(-2, 0, 0))

        _kf_bone(rig, "Spine", f, rot_deg=(spine_pitch, 0, 0))
        _kf_bone(rig, "Chest", f, rot_deg=(spine_pitch * 0.5, 0, 0))
        _kf_bone(rig, "Head", f, rot_deg=(head_pitch, 0, 0))

        # Left arm resting softly on lap/table
        _kf_bone(rig, "UpperArm_L", f, rot_deg=(-28, 0, -14))
        _kf_bone(rig, "Forearm_L", f, rot_deg=(-45, 0, 12))
        _kf_bone(rig, "Hand_L", f, rot_deg=(0, 0, 0))

        # Right arm (blends from resting to reaching out to touch the bean!)
        _kf_bone(rig, "UpperArm_R", f, rot_deg=(-28 - 42 * arm_r_reach, 0, 14 - 12 * arm_r_reach))
        _kf_bone(rig, "Forearm_R", f, rot_deg=(-45 + 32 * arm_r_reach, 0, -10 + 8 * arm_r_reach))
        _kf_bone(rig, "Hand_R", f, rot_deg=(-12 * arm_r_reach, 0, 0))

        # Secondary hair sway
        _kf_bone(rig, "Hair_Back", f, rot_deg=(head_pitch * 0.25, 0, 0))
        _kf_bone(rig, "Hair_L", f, rot_deg=(head_pitch * 0.15, 0, 2))
        _kf_bone(rig, "Hair_R", f, rot_deg=(head_pitch * 0.15, 0, -2))

    def pose_standing(f):
        _kf_bone(rig, "Root", f, loc=(0, -0.35, 0), rot_deg=(0, 0, 0))
        _kf_bone(rig, "Pelvis", f, loc=(0, 0, 0), rot_deg=(0, 0, 0))
        for s in ("L", "R"):
            _kf_bone(rig, f"Thigh_{s}", f, rot_deg=(0, 0, 0))
            _kf_bone(rig, f"Shin_{s}", f, rot_deg=(0, 0, 0))
            _kf_bone(rig, f"Foot_{s}", f, rot_deg=(0, 0, 0))
        _kf_bone(rig, "Spine", f, rot_deg=(0, 0, 0))
        _kf_bone(rig, "Chest", f, rot_deg=(0, 0, 0))
        _kf_bone(rig, "Head", f, rot_deg=(-4, 0, 0))
        _kf_bone(rig, "UpperArm_L", f, rot_deg=(4, 0, -10))
        _kf_bone(rig, "Forearm_L", f, rot_deg=(-15, 0, 5))
        _kf_bone(rig, "UpperArm_R", f, rot_deg=(4, 0, 10))
        _kf_bone(rig, "Forearm_R", f, rot_deg=(-15, 0, -5))
        _kf_bone(rig, "Hair_Back", f, rot_deg=(2, 0, 0))
        _kf_bone(rig, "Hair_L", f, rot_deg=(0, 0, 0))
        _kf_bone(rig, "Hair_R", f, rot_deg=(0, 0, 0))

    # --- SHOT 1 (f1..96): Alone, sad, head bowed ---
    pose_seated(1, head_pitch=24.0, spine_pitch=12.0, arm_r_reach=0.0)
    pose_seated(48, head_pitch=27.0, spine_pitch=14.0, arm_r_reach=0.0)
    pose_seated(96, head_pitch=25.0, spine_pitch=13.0, arm_r_reach=0.0)

    # --- SHOT 2 (f97..192): Bean falls onto table, Tala raises head in surprise ---
    pose_seated(140, head_pitch=23.0, spine_pitch=12.0, arm_r_reach=0.0)
    pose_seated(188, head_pitch=-3.0, spine_pitch=4.0, arm_r_reach=0.0)

    # --- SHOT 3 (f193..288): Tala leans forward & touches the glowing bean ---
    pose_seated(210, head_pitch=6.0, spine_pitch=10.0, arm_r_reach=0.35)
    pose_seated(245, head_pitch=10.0, spine_pitch=15.0, arm_r_reach=1.0)
    pose_seated(275, head_pitch=8.0, spine_pitch=14.0, arm_r_reach=0.85)
    pose_seated(288, head_pitch=10.0, spine_pitch=15.0, arm_r_reach=0.4)

    # --- SHOT 4 (f289..384): Extreme close-up, Tala blows gently, then smiles warmly ---
    pose_seated(315, head_pitch=12.0, spine_pitch=16.0, arm_r_reach=0.1)
    pose_seated(340, head_pitch=4.0, spine_pitch=10.0, arm_r_reach=0.0)
    pose_seated(384, head_pitch=-2.0, spine_pitch=4.0, arm_r_reach=0.0)

    # --- SHOT 5 (f385..480): Tala stands up smiling directly at camera ---
    pose_seated(385, head_pitch=0.0, spine_pitch=2.0, arm_r_reach=0.0)
    pose_standing(415)
    pose_standing(480)

    # --- Facial Expressions (Shape Keys) ---
    expr_timeline = [
        (1,   {"Sad": 0.90, "Surprise": 0.0, "Shy_Smile": 0.0, "Big_Smile": 0.0, "Blow": 0.0}),
        (140, {"Sad": 0.80, "Surprise": 0.0, "Shy_Smile": 0.0, "Big_Smile": 0.0, "Blow": 0.0}),
        (175, {"Sad": 0.0,  "Surprise": 0.92,"Shy_Smile": 0.0, "Big_Smile": 0.0, "Blow": 0.0}),
        (215, {"Sad": 0.0,  "Surprise": 0.35,"Shy_Smile": 0.65,"Big_Smile": 0.0, "Blow": 0.0}),
        (265, {"Sad": 0.0,  "Surprise": 0.10,"Shy_Smile": 0.90,"Big_Smile": 0.0, "Blow": 0.0}),
        (300, {"Sad": 0.0,  "Surprise": 0.0, "Shy_Smile": 0.20,"Big_Smile": 0.0, "Blow": 0.85}),
        (332, {"Sad": 0.0,  "Surprise": 0.0, "Shy_Smile": 0.15,"Big_Smile": 0.0, "Blow": 0.90}),
        (355, {"Sad": 0.0,  "Surprise": 0.0, "Shy_Smile": 0.0, "Big_Smile": 0.95,"Blow": 0.0}),
        (480, {"Sad": 0.0,  "Surprise": 0.0, "Shy_Smile": 0.0, "Big_Smile": 1.0, "Blow": 0.0}),
    ]
    for f, vals in expr_timeline:
        for k, v in vals.items():
            _kf_sk(head_mesh, k, f, v)
            _kf_sk(lips_mesh, k, f, v)

    # Eyelid Emotion & Natural Blinks
    for lid in eyelids:
        for f, rx in [(1, -0.32), (44, -0.32), (47, 0.12), (50, -0.32),
                      (140, -0.32), (175, -0.82), (235, -0.58), (238, 0.12), (241, -0.58),
                      (355, -0.48), (420, -0.52), (423, 0.12), (426, -0.52), (480, -0.52)]:
            lid.rotation_euler = (rx, 0, 0)
            lid.keyframe_insert(data_path="rotation_euler", frame=f)

    # --- Magic Coffee Bean Motion & Glow ---
    bean_keyframes = [
        (1,   (-2.9, 0.42, 2.65), (0, 0, 0)),
        (98,  (-2.8, 0.42, 2.40), (0, 0, 0)),
        (125, (-1.2, 0.36, 1.45), (3.1, 1.5, 2.2)),
        (145, (0.04, 0.34, 0.578), (6.2, 3.1, 4.4)),
        (150, (0.04, 0.34, 0.605), (6.4, 3.2, 4.6)),
        (156, (0.04, 0.34, 0.578), (6.5, 3.2, 4.8)),
        (480, (0.04, 0.34, 0.578), (6.5, 3.2, 4.8)),
    ]
    for f, loc, rot in bean_keyframes:
        bean.location = loc
        bean.rotation_euler = rot
        bean.keyframe_insert(data_path="location", frame=f)
        bean.keyframe_insert(data_path="rotation_euler", frame=f)

        # Keep bean point light attached
        lights["bean_light"].location = (loc[0], loc[1], loc[2] + 0.04)
        lights["bean_light"].keyframe_insert(data_path="location", frame=f)

    # Bean Glow & Light Energy
    bean_bsdf = mats["magic_bean"].node_tree.nodes.get("Principled BSDF")
    for f, em, l_en in [(1, 1.0, 0.5), (100, 6.0, 4.0), (245, 16.0, 14.0), (330, 26.0, 28.0), (480, 12.0, 10.0)]:
        bean_bsdf.inputs["Emission Strength"].default_value = em
        bean_bsdf.inputs["Emission Strength"].keyframe_insert(data_path="default_value", frame=f)
        lights["bean_light"].data.energy = l_en
        lights["bean_light"].data.keyframe_insert(data_path="energy", frame=f)

    # --- Golden Heart Steam (Shot 4 & 5) ---
    steam_mix = mats["golden_steam"].node_tree.nodes.get("Mix Shader")
    for f, loc, scl, fac in [
        (1,   (0.04, 0.34, 0.60), (0.1, 0.1, 0.1), 0.0),
        (318, (0.04, 0.34, 0.62), (0.15, 0.15, 0.15), 0.0),
        (332, (0.04, 0.34, 0.78), (0.85, 0.85, 0.85), 0.85),
        (380, (0.04, 0.34, 1.25), (1.35, 1.35, 1.35), 0.65),
        (465, (0.04, 0.34, 1.65), (1.6, 1.6, 1.6), 0.25),
        (480, (0.04, 0.34, 1.80), (1.7, 1.7, 1.7), 0.0),
    ]:
        steam.location = loc
        steam.scale = scl
        steam.keyframe_insert(data_path="location", frame=f)
        steam.keyframe_insert(data_path="scale", frame=f)
        steam_mix.inputs["Fac"].default_value = fac
        steam_mix.inputs["Fac"].keyframe_insert(data_path="default_value", frame=f)

    # --- Café Lights Warmth Swell (Shot 4 & 5) + Gentle Fade Out ---
    for f, p_en, bg_en, fk_en in [
        (1,   42.0, 24.0, 18.0),
        (320, 46.0, 28.0, 22.0),
        (365, 96.0, 82.0, 36.0),
        (460, 98.0, 84.0, 38.0),
        (480, 8.0,  6.0,  3.0),
    ]:
        lights["pendant_main"].data.energy = p_en
        lights["pendant_main"].data.keyframe_insert(data_path="energy", frame=f)
        lights["bg_warm_1"].data.energy = bg_en
        lights["bg_warm_1"].data.keyframe_insert(data_path="energy", frame=f)
        lights["bg_warm_2"].data.energy = bg_en
        lights["bg_warm_2"].data.keyframe_insert(data_path="energy", frame=f)
        lights["face_key"].data.energy = fk_en
        lights["face_key"].data.keyframe_insert(data_path="energy", frame=f)

    # --- Falling Snow Outside ---
    for sn, sx, sy, sz, spd in cafe["snow"]:
        sn.location = (sx, sy, sz)
        sn.keyframe_insert(data_path="location", frame=1)
        sn.location = (sx + 0.15, sy - 0.35, sz - spd * 1.4)
        sn.keyframe_insert(data_path="location", frame=TOTAL_FRAMES)

    # --- End Title Card Fade-In (Shot 5: f415..475) ---
    tmath = mats["end_title"].node_tree.nodes.get("Math")
    for f, a in [(1, 0.0), (414, 0.0), (430, 1.0), (468, 1.0), (480, 0.0)]:
        tmath.inputs[1].default_value = a
        tmath.inputs[1].keyframe_insert(data_path="default_value", frame=f)


# ==============================================================================
# 6. BUILD CAMERA (5 Cinematic Shots + DOF + Preview Cameras)
# ==============================================================================
def build_camera(cafe):
    """Build animated main camera with Track-To target + Depth of Field, plus 3 character preview cameras."""
    col = get_or_create_collection("Cameras")

    target = bpy.data.objects.new("Camera_Target", None)
    link_obj(target, col)
    target.location = (0, 0.15, 0.72)

    cam_data = bpy.data.cameras.new("Main_Camera")
    cam_data.lens = 50.0
    cam_data.dof.use_dof = True
    cam_data.dof.focus_object = target
    cam_data.dof.aperture_fstop = 2.8

    cam = bpy.data.objects.new("Main_Camera", cam_data)
    link_obj(cam, col)
    con = cam.constraints.new(type="TRACK_TO")
    con.target = target
    con.track_axis = "TRACK_NEGATIVE_Z"
    con.up_axis = "UP_Y"

    # Parent End Title Card cleanly in front of Main Camera
    end_title = cafe["end_title"]
    end_title.parent = cam
    end_title.location = (0.0, -0.18, -1.65)
    end_title.rotation_euler = (0.0, 0.0, 0.0)

    # Shot camera keyframes (cam_loc, target_loc, lens, cut_from_prev)
    shots = [
        (1,   (1.55, -1.85, 1.18), (0.0, 0.15, 0.72), 38.0, False),  # Shot 1 start
        (96,  (1.25, -1.55, 1.10), (0.0, 0.15, 0.72), 42.0, False),  # Shot 1 slow push
        (97,  (0.28, -0.78, 0.88), (0.0, -0.02, 0.86), 65.0, True),  # Shot 2 close-up
        (192, (0.22, -0.72, 0.90), (0.0, -0.02, 0.90), 68.0, False),
        (193, (0.85, -1.05, 0.98), (0.02, 0.22, 0.68), 48.0, True),  # Shot 3 orbit
        (288, (-0.75, -0.95, 0.96),(0.02, 0.22, 0.68), 50.0, False),
        (289, (0.18, -0.62, 0.82), (0.02, 0.14, 0.78), 75.0, True),  # Shot 4 ECU
        (384, (0.14, -0.66, 0.86), (0.02, 0.12, 0.84), 72.0, False),
        (385, (0.0,  -2.45, 1.15), (0.0, -0.20, 0.75), 36.0, True),  # Shot 5 final wide
        (480, (0.0,  -2.20, 1.10), (0.0, -0.25, 0.78), 38.0, False),
    ]
    for f, cloc, tloc, lens, _ in shots:
        cam.location = cloc
        cam.keyframe_insert(data_path="location", frame=f)
        target.location = tloc
        target.keyframe_insert(data_path="location", frame=f)
        cam_data.lens = lens
        cam_data.keyframe_insert(data_path="lens", frame=f)

    # Set CONSTANT interpolation on cut frames (96, 192, 288, 384)
    for obj_anim in (cam, target, cam_data):
        if obj_anim.animation_data and obj_anim.animation_data.action:
            for fc in obj_anim.animation_data.action.fcurves:
                for kp in fc.keyframe_points:
                    if int(kp.co.x) in (96, 192, 288, 384):
                        kp.interpolation = "CONSTANT"

    bpy.context.scene.camera = cam

    # 3 Preview Cameras for Tala Verification (Front, Side, Closeup)
    preview_cams = {}
    for cname, cloc, tloc, lens in [
        ("Preview_Front",   (0.0, -2.05, 0.60), (0.0, -0.35, 0.55), 50.0),
        ("Preview_Side",    (1.65, -0.35, 0.60),(0.0, -0.35, 0.55), 50.0),
        ("Preview_Closeup", (0.10, -1.00, 0.93),(0.0, -0.38, 0.92), 75.0),
    ]:
        pc_data = bpy.data.cameras.new(cname)
        pc_data.lens = lens
        pc = bpy.data.objects.new(cname, pc_data)
        link_obj(pc, col)
        pc.location = cloc
        direction = Vector(tloc) - Vector(cloc)
        pc.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
        preview_cams[cname] = pc

    return {"main": cam, "target": target, "previews": preview_cams}


# ==============================================================================
# 7. BUILD AUDIO (Original Procedural Score + 5 Synced SFX in Python)
# ==============================================================================
def build_audio(output_wav_path):
    """Synthesize original 20s 48kHz stereo score + SFX purely in Python/NumPy."""
    sr = 48000
    n_samples = sr * DURATION_SEC
    if np is None:
        # Fallback pure-stdlib sine synthesis
        with wave.open(output_wav_path, "wb") as wf:
            wf.setnchannels(2)
            wf.setsampwidth(2)
            wf.setframerate(sr)
            frames = bytearray()
            for i in range(n_samples):
                t = i / sr
                val = int(12000 * math.sin(2 * math.pi * 220 * t) * math.exp(-0.1 * t))
                frames.extend(struct.pack("<hh", val, val))
            wf.writeframes(bytes(frames))
        return output_wav_path

    t = np.linspace(0, DURATION_SEC, n_samples, endpoint=False, dtype=np.float64)
    left = np.zeros(n_samples, dtype=np.float64)
    right = np.zeros(n_samples, dtype=np.float64)

    def add_note(start_s, freq, dur_s, amp=0.18, pan=0.0, bright=1.0):
        i0 = int(start_s * sr)
        i1 = min(n_samples, i0 + int(dur_s * sr))
        if i1 <= i0:
            return
        lt = np.linspace(0, (i1 - i0) / sr, i1 - i0, endpoint=False)
        env = (1.0 - np.exp(-lt * 60.0)) * np.exp(-lt * (2.6 / max(0.3, dur_s)))
        sig = (np.sin(2 * np.pi * freq * lt)
               + 0.35 * bright * np.sin(2 * np.pi * freq * 2.0 * lt) * np.exp(-lt * 3.0)
               + 0.12 * bright * np.sin(2 * np.pi * freq * 3.0 * lt) * np.exp(-lt * 5.0)) * env * amp
        l_gain = math.cos((pan + 1.0) * math.pi / 4.0)
        r_gain = math.sin((pan + 1.0) * math.pi / 4.0)
        left[i0:i1] += sig * l_gain
        right[i0:i1] += sig * r_gain

    # 1) Shot 1 (0-4s): Quiet melancholic D-minor felt piano
    for ts, f in [(0.2, 293.66), (1.0, 349.23), (1.8, 329.63), (2.7, 261.63), (3.4, 220.00)]:
        add_note(ts, f, 1.4, amp=0.14, pan=-0.15, bright=0.5)
    add_note(0.1, 146.83, 3.6, amp=0.12, pan=0.1, bright=0.3)

    # 2) Shot 2 (4-8s): Bean falls -> magical chime, brief pause, then warm wonder
    for idx, (ts, f) in enumerate([(4.15, 1174.66), (4.30, 1396.91), (4.45, 1760.0), (5.8, 587.33), (6.4, 659.25), (7.1, 783.99)]):
        add_note(ts, f, 1.2, amp=0.12, pan=(idx % 2 - 0.5) * 0.4, bright=1.2)
    # Soft wooden tap at 6.0s (frame 145) when bean lands
    i_tap = int(6.04 * sr)
    tap_len = int(0.08 * sr)
    tap_t = np.linspace(0, 0.08, tap_len)
    tap_sig = np.sin(2 * np.pi * 190.0 * tap_t * np.exp(-tap_t * 15)) * np.exp(-tap_t * 55.0) * 0.28
    left[i_tap:i_tap + tap_len] += tap_sig
    right[i_tap:i_tap + tap_len] += tap_sig

    # 3) Shot 3 (8-12s): Warm curious arpeggio + touch sparkle at 10.2s (f245)
    for idx, f in enumerate([293.66, 369.99, 440.00, 587.33, 440.00, 554.37, 659.25, 880.00]):
        add_note(8.1 + idx * 0.45, f, 1.1, amp=0.14, pan=-0.2 + 0.05 * idx, bright=0.8)
    # Touch chime at 10.2s
    for k, f in enumerate([1046.5, 1318.5, 1567.98]):
        add_note(10.2 + k * 0.07, f, 1.3, amp=0.11, pan=0.15, bright=1.3)

    # 4) Shot 4 (12-16s): Gentle blow SFX (12.5-13.6s) + Golden shimmer swell
    rng = np.random.default_rng(7)
    i_b0, i_b1 = int(12.5 * sr), int(13.7 * sr)
    bt = np.linspace(0, 1.2, i_b1 - i_b0)
    blow_env = np.sin(np.pi * bt / 1.2) ** 1.5
    white = rng.normal(0, 0.08, i_b1 - i_b0)
    # Simple 2-pole smooth lowpass for soft breath sound
    breath = np.convolve(white, np.ones(35) / 35.0, mode="same") * blow_env * 0.65
    left[i_b0:i_b1] += breath
    right[i_b0:i_b1] += breath

    # Rising glow shimmer (13.4-15.8s)
    for k, f in enumerate([587.33, 739.99, 880.00, 1174.66, 1479.98]):
        add_note(13.4 + k * 0.25, f, 2.2, amp=0.13, pan=(k - 2) * 0.2, bright=1.1)

    # 5) Shot 5 (16-20s): Warm uplifting D-major resolution & cafe warmth
    for f, p in [(146.83, 0.0), (293.66, -0.2), (369.99, 0.2), (440.00, -0.1), (587.33, 0.1)]:
        add_note(16.0, f, 3.8, amp=0.13, pan=p, bright=0.7)
    add_note(17.2, 739.99, 2.6, amp=0.12, pan=0.0, bright=0.8)

    # Global soft fade-in/out & peak normalization (-1 dBFS)
    fade_in = np.minimum(1.0, t / 0.3)
    fade_out = np.minimum(1.0, (DURATION_SEC - t) / 1.2)
    left *= fade_in * fade_out
    right *= fade_in * fade_out
    peak = max(1e-6, float(np.max(np.abs(np.concatenate([left, right])))))
    gain = 0.89 / peak
    stereo = np.stack([left * gain, right * gain], axis=1)
    pcm = np.clip(stereo * 32767.0, -32768, 32767).astype("<i2")

    with wave.open(output_wav_path, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())

    # Attach to Blender VSE so .blend includes audio
    scene = bpy.context.scene
    if not scene.sequence_editor:
        scene.sequence_editor_create()
    scene.sequence_editor.sequences.new_sound(
        name="Tala_Score_SFX", filepath=str(output_wav_path), channel=1, frame_start=1
    )
    return output_wav_path


# ==============================================================================
# 8. RENDER FILM & PREVIEWS
# ==============================================================================
def configure_render_engine(samples=36):
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    # Enable GPU if CUDA/OPTIX is present
    try:
        prefs = bpy.context.preferences.addons["cycles"].preferences
        for dev_type in ("OPTIX", "CUDA"):
            prefs.compute_device_type = dev_type
            prefs.get_devices()
            gpus = [d for d in prefs.devices if d.type in ("CUDA", "OPTIX")]
            if gpus:
                for d in prefs.devices:
                    d.use = True
                scene.cycles.device = "GPU"
                print(f"[render] Using GPU ({dev_type}): {[g.name for g in gpus]}")
                break
    except Exception:
        pass

    scene.cycles.samples = samples
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.05
    scene.cycles.use_denoising = True
    scene.cycles.denoiser = "OPENIMAGEDENOISE"
    scene.cycles.max_bounces = 3
    scene.cycles.diffuse_bounces = 1
    scene.cycles.glossy_bounces = 1
    scene.cycles.transmission_bounces = 2
    scene.cycles.transparent_max_bounces = 4

    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Medium High Contrast"
    scene.render.image_settings.file_format = "PNG"


def render_film(args, cams, out_dir):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    scene = bpy.context.scene

    if args.mode == "preview":
        configure_render_engine(samples=24)
        # Save editable .blend project
        blend_path = out_dir / "tala_scene.blend"
        bpy.ops.wm.save_as_mainfile(filepath=str(blend_path))

        # Render 3 required Tala previews (frame 420 = standing/happy neutral pose, or frame 1 for seated)
        # Temporarily pose Tala in clean neutral standing pose at frame 425 for Front/Side/Closeup checks
        scene.frame_set(425)
        end_title = bpy.data.objects.get("End_Title_Card")
        if end_title:
            end_title.hide_render = True
        for cname, fname in [
            ("Preview_Front", "preview_front.png"),
            ("Preview_Side", "preview_side.png"),
            ("Preview_Closeup", "preview_closeup.png"),
        ]:
            scene.camera = cams["previews"][cname]
            scene.render.filepath = str(out_dir / fname)
            bpy.ops.render.render(write_still=True)
        if end_title:
            end_title.hide_render = False

        # Render 1 keyframe per shot with Main_Camera for visual QA
        scene.camera = cams["main"]
        for s_idx, fnum in enumerate([48, 165, 245, 345, 445], start=1):
            scene.frame_set(fnum)
            scene.render.filepath = str(out_dir / f"qa_shot_{s_idx}.png")
            bpy.ops.render.render(write_still=True)

    elif args.mode in ("render", "single"):
        configure_render_engine(samples=args.samples)
        frames_dir = out_dir / "frames"
        frames_dir.mkdir(parents=True, exist_ok=True)
        scene.camera = cams["main"]
        f_start = max(1, args.start)
        f_end = min(TOTAL_FRAMES, args.end)
        for f in range(f_start, f_end + 1):
            scene.frame_set(f)
            scene.render.filepath = str(frames_dir / f"frame_{f:04d}.png")
            bpy.ops.render.render(write_still=True)

        if args.mode == "single":
            blend_path = out_dir / "tala_scene.blend"
            bpy.ops.wm.save_as_mainfile(filepath=str(blend_path))


# ==============================================================================
# MAIN ENTRYPOINT
# ==============================================================================
def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(description="Build & render Tala 3D short film in Blender.")
    parser.add_argument("--mode", choices=["preview", "render", "single"], default="preview")
    parser.add_argument("--out", default="./tala_output")
    parser.add_argument("--start", type=int, default=1)
    parser.add_argument("--end", type=int, default=TOTAL_FRAMES)
    parser.add_argument("--samples", type=int, default=32)
    args = parser.parse_args(argv)

    out_dir = Path(args.out).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    clear_scene()
    mats = build_materials()
    tala = build_tala(mats)
    cafe = build_cafe(mats)
    lights = build_lighting()
    build_animation(tala, cafe, lights, mats)
    cams = build_camera(cafe)
    build_audio(str(out_dir / "tala_audio.wav"))
    render_film(args, cams, out_dir)
    print(f"[tala] Completed mode={args.mode} in {out_dir}")


if __name__ == "__main__":
    main()
