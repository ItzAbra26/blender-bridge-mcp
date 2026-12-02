"""Blender Bridge MCP server (stdio).

Exposes the live Blender session (through the Blender Bridge add-on) and five free asset
sources as MCP tools. Run with ``blender-bridge-mcp`` or ``python -m blender_bridge_mcp``.
"""
from __future__ import annotations

from typing import Annotated, Literal

from mcp.server.mcpserver import Image, MCPServer
from mcp.types import ToolAnnotations
from pydantic import Field

from . import __version__, ops
from .bridge import BridgeError
from .sources.common import AssetError

INSTRUCTIONS = """\
Blender Bridge lets you build 3D scenes live in the user's Blender, using free assets.

Workflow:
1. Call blender_status first. If Blender is not connected, ask the user to press N in the 3D
   viewport > Bridge tab > Connect (or work in background scripts instead).
2. Look for assets that fit (search_assets: polyhaven/ambientcg for realistic HDRIs, textures and
   models; kenney/quaternius for low-poly packs, animated characters and animals; sketchfab only
   if enabled). Prefer CC0 sources.
3. ALWAYS show the user what you want to download (get_asset_info: name, source, license, size)
   and ask for permission. Only then call download_asset with user_confirmed=true.
4. Build the scene with import_asset / execute_blender_code. Each call is one undo step.
5. Check your work with get_viewport_screenshot (keep max_width small to save tokens).
6. If an asset needs attribution (CC-BY, Sketchfab), give the user the attribution text.

Tips: look nodes up by type (n.type == 'BSDF_PRINCIPLED'), never by name - names are translated
in non-English Blender UIs. Use height= on import_asset to make packs match in scale.
"""

mcp = MCPServer(name="blender-bridge", title="Blender Bridge", version=__version__,
                instructions=INSTRUCTIONS,
                website_url="https://github.com/ItzAbra26/blender-bridge-mcp")

READ = ToolAnnotations(readOnlyHint=True, openWorldHint=False)
READ_WEB = ToolAnnotations(readOnlyHint=True, openWorldHint=True)
WRITE = ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=False)

Source = Literal["polyhaven", "ambientcg", "kenney", "quaternius", "sketchfab"]


def _safe(fn, *args, **kwargs):
    """Turn expected errors into readable results instead of protocol errors."""
    try:
        return fn(*args, **kwargs)
    except (BridgeError, AssetError) as e:
        return {"ok": False, "error": str(e)}


# ------------------------------------------------------------------ live Blender

@mcp.tool(annotations=READ)
def blender_status() -> dict:
    """Check whether Blender is connected, which file is open, and where assets are stored."""
    return ops.status()


@mcp.tool(annotations=READ)
def get_scene_info(limit: Annotated[int, Field(ge=1, le=2000)] = 300) -> dict:
    """List the objects in the open scene (type, transform, materials, modifiers...)."""
    return _safe(ops.scene_info, limit)


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=True, openWorldHint=False))
def execute_blender_code(
    code: Annotated[str, Field(description="Python using bpy. `C`, `D`, `Vector`, `math` are predefined. "
                                           "Assign to `result` to return a value; print() output is captured.")],
    title: Annotated[str, Field(description="Short label shown in Blender's panel and undo history")] = "code",
    undo_step: Annotated[bool, Field(description="False for read-only queries (no undo step)")] = True,
    timeout: Annotated[float, Field(ge=1, le=900)] = 120,
) -> dict:
    """Run Python inside the live Blender session (main thread, one undo step per call)."""
    return _safe(ops.execute, code, title, undo_step, timeout)


@mcp.tool(annotations=READ)
def get_viewport_screenshot(
    max_width: Annotated[int, Field(ge=200, le=3000, description="Smaller = fewer tokens")] = 1000,
    mode: Annotated[Literal["viewport", "render"], Field(
        description="viewport = what the user sees (with overlays); render = clean OpenGL render")] = "viewport",
):
    """Capture the 3D viewport to check your work visually."""
    res = _safe(ops.screenshot, max_width, mode)
    if not res.get("ok"):
        return res
    return [Image(path=res["path"]), f"Viewport {res['size'][0]}x{res['size'][1]} ({res['mode']})"]


@mcp.tool(annotations=WRITE)
def undo(steps: Annotated[int, Field(ge=1, le=50)] = 1) -> dict:
    """Undo the last steps in Blender (same as pressing Ctrl+Z)."""
    return _safe(ops.undo, steps)


# ------------------------------------------------------------------ assets

