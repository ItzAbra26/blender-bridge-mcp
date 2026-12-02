# SPDX-License-Identifier: GPL-3.0-or-later
"""Blender-side helpers (bpy) to use assets downloaded by Blender Bridge MCP.

This file runs *inside* Blender. It is used in two ways:
* The MCP server sends its source through the live bridge, followed by one function call.
* Background scripts can import it: ``sys.path.insert(0, folder); import bpy_assets``.

Nodes are always looked up by type, never by name: node names are translated when Blender's
UI language is not English ("Principled BSDF" becomes "BSDF Principista" in Spanish, etc.).
"""
import json
import math
import os

import bpy
from mathutils import Vector

MODEL_FORMATS = (".glb", ".gltf", ".fbx", ".obj")  # preference order
IMAGES = (".jpg", ".jpeg", ".png", ".exr", ".hdr", ".tga", ".bmp")
MAP_PATTERNS = {  # lower case. Poly Haven: _diff_/_nor_gl_/_rough_; ambientCG: _Color/_NormalGL/...
    "color": ("_diff_", "_diffuse", "_color", "_basecolor", "_albedo"),
    "normal": ("_nor_gl", "_normalgl"),
    "roughness": ("_rough",),
    "metallic": ("_metal",),
    "opacity": ("_opacity", "_alpha"),
}


# --------------------------------------------------------------------------
# Small helpers
# --------------------------------------------------------------------------

def _principled(node_tree):
    return next(n for n in node_tree.nodes if n.type == "BSDF_PRINCIPLED")


def _node(node_tree, node_type):
    return next(n for n in node_tree.nodes if n.type == node_type)


def _image(path, color=True):
    img = bpy.data.images.load(os.path.abspath(path), check_existing=True)
    if not color:
        img.colorspace_settings.name = "Non-Color"
    return img


def world_bounds(objects):
    """(min, max) world-space corners of the visible meshes in ``objects``."""
    bpy.context.view_layer.update()
    pts = [o.matrix_world @ Vector(c) for o in objects
           if o.type == "MESH" and not o.hide_render for c in o.bound_box]
    if not pts:
        return None
    return (Vector([min(p[i] for p in pts) for i in range(3)]),
            Vector([max(p[i] for p in pts) for i in range(3)]))


def show_in_viewport(material_preview=True, use_world=False):
    """Switch the viewport to Material Preview so textures and HDRIs are visible."""
    space = getattr(bpy.context, "space_data", None)
    if not space or space.type != "VIEW_3D":
        return False
    if material_preview and space.shading.type == "SOLID":
        space.shading.type = "MATERIAL"
    if use_world:
        space.shading.use_scene_world = True
    return True


# --------------------------------------------------------------------------
# Textures / materials
# --------------------------------------------------------------------------

def texture_maps(folder):
    """{'color': path, 'normal': path, ...} detected from file names (DirectX normals ignored)."""
    maps = {}
    for root, _, files in os.walk(folder):
        for f in sorted(files):
            name = f.lower()
            if not name.endswith(IMAGES) or "_nor_dx" in name or "_normaldx" in name:
                continue
            for key, patterns in MAP_PATTERNS.items():
                if key not in maps and any(p in name for p in patterns):
                    maps[key] = os.path.join(root, f)
                    break
    return maps


