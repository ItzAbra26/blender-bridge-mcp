"""High-level operations shared by the MCP server and the CLI."""
from __future__ import annotations

import time

from . import bridge, config, library, sources
from .sources import sketchfab


def _blender_code(call: str) -> str:
    """bpy_assets.py source followed by one call that sets ``result``."""
    helpers = (config.BLENDER_SIDE_DIR / "bpy_assets.py").read_text(encoding="utf-8")
    return f"{helpers}\n\nresult = {call}\n"


# ---------------------------------------------------------------- live Blender

def status() -> dict:
    out = {"assets_dir": str(config.ASSETS_DIR), "sketchfab_enabled": sketchfab.has_token()}
    try:
        out["blender"] = bridge.send("ping", timeout=5)
    except bridge.BridgeError as e:
        out["blender"] = {"ok": False, "error": str(e)}
    return out


def scene_info(limit: int = 300) -> dict:
    return bridge.send("scene", {"limit": limit})


def execute(code: str, title: str = "code", undo: bool = True, timeout: float = 120) -> dict:
    return bridge.send("execute", {"code": code, "title": title, "undo": undo}, timeout=timeout)


def screenshot(max_width: int = 1000, mode: str = "viewport", path: str | None = None) -> dict:
    config.SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)
    path = path or str(config.SCREENSHOT_DIR / f"viewport_{int(time.time() * 1000)}.png")
    return bridge.send("screenshot", {"path": path, "mode": mode, "max_width": max_width})


def undo(steps: int = 1) -> dict:
    return bridge.send("undo", {"steps": steps})


# ---------------------------------------------------------------- assets

def list_sources() -> dict:
    return {name: {"kinds": s["kinds"], "needs_account": s["account"], "about": s["about"],
                   **({"enabled": sketchfab.has_token()} if name == "sketchfab" else {})}
            for name, s in sources.SOURCES.items()}


def search(source: str, query: str = "", kind: str | None = None, limit: int = 10,
           license: str = "commercial", animated: bool = False, max_faces: int | None = None) -> list[dict]:
    return sources.get(source)["search"](query, kind=kind, limit=limit, license=license,
                                         animated=animated, max_faces=max_faces)


def asset_info(source: str, asset_id: str, resolution: str = "1k", file_index: int | None = None) -> dict:
    plan = sources.get(source)["plan"](asset_id, resolution=resolution, file_index=file_index)
    summary = plan.summary()
    folder = library.asset_folder(plan)
    summary["already_downloaded"] = (folder / "asset.json").exists()
    return summary


def download(source: str, asset_id: str, resolution: str = "1k", file_index: int | None = None,
             user_confirmed: bool = False) -> dict:
    plan = sources.get(source)["plan"](asset_id, resolution=resolution, file_index=file_index)
    folder = library.asset_folder(plan)
    if (folder / "asset.json").exists():
        return {"ok": True, "folder": str(folder), "already_downloaded": True, "kind": plan.kind}
    if not user_confirmed:
        return {"ok": False, "error": "Not downloaded: show this summary to the user, ask for permission, "
                                      "then call again with user_confirmed=true.", **plan.summary()}
    if source == "sketchfab":
        sketchfab.token()  # fail early with setup instructions
    folder, existed = library.download_plan(plan)
    out = {"ok": True, "folder": str(folder), "already_downloaded": existed, "kind": plan.kind,
           "license": plan.license}
    if plan.attribution:
        out["attribution"] = plan.attribution
    if plan.notes:
        out["notes"] = plan.notes
    return out


def import_asset(folder: str, model: str | None = None, location: list[float] | None = None,
                 height: float | None = None, scale: float = 1.0, objects: list[str] | None = None,
                 tiling: float = 1.0, strength: float = 1.0, rotation: float = 0.0,
                 show: bool = True) -> dict:
    path = library.resolve_folder(folder)
    call = (f"apply_asset({str(path)!r}, objects={objects!r}, tiling={tiling!r}, location={location!r}, "
            f"strength={strength!r}, rotation={rotation!r}, show={show!r}, model={model!r}, "
            f"height={height!r}, scale={scale!r})")
    title = f"Import {model or path.name}"[:60]
    return execute(_blender_code(call), title=title, timeout=300)


def set_animation(object_name: str, action: str, fit_frame_range: bool = True, play: bool = True) -> dict:
    call = f"set_animation({object_name!r}, {action!r}, fit_frame_range={fit_frame_range!r})"
    code = _blender_code(call)
    if play:
        code += ("bpy.context.scene.frame_set(bpy.context.scene.frame_start)\n"
                 "if not bpy.context.screen.is_animation_playing:\n"
                 "    bpy.ops.screen.animation_play()\n")
    return execute(code, title=f"Animate {object_name}: {action}"[:60])


def pack_models(folder: str, filter_text: str = "", limit: int = 60) -> dict:
    return library.pack_models(library.resolve_folder(folder), filter_text, limit)


def downloaded() -> list[dict]:
    return library.list_downloaded()


def save_sketchfab_token(value: str) -> str:
    """Validate a Sketchfab token against the API and store it (never printed)."""
    import json
    import os
    import urllib.request
    req = urllib.request.Request(sketchfab.API + "/me", headers={
        "Authorization": f"Token {value}", "User-Agent": config.USER_AGENT})
    with urllib.request.urlopen(req, timeout=30) as r:
        username = json.load(r).get("username")
    config.HOME.mkdir(parents=True, exist_ok=True)
    fd = os.open(config.SKETCHFAB_TOKEN_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(value)
    return username