@mcp.tool(annotations=READ)
def list_asset_sources() -> dict:
    """Describe the available asset sources, what they offer and whether they need an account."""
    return ops.list_sources()


@mcp.tool(annotations=READ_WEB)
def search_assets(
    source: Source,
    query: Annotated[str, Field(description="Keywords in English, e.g. 'wood floor', 'oak tree', 'cow'")] = "",
    kind: Annotated[Literal["hdri", "texture", "model"] | None,
                    Field(description="polyhaven/ambientcg only")] = None,
    limit: Annotated[int, Field(ge=1, le=50)] = 10,
    license: Annotated[Literal["commercial", "cc0", "by", "all"],
                       Field(description="sketchfab only: license filter")] = "commercial",
    animated: Annotated[bool, Field(description="sketchfab only")] = False,
    max_faces: Annotated[int | None, Field(description="sketchfab only: keep models light")] = None,
) -> dict:
    """Search an asset source. Searching never downloads anything."""
    res = _safe(ops.search, source, query, kind, limit, license, animated, max_faces)
    return res if isinstance(res, dict) else {"ok": True, "results": res}


@mcp.tool(annotations=READ_WEB)
def get_asset_info(
    source: Source,
    asset_id: str,
    resolution: Annotated[str, Field(description="polyhaven/ambientcg: 1k, 2k, 4k...")] = "1k",
    file_index: Annotated[int | None, Field(description="kenney/quaternius: pick another file of the page")] = None,
) -> dict:
    """Exact files, total size, license and attribution of an asset - show this to the user before downloading."""
    return _safe(lambda: {"ok": True, **ops.asset_info(source, asset_id, resolution, file_index)})


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=True))
def download_asset(
    source: Source,
    asset_id: str,
    user_confirmed: Annotated[bool, Field(
        description="Must be true ONLY after the user approved this exact download "
                    "(name, source, size and license shown with get_asset_info).")] = False,
    resolution: str = "1k",
    file_index: int | None = None,
) -> dict:
    """Download an asset into the local library (only images and models are extracted)."""
    return _safe(ops.download, source, asset_id, resolution, file_index, user_confirmed)


@mcp.tool(annotations=READ)
def list_downloaded_assets() -> dict:
    """Assets already in the local library (reuse them without downloading again)."""
    return {"ok": True, "assets": ops.downloaded()}


@mcp.tool(annotations=READ)
def list_pack_models(
    folder: Annotated[str, Field(description="Asset folder from download_asset / list_downloaded_assets")],
    filter: Annotated[str, Field(description="Words that must appear in the model name, e.g. 'tree'")] = "",
    limit: Annotated[int, Field(ge=1, le=500)] = 60,
) -> dict:
    """List the models inside a downloaded pack (Kenney / Quaternius)."""
    return _safe(lambda: {"ok": True, **ops.pack_models(folder, filter, limit)})


@mcp.tool(annotations=WRITE)
def import_asset(
    folder: Annotated[str, Field(description="Downloaded asset folder")],
    model: Annotated[str | None, Field(description="Packs: model name (or part of it) or relative file")] = None,
    location: Annotated[list[float] | None, Field(description="[x, y, z] for models")] = None,
    height: Annotated[float | None, Field(
        description="Models: rescale to this height (m), resting on the ground")] = None,
    scale: float = 1.0,
    objects: Annotated[list[str] | None, Field(description="Textures: object names to receive the material")] = None,
    tiling: Annotated[float, Field(description="Textures: higher = repeats more")] = 1.0,
    strength: Annotated[float, Field(description="HDRIs: light intensity")] = 1.0,
    rotation: Annotated[float, Field(description="HDRIs: rotation in degrees")] = 0.0,
) -> dict:
    """Use a downloaded asset in the live scene: HDRI -> world, texture -> material, model -> import."""
    return _safe(ops.import_asset, folder, model, location, height, scale, objects, tiling, strength, rotation)


@mcp.tool(annotations=WRITE)
def set_animation(
    object_name: Annotated[str, Field(description="Armature (or its root) returned by import_asset")],
    action: Annotated[str, Field(description="Part of the animation name, e.g. 'walk', 'idle', 'run'")],
    fit_frame_range: Annotated[bool, Field(
        description="Set the scene frame range to this animation (use false for the 2nd+ character)")] = True,
    play: bool = True,
) -> dict:
    """Play one of the imported animations (loops automatically if shorter than the scene)."""
    return _safe(ops.set_animation, object_name, action, fit_frame_range, play)


def main() -> None:
    mcp.run("stdio")


if __name__ == "__main__":
    main()
