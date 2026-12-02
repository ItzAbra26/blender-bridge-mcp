---
name: blender-bridge
description: Build, edit, light, animate and render 3D scenes in Blender using the Blender Bridge MCP tools and free assets (Poly Haven, ambientCG, Kenney, Quaternius, optional Sketchfab). Use when the user asks to model, create a scene, place objects, add textures/HDRIs/characters, animate or render something in Blender.
---

# Blender Bridge workflow

You can work **live** in the user's Blender (they watch objects appear) through the
`blender-bridge` MCP tools, and pull free assets from five sources.

## 1. Connect

- Call `blender_status`. If `blender.ok` is false, tell the user:
  *open Blender → press **N** in the 3D viewport → **Bridge** tab → **Connect***.
- First-time setup (only if the add-on is missing): the user runs `blender-bridge install-addon`
  (or installs the zip from the GitHub release via *Edit → Preferences → Get Extensions → Install from Disk*).
- Suggest saving the .blend before big changes. Every call is one undo step (Ctrl+Z works).

## 2. Plan the scene, then pick sources

| Need | Source |
|---|---|
| Realistic lighting (sky, studio, sunset) | `polyhaven` / `ambientcg`, kind `hdri` |
| Realistic surfaces (wood, stone, metal, fabric) | `polyhaven` / `ambientcg`, kind `texture` |
| Realistic props and furniture | `polyhaven`, kind `model` |
| Low-poly / stylized worlds (nature, city, castles, vehicles) | `kenney` packs |
| Animated characters and animals, stylized props | `quaternius` packs (also `kenney` mini characters) |
| Something very specific (a given car, creature…) | `sketchfab` (only if `list_asset_sources` says it is enabled) |

Don't mix realistic and low-poly assets unless the user wants that look. Build simple shapes
(walls, floors, primitives) yourself with `execute_blender_code` instead of downloading them.

## 3. Ask before downloading — always

1. `search_assets` (searching downloads nothing; reuse `list_downloaded_assets` first).
2. `get_asset_info` for each candidate.
3. Show the user **one compact table**: name, source, what it is, license, size. Ask for a yes.
4. Only after an explicit yes: `download_asset(..., user_confirmed=true)`.

Mention licenses that need credit (CC-BY, every Sketchfab model) and give the attribution text
from the download result at the end. Kenney/Quaternius accept optional donations.

## 4. Build

- `import_asset` with `location` and **`height`** (metres) for models — packs use different
  scales (a Kenney tree is ~1.5 units, a Quaternius cow ~5 units), `height` fixes that and rests
  the model on the ground. Texture: `objects=[...]`, `tiling`. HDRI: `strength`, `rotation`.
- Packs: `list_pack_models(folder, filter="tree")` to find model names.
- Animated models: `import_asset` returns `animations` and `armature`;
  `set_animation(armature, "walk")` (use `fit_frame_range=false` for the 2nd+ character).
- `execute_blender_code` for everything else. Look nodes up by type
  (`n.type == "BSDF_PRINCIPLED"`), never by name: names are translated in non-English UIs.
  Return data with `result = ...`; use `undo_step=false` for read-only queries.

## 5. Check your work

`get_viewport_screenshot(max_width=800)` after meaningful steps — not after every call (images
cost tokens). Fix what looks wrong (scale, floating objects, invisible materials) before
reporting.

## 6. Rendering

Heavy work (long renders, fluid/smoke simulations) freezes the open Blender. Prefer: save the
file, then render in the background with a script:

```bash
blender -b scene.blend --python-expr "import bpy; s=bpy.context.scene; s.render.engine='CYCLES'; s.cycles.samples=24; s.cycles.use_denoising=True" -o //render_#### -f 1
```

Use Cycles with few samples + denoiser for glass/water; Eevee is fine (and fast) for stylized
low-poly scenes. Enable the GPU in the script — device preferences are not saved in .blend files.