def pbr_material(name, maps, size_m=1.0, tiling=1.0, coords="box"):
    """Principled BSDF material wired to image textures.

    coords="box": box projection in object space - works without UVs; the texture covers
    ``size_m`` metres and repeats ``tiling`` times more. coords="uv": uses the UV map.
    """
    m = bpy.data.materials.new(name)
    if not m.node_tree:
        m.use_nodes = True
    nt = m.node_tree
    bsdf = _principled(nt)
    bsdf.location = (300, 300)
    _node(nt, "OUTPUT_MATERIAL").location = (650, 300)

    tc = nt.nodes.new("ShaderNodeTexCoord")
    tc.location = (-900, 300)
    mapping = nt.nodes.new("ShaderNodeMapping")
    mapping.location = (-700, 300)
    rep = tiling / max(size_m, 1e-6) if coords == "box" else tiling
    mapping.inputs["Scale"].default_value = (rep, rep, rep)
    nt.links.new(tc.outputs["Object" if coords == "box" else "UV"], mapping.inputs["Vector"])

    y = 600
    for key in ("color", "roughness", "metallic", "normal", "opacity"):
        if key not in maps:
            continue
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.location = (-400, y)
        y -= 300
        tex.image = _image(maps[key], color=(key == "color"))
        if coords == "box":
            tex.projection = "BOX"
            tex.projection_blend = 0.25
        nt.links.new(mapping.outputs["Vector"], tex.inputs["Vector"])
        if key == "color":
            nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
        elif key == "roughness":
            nt.links.new(tex.outputs["Color"], bsdf.inputs["Roughness"])
        elif key == "metallic":
            nt.links.new(tex.outputs["Color"], bsdf.inputs["Metallic"])
        elif key == "opacity":
            nt.links.new(tex.outputs["Color"], bsdf.inputs["Alpha"])
        elif key == "normal":
            nm = nt.nodes.new("ShaderNodeNormalMap")
            nm.location = (0, -200)
            nt.links.new(tex.outputs["Color"], nm.inputs["Color"])
            nt.links.new(nm.outputs["Normal"], bsdf.inputs["Normal"])
    if "color" in maps:  # approximate colour for the Solid viewport mode
        img = _image(maps["color"])
        if img.size[0] and len(img.pixels) >= 4:
            px = img.pixels[:]
            step = max(4, (len(px) // 4 // 2000) * 4)
            samples = [px[i:i + 3] for i in range(0, len(px) - 3, step)]
            m.diffuse_color = (*[sum(c[k] for c in samples) / len(samples) for k in range(3)], 1)
    return m


def assign_material(material, object_names):
    done, missing = [], []
    for n in object_names or []:
        o = bpy.data.objects.get(n)
        if not o or not hasattr(o.data, "materials"):
            missing.append(n)
            continue
        o.data.materials.clear()
        o.data.materials.append(material)
        done.append(n)
    return done, missing


# --------------------------------------------------------------------------
# HDRI
# --------------------------------------------------------------------------

def set_hdri(path, name=None, strength=1.0, rotation_deg=0.0):
    """Create a new World with the HDRI and make it the scene world (the old one is kept)."""
    w = bpy.data.worlds.new(f"HDRI {name or os.path.basename(path)}")
    if not w.node_tree:
        w.use_nodes = True
    nt = w.node_tree
    nt.nodes.clear()
    tc = nt.nodes.new("ShaderNodeTexCoord")
    tc.location = (-900, 0)
    mapping = nt.nodes.new("ShaderNodeMapping")
    mapping.location = (-700, 0)
    mapping.inputs["Rotation"].default_value[2] = math.radians(rotation_deg)
    env = nt.nodes.new("ShaderNodeTexEnvironment")
    env.location = (-450, 0)
    env.image = _image(path)
    bg = nt.nodes.new("ShaderNodeBackground")
    bg.location = (-150, 0)
    bg.inputs["Strength"].default_value = strength
    out = nt.nodes.new("ShaderNodeOutputWorld")
    out.location = (100, 0)
    nt.links.new(tc.outputs["Generated"], mapping.inputs["Vector"])
    nt.links.new(mapping.outputs["Vector"], env.inputs["Vector"])
    nt.links.new(env.outputs["Color"], bg.inputs["Color"])
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])
    bpy.context.scene.world = w
    return w


# --------------------------------------------------------------------------
# Models
# --------------------------------------------------------------------------

def _hide_bone_shapes(new_objects):
    """Importers create helper meshes (e.g. 'Icosphere') used only to draw bones."""
    shapes = {pb.custom_shape for o in new_objects if o.type == "ARMATURE"
              for pb in o.pose.bones if pb.custom_shape}
    for o in new_objects:
        if o in shapes:
            o.hide_set(True)
            o.hide_render = True


