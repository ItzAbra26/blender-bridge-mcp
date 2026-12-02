"""Build the README showcase live in Blender: a low-poly campfire diorama with walking animals.

Uses only CC0 assets: Kenney "Nature Kit" + "Mini Characters", Quaternius "Farm Animals" and a
Poly Haven sky. Download them first (the script tells you the exact commands if one is missing):

    blender-bridge download kenney nature-kit --yes
    blender-bridge download kenney mini-characters --yes
    blender-bridge download quaternius lowpoly-animated-farm-animal-pack --yes
    blender-bridge download polyhaven kloofendal_48d_partly_cloudy_puresky --yes

Then connect Blender (N > Bridge > Connect) and run:

    python examples/campfire_diorama.py [--shots folder]

Every step goes through the same operations the MCP tools use, so this is also what an AI
assistant does when you ask it for "a cozy campfire scene with farm animals".
"""
import argparse
import math
import sys
from pathlib import Path

from blender_bridge_mcp import library, ops

NATURE, CHARS = "nature-kit", "mini-characters"
FARM, SKY = "lowpoly-animated-farm-animal-pack", "kloofendal_48d_partly_cloudy_puresky_1k"
FRAMES = 120


def need(folder):
    try:
        return str(library.resolve_folder(folder))
    except Exception:
        sys.exit(f"Missing asset '{folder}'. See the download commands at the top of this script.")


def run(code, title, undo=True):
    r = ops.execute(code, title, undo)
    if not r.get("ok"):
        sys.exit(f"{title} failed:\n{r.get('error')}")
    return r.get("result")


def place(folder, model, x, y, height, rot=0.0):
    r = ops.import_asset(folder, model=model, location=[x, y, 0.0], height=height)
    if not r.get("ok"):
        sys.exit(f"Import {model} failed:\n{r.get('error')}")
    res = r["result"]
    if rot:
        run(f"D.objects[{res['objects'][0]!r}].rotation_euler.z = {math.radians(rot)!r}", f"Turn {model}")
    return res


shot_n = [0]


