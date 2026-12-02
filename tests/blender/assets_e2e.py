"""bpy_assets inside a real Blender, with fake assets built on the fly (no network).

  blender -b --factory-startup --python tests/blender/assets_e2e.py
"""
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "src", "blender_bridge_mcp", "blender_side"))

import bpy
import bpy_assets as A

base = tempfile.mkdtemp(prefix="bpy_assets_")
failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"\n     {detail}"))
    if not cond:
        failures.append(name)


def asset(name, meta):
    d = os.path.join(base, name)
    os.makedirs(d)
    with open(os.path.join(d, "asset.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f)
    return d


def image(path, rgba, fmt="JPEG", hdr=False):
    img = bpy.data.images.new("tmp", 64, 32, float_buffer=hdr)
    img.pixels[:] = list(rgba) * (64 * 32)
    img.filepath_raw, img.file_format = path, fmt
    img.save()
    bpy.data.images.remove(img)


def export_selected(objs, path, fmt):
    for o in bpy.data.objects:
        o.select_set(o in objs)
    if fmt == "fbx":
        bpy.ops.export_scene.fbx(filepath=path, use_selection=True, bake_anim=True)
    elif fmt == "obj":
        bpy.ops.wm.obj_export(filepath=path, export_selected_objects=True)
    else:
        bpy.ops.export_scene.gltf(filepath=path, export_format="GLTF_SEPARATE", use_selection=True)


# ---- HDRI
d_hdri = asset("sky_1k", {"kind": "hdri", "name": "Fake Sky", "license": "CC0"})
image(os.path.join(d_hdri, "sky_1k.hdr"), (0.4, 0.6, 1.0, 1), fmt="HDR", hdr=True)
r = A.apply_asset(d_hdri, strength=1.5, rotation=90)
w = bpy.context.scene.world
bg = next(n for n in w.node_tree.nodes if n.type == "BACKGROUND")
check("hdri: new world assigned", w.name == r["world"])
check("hdri: strength", abs(bg.inputs["Strength"].default_value - 1.5) < 1e-6)

# ---- texture (ambientCG naming)
d_tex = asset("Wood_1K", {"kind": "texture", "name": "Fake Wood", "license": "CC0", "dimensions_m": [2.0, 2.0]})
for suffix, col in (("Color", (0.5, 0.3, 0.1, 1)), ("NormalGL", (0.5, 0.5, 1, 1)),
                    ("NormalDX", (0.5, 0.5, 1, 1)), ("Roughness", (0.6, 0.6, 0.6, 1))):
    image(os.path.join(d_tex, f"Wood_1K-JPG_{suffix}.jpg"), col)
maps = A.texture_maps(d_tex)
check("texture: maps detected, DirectX normal ignored",
      sorted(maps) == ["color", "normal", "roughness"] and "NormalGL" in maps["normal"], maps)
bpy.ops.mesh.primitive_plane_add(size=4)
bpy.context.active_object.name = "Floor"
r = A.apply_asset(d_tex, objects=["Floor", "Missing"], tiling=2)
mat = bpy.data.objects["Floor"].data.materials[0]
types = {n.type for n in mat.node_tree.nodes}
check("texture: material assigned", r["assigned_to"] == ["Floor"] and r["not_found"] == ["Missing"], r)
check("texture: nodes", {"TEX_IMAGE", "NORMAL_MAP", "MAPPING"} <= types, types)
check("texture: tiling = tiling / size",
      abs(next(n for n in mat.node_tree.nodes if n.type == "MAPPING").inputs["Scale"].default_value[0] - 1) < 1e-6)
check("texture: viewport colour", abs(mat.diffuse_color[0] - 0.5) < 0.05, list(mat.diffuse_color))

# ---- pack with several formats + an animated FBX that keys its own object scale
d_pack = asset("fake_pack", {"kind": "pack", "name": "Fake Pack", "license": "CC0"})
os.makedirs(os.path.join(d_pack, "FBX"))
os.makedirs(os.path.join(d_pack, "OBJ"))
bpy.ops.mesh.primitive_cube_add()
chair = bpy.context.active_object
export_selected([chair], os.path.join(d_pack, "OBJ", "Chair.obj"), "obj")
export_selected([chair], os.path.join(d_pack, "OBJ", "Table_Round.obj"), "obj")
export_selected([chair], os.path.join(d_pack, "OBJ", "Table_Square.obj"), "obj")
bpy.data.objects.remove(chair)

bpy.ops.object.armature_add()
arm = bpy.context.active_object
arm.name = "CritterRig"
bpy.ops.mesh.primitive_cube_add(size=4, location=(0, 0, 2))  # 4 m tall
body = bpy.context.active_object
body.name = "Critter"
m = bpy.data.materials.new("Invisible")
if not m.node_tree:  # Blender < 5.0 creates materials without nodes
    m.use_nodes = True
next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED").inputs["Alpha"].default_value = 0.0
body.data.materials.append(m)
body.parent = arm
body.modifiers.new("Armature", "ARMATURE").object = arm
for f, z in ((1, 0.0), (11, 0.3)):
    arm.scale = (1, 1, 1)
    arm.location.z = z
    arm.keyframe_insert("scale", frame=f)
    arm.keyframe_insert("location", frame=f)
arm.animation_data.action.name = "CritterRig|Walk"
export_selected([arm, body], os.path.join(d_pack, "FBX", "Critter.fbx"), "fbx")
bpy.data.objects.remove(body)
bpy.data.objects.remove(arm)

check("pack: unique partial name", A.find_model(d_pack, "round").endswith("Table_Round.obj"))
try:
    A.find_model(d_pack, "table")
    check("pack: ambiguous name reported", False)
except LookupError as e:
    check("pack: ambiguous name reported", "table_round" in str(e) and "table_square" in str(e), e)

r = A.apply_asset(d_pack, model="Critter", location=(5, 5, 0), height=0.5)
root = bpy.data.objects[r["objects"][0]]
critter = next(bpy.data.objects[n] for n in r["objects"] if bpy.data.objects[n].type == "MESH")
check("model: height", abs(r["size_m"][2] - 0.5) < 0.01, r)
placed = tuple(round(x, 2) for x in root.location[:2])
check("model: placed by an Empty root", root.type == "EMPTY" and placed == (5, 5), placed)
check("model: animations reported", bool(r.get("animations")), r)
alpha = next(n for n in critter.data.materials[0].node_tree.nodes if n.type == "BSDF_PRINCIPLED").inputs["Alpha"]
check("model: zero alpha fixed", alpha.default_value == 1.0)
check("model: armature hidden", bpy.data.objects[r["armature"]].hide_get())

sc = bpy.context.scene
sc.frame_start, sc.frame_end = 1, 60
a = A.set_animation(r["armature"], "walk", fit_frame_range=False)
check("animation: short action looped", a.get("loop", 0) > 5, a)
for f in (1, 11, 40):
    sc.frame_set(f)
    box = A.world_bounds([critter])
    check(f"animation keeps the size (frame {f})", box and abs((box[1].z - box[0].z) - 0.5) < 0.02, box)

r = A.apply_asset(d_pack, model="OBJ/Table_Square.obj")
check("pack: import by relative path", r["file"].replace("\\", "/") == "OBJ/Table_Square.obj", r)

print("\nRESULT:", "ALL PASSED" if not failures else f"{len(failures)} FAILED: {failures}")
sys.exit(1 if failures else 0)