def _fix_zero_alpha(new_objects):
    """Some FBX files (e.g. Quaternius) import with Alpha = 0, making the model invisible."""
    fixed = []
    for o in new_objects:
        for m in getattr(o.data, "materials", None) or []:
            if not m or not m.node_tree or m.name in fixed:
                continue
            b = next((n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
            if b and not b.inputs["Alpha"].is_linked and b.inputs["Alpha"].default_value < 0.01:
                b.inputs["Alpha"].default_value = 1.0
                fixed.append(m.name)
    return fixed


def import_model(path, name, location=None, scale=1.0, height=None):
    """Import .glb/.gltf/.fbx/.obj into its own collection, parented to an Empty "root".

    The root carries placement and size, so animations that key the armature object itself
    (common in FBX files) cannot undo them. ``height`` rescales the model to that height in
    metres and rests it on z = location[2].
    """
    path = os.path.abspath(path)
    ext = os.path.splitext(path)[1].lower()
    before = set(bpy.data.objects)
    if ext in (".glb", ".gltf"):
        bpy.ops.import_scene.gltf(filepath=path)
    elif ext == ".fbx":
        bpy.ops.import_scene.fbx(filepath=path)
    elif ext == ".obj":
        bpy.ops.wm.obj_import(filepath=path)
    else:
        raise ValueError(f"Unsupported format: {ext}")
    new = [o for o in bpy.data.objects if o not in before]
    col = bpy.data.collections.new(name)
    bpy.context.scene.collection.children.link(col)
    for o in new:
        for c in list(o.users_collection):
            c.objects.unlink(o)
        col.objects.link(o)
    _hide_bone_shapes(new)
    _fix_zero_alpha(new)
    for o in new:  # bones clutter the viewport; animation still works when hidden
        if o.type == "ARMATURE":
            o.hide_set(True)

    root = bpy.data.objects.new(f"{name} (root)", None)
    root.empty_display_size = 0.25
    col.objects.link(root)
    for o in [o for o in new if o.parent not in new]:
        o.parent = root  # root sits at the origin, unrotated: nothing moves when parenting
    root.scale = (scale, scale, scale)
    if location:
        root.location = Vector(location)
    if height:
        box = world_bounds(new)
        if box and box[1].z - box[0].z > 1e-6:
            root.scale = root.scale * (height / (box[1].z - box[0].z))
            box = world_bounds(new)
            root.location.z += (location[2] if location else 0.0) - box[0].z
    return col, [root] + new


def find_model(folder, model):
    """Path of a model inside a pack: by relative path, exact name, or unique partial name."""
    direct = os.path.join(folder, model)
    if os.path.isfile(direct):
        return direct
    best = {}
    for root, _, files in os.walk(folder):
        for f in files:
            base, ext = os.path.splitext(f)
            if ext.lower() in MODEL_FORMATS:
                prio = MODEL_FORMATS.index(ext.lower())
                k = base.lower()
                if k not in best or prio < best[k][0]:
                    best[k] = (prio, os.path.join(root, f))
    m = model.lower()
    if m in best:
        return best[m][1]
    similar = sorted(k for k in best if m in k)
    if len(similar) == 1:
        return best[similar[0]][1]
    if similar:
        raise LookupError(f"'{model}' matches several models: {', '.join(similar[:15])}")
    raise LookupError(f"No model named '{model}' in this pack")


def set_animation(object_name, action_contains, fit_frame_range=True):
    """Play the action whose name contains ``action_contains`` (e.g. 'walk') on an armature.

    If the action is shorter than the scene frame range, it is looped with an NLA strip.
    """
    o = bpy.data.objects[object_name]
    if o.type != "ARMATURE":
        o = next((c for c in o.children_recursive if c.type == "ARMATURE"), o)
    candidates = [a for a in bpy.data.actions if action_contains.lower() in a.name.lower()]
    candidates.sort(key=lambda a: (o.name.lower() not in a.name.lower(), len(a.name)))
    if not candidates:
        raise LookupError(f"No action containing '{action_contains}'")
    act = candidates[0]
    o.animation_data_create()
    for t in o.animation_data.nla_tracks:  # the glTF importer leaves NLA tracks around
        t.mute = True
    o.animation_data.action = act
    if hasattr(o.animation_data, "action_slot") and o.animation_data.action_slot is None:
        if len(getattr(act, "slots", [])):
            o.animation_data.action_slot = act.slots[0]
    start, end = (int(round(x)) for x in act.frame_range)
    sc = bpy.context.scene
    if fit_frame_range:
        sc.frame_start, sc.frame_end = start, max(end, start + 1)
    res = {"object": o.name, "action": act.name, "frames": [start, end]}
    length = max(end - start, 1)
    if sc.frame_end - sc.frame_start > length:
        o.animation_data.action = None
        track = o.animation_data.nla_tracks.new()
        track.name = f"Loop {act.name}"
        strip = track.strips.new(act.name, sc.frame_start, act)
        if hasattr(strip, "action_slot") and strip.action_slot is None and len(getattr(act, "slots", [])):
            strip.action_slot = act.slots[0]
        strip.repeat = (sc.frame_end - sc.frame_start) / length + 1
        res["loop"] = round(strip.repeat, 2)
    return res


# --------------------------------------------------------------------------
# Entry point used by the MCP server
# --------------------------------------------------------------------------

def apply_asset(folder, objects=None, tiling=1.0, location=None, strength=1.0, rotation=0.0,
                show=True, model=None, height=None, scale=1.0):
    """Use a downloaded asset folder (its asset.json says what it is)."""
    with open(os.path.join(folder, "asset.json"), encoding="utf-8") as f:
        meta = json.load(f)
    kind, name = meta["kind"], meta["name"]
    files = [os.path.join(r, f) for r, _, fs in os.walk(folder) for f in fs]
    res = {"kind": kind, "name": name, "license": meta.get("license")}
    if meta.get("attribution"):
        res["attribution"] = meta["attribution"]

    if kind == "hdri":
        path = next((a for a in files if a.lower().endswith((".hdr", ".exr"))), None)
        if not path:
            raise FileNotFoundError("No .hdr/.exr file in " + folder)
        res["world"] = set_hdri(path, name, strength, rotation).name
        if show:
            res["viewport"] = show_in_viewport(use_world=True)
    elif kind == "texture":
        maps = texture_maps(folder)
        if "color" not in maps:
            raise FileNotFoundError("No colour map found in " + folder)
        dims = meta.get("dimensions_m") or [1.0]
        mat = pbr_material(name, maps, size_m=dims[0] or 1.0, tiling=tiling)
        done, missing = assign_material(mat, objects)
        res.update(material=mat.name, maps=sorted(maps), assigned_to=done)
        if missing:
            res["not_found"] = missing
        if show and done:
            res["viewport"] = show_in_viewport()
    elif kind in ("model", "pack"):
        if kind == "pack":
            if not model:
                raise ValueError("This is a pack: say which model to import (model=...)")
            path = find_model(folder, model)
            col_name = os.path.splitext(os.path.basename(path))[0]
        else:
            path = next((a for ext in MODEL_FORMATS for a in files if a.lower().endswith(ext)), None)
            if not path:
                raise FileNotFoundError("No model file in " + folder)
            col_name = name
        actions_before = set(bpy.data.actions)
        col, new = import_model(path, col_name, location, scale, height)
        actions = [a.name for a in bpy.data.actions if a not in actions_before]
        res.update(file=os.path.relpath(path, folder), collection=col.name, objects=[o.name for o in new])
        box = world_bounds(new)
        if box:
            res["size_m"] = [round(box[1][i] - box[0][i], 3) for i in range(3)]
        armature = next((o for o in new if o.type == "ARMATURE"), None)
        if armature:
            res["armature"] = armature.name
        if actions:
            res["animations"] = actions
        if show:
            res["viewport"] = show_in_viewport()
    else:
        raise ValueError(f"Unknown asset kind: {kind}")
    return res