def shot(folder):
    if folder:
        run("""
for o in C.selected_objects:
    o.select_set(False)
for region in C.area.regions:
    if region.type == "UI":
        region.active_panel_category = "Bridge"
""", "Tidy viewport", undo=False)
        shot_n[0] += 1
        ops.screenshot(1100, "viewport", str(Path(folder) / f"step_{shot_n[0]:02d}.png"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--shots", help="save a viewport screenshot after every step into this folder")
    args = ap.parse_args()
    nature, chars, farm, sky = need(NATURE), need(CHARS), need(FARM), need(SKY)

    run(f"""
sc = D.scenes.new("Campfire Diorama")
C.window.scene = sc
sc.frame_start, sc.frame_end, sc.render.fps = 1, {FRAMES}, 24
sc.render.engine = "BLENDER_EEVEE"
space = C.space_data
space.shading.type = "RENDERED"
space.show_region_ui = True          # keep the Bridge panel visible
space.overlay.show_floor = False
space.overlay.show_relationship_lines = False
space.overlay.show_extras = False    # hide empties, lights and cameras
space.overlay.show_axis_x = space.overlay.show_axis_y = False
r3d = space.region_3d
r3d.view_perspective = "PERSP"
r3d.view_location = (0, 0, 0.6)
r3d.view_distance = 17.5
r3d.view_rotation = Euler((math.radians(58), 0, math.radians(38))).to_quaternion()
""", "New scene")
    shot(args.shots)

    # 1. A round grass island with dirt sides, modelled with code
    run("""
bpy.ops.mesh.primitive_cylinder_add(vertices=64, radius=4.2, depth=0.6, location=(0, 0, -0.3))
isl = C.active_object; isl.name = "Island"
def mat(name, rgb, rough=0.9):
    m = D.materials.new(name)
    if not m.node_tree: m.use_nodes = True
    b = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    b.inputs["Base Color"].default_value = (*rgb, 1); b.inputs["Roughness"].default_value = rough
    m.diffuse_color = (*rgb, 1)
    return m
isl.data.materials.append(mat("Grass", (0.20, 0.55, 0.16)))
isl.data.materials.append(mat("Dirt", (0.33, 0.19, 0.09)))
for p in isl.data.polygons:
    p.material_index = 0 if p.normal.z > 0.5 else 1
bev = isl.modifiers.new("Bevel", "BEVEL"); bev.width = 0.08; bev.segments = 3
bpy.ops.object.shade_smooth()
""", "Grass island")
    shot(args.shots)

    # 2. Sky and light from Poly Haven
    ops.import_asset(sky, strength=1.2, rotation=40)
    run("""
sun = D.lights.new("Sun", "SUN"); sun.energy = 3.0; sun.angle = math.radians(3)
o = D.objects.new("Sun", sun); C.scene.collection.objects.link(o)
o.rotation_euler = (math.radians(50), 0, math.radians(30))
""", "Sun")
    shot(args.shots)

    # 3. A ring of trees, rocks and bushes from Kenney's Nature Kit
    # leave the side facing the camera (around 315 deg) open, like a diorama
    trees = [("tree_oak", 5), ("tree_pineTallA", 40), ("tree_default", 75), ("tree_fat", 110),
             ("tree_pineRoundC", 145), ("tree_detailed", 180), ("tree_cone", 212), ("tree_tall", 245),
             ("tree_pineTallB", 272)]
    for i, (name, angle) in enumerate(trees):
        a = math.radians(angle)
        r = 3.45 + 0.25 * (i % 2)
        place(nature, name, r * math.cos(a), r * math.sin(a), 2.0 + 0.6 * ((i * 7) % 3) / 2, rot=i * 47)
    shot(args.shots)
    for name, a, r, h in [("rock_largeA", 200, 3.0, 0.45), ("rock_tallB", 300, 3.1, 0.6),
                          ("plant_bushLarge", 95, 3.0, 0.55), ("plant_bushDetailed", 255, 2.9, 0.45),
                          ("stump_roundDetailed", 160, 2.95, 0.35)]:
        place(nature, name, r * math.cos(math.radians(a)), r * math.sin(math.radians(a)), h, rot=a)

    # 4. Campsite in the middle
    place(nature, "campfire_stones", 0.25, -0.2, 0.35)
    place(nature, "tent_detailedOpen", -0.95, 0.85, 1.15, rot=-35)
    place(nature, "log_stack", 1.0, 0.75, 0.4, rot=20)
    place(nature, "log_large", 0.95, -0.95, 0.3, rot=70)
    for i, name in enumerate(["flower_redA", "flower_yellowB", "flower_purpleA", "mushroom_redGroup",
                              "flower_yellowA", "mushroom_tanGroup", "flower_redC", "grass_large"]):
        a = math.radians(i * 45 + 25)
        place(nature, name, 2.75 * math.cos(a), 2.75 * math.sin(a), 0.28)
    shot(args.shots)

    # 5. Animals and a camper walking around the fire (Quaternius + Kenney, rigged + animated)
    walkers = [(farm, "Cow", 0.95, "WalkSlow", 0), (farm, "Horse", 1.15, "Walk", 75),
               (farm, "Sheep", 0.6, "Walk", 150), (farm, "Pig", 0.5, "Walk", 215),
               (chars, "character-female-b", 0.8, "walk", 290)]
    for folder, model, height, action, start in walkers:
        res = place(folder, model, 2.15, 0, height)
        ops.set_animation(res["armature"], action, fit_frame_range=False, play=False)
        run(f"""
root = D.objects[{res['objects'][0]!r}]
arm = D.objects[{res['armature']!r}]
# which way does the model look? compare a head bone with the body centre (fallback: -Y)
head = next((b for b in arm.pose.bones if "head" in b.name.lower()), None)
fwd = -1.0
if head:
    hp = arm.matrix_world @ head.head
    fwd = 1.0 if hp.y > root.matrix_world.translation.y else -1.0
root.rotation_euler.z = 0 if fwd > 0 else math.pi
pivot = D.objects.new("Walk pivot {model}", None)
root.users_collection[0].objects.link(pivot)
root.parent = pivot
prefs = C.preferences.edit
old = prefs.keyframe_new_interpolation_type
prefs.keyframe_new_interpolation_type = "LINEAR"
start = math.radians({start})
pivot.rotation_euler.z = start
pivot.keyframe_insert("rotation_euler", index=2, frame=1)
pivot.rotation_euler.z = start + math.radians(80)
pivot.keyframe_insert("rotation_euler", index=2, frame={FRAMES})
prefs.keyframe_new_interpolation_type = old
""", f"Walk path {model}")
    run("""
cam = D.cameras.new("Camera"); cam.lens = 40
c = D.objects.new("Camera", cam); C.scene.collection.objects.link(c); C.scene.camera = c
c.location = (9.6, -9.6, 6.9)
C.scene.view_settings.view_transform = "Standard"   # punchier colours for a stylized scene
t = c.constraints.new("TRACK_TO"); tgt = D.objects.new("Camera target", None)
C.scene.collection.objects.link(tgt); tgt.location = (0, 0, 0.35); t.target = tgt
C.scene.frame_set(1)
if not C.screen.is_animation_playing:
    bpy.ops.screen.animation_play()
""", "Camera + play")
    shot(args.shots)
    print("Done: the diorama is playing in Blender.")


if __name__ == "__main__":
    main()
