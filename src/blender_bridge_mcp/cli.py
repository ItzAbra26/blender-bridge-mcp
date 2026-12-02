"""`blender-bridge` command line: setup helpers plus the same operations as the MCP tools."""
from __future__ import annotations

import argparse
import getpass
import json
import sys
import urllib.error

from . import __version__, addon, ops
from .bridge import BridgeError
from .sources.common import AssetError

SOURCES = ["polyhaven", "ambientcg", "kenney", "quaternius", "sketchfab"]


def _print(obj) -> None:
    print(json.dumps(obj, ensure_ascii=False, indent=1))


def _sketchfab_login() -> dict:
    print("Paste your Sketchfab API token (Settings > Password & API). It will not be shown.")
    value = getpass.getpass("Token: ").strip()
    if not value:
        return {"ok": False, "error": "Nothing saved"}
    try:
        user = ops.save_sketchfab_token(value)
    except urllib.error.HTTPError as e:
        return {"ok": False, "error": f"Sketchfab rejected the token (HTTP {e.code}). Nothing saved."}
    return {"ok": True, "account": user, "message": "Token saved. Sketchfab is now enabled."}


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="blender-bridge", description="Blender Bridge MCP tools")
    p.add_argument("--version", action="version", version=f"blender-bridge {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)

    a = sub.add_parser("install-addon", help="install/update the Blender add-on")
    a.add_argument("--blender", help="path to the Blender executable")
    z = sub.add_parser("addon-zip", help="build the add-on zip for manual install")
    z.add_argument("--out", default=".")
    sub.add_parser("sketchfab-login", help="store your own Sketchfab API token (hidden input)")
    sub.add_parser("sketchfab-logout", help="delete the stored Sketchfab token")
    sub.add_parser("status")
    s = sub.add_parser("scene")
    s.add_argument("--limit", type=int, default=300)
    x = sub.add_parser("exec", help="run Python in the live Blender")
    x.add_argument("file", nargs="?", help=".py file, or - for stdin")
    x.add_argument("-c", "--code")
    x.add_argument("--title", default="code")
    x.add_argument("--query", action="store_true", help="read-only: no undo step")
    sc = sub.add_parser("screenshot")
    sc.add_argument("path", nargs="?")
    sc.add_argument("--max-width", type=int, default=1000)
    sc.add_argument("--mode", choices=["viewport", "render"], default="viewport")
    u = sub.add_parser("undo")
    u.add_argument("--steps", type=int, default=1)
    sub.add_parser("sources")
    se = sub.add_parser("search")
    se.add_argument("source", choices=SOURCES)
    se.add_argument("query", nargs="?", default="")
    se.add_argument("--kind", choices=["hdri", "texture", "model"])
    se.add_argument("--limit", type=int, default=10)
    se.add_argument("--license", choices=["commercial", "cc0", "by", "all"], default="commercial")
    se.add_argument("--animated", action="store_true")
    se.add_argument("--max-faces", type=int)
    for name in ("info", "download"):
        d = sub.add_parser(name)
        d.add_argument("source", choices=SOURCES)
        d.add_argument("asset_id")
        d.add_argument("--resolution", default="1k")
        d.add_argument("--file-index", type=int)
        if name == "download":
            d.add_argument("--yes", action="store_true", help="confirm the download")
    sub.add_parser("list")
    pm = sub.add_parser("pack-models")
    pm.add_argument("folder")
    pm.add_argument("filter", nargs="?", default="")
    pm.add_argument("--limit", type=int, default=60)
    im = sub.add_parser("import", help="use a downloaded asset in the live Blender")
    im.add_argument("folder")
    im.add_argument("--model")
    im.add_argument("--location", type=float, nargs=3)
    im.add_argument("--height", type=float)
    im.add_argument("--scale", type=float, default=1.0)
    im.add_argument("--object", action="append", dest="objects")
    im.add_argument("--tiling", type=float, default=1.0)
    im.add_argument("--strength", type=float, default=1.0)
    im.add_argument("--rotation", type=float, default=0.0)
    an = sub.add_parser("animate")
    an.add_argument("object")
    an.add_argument("action")
    an.add_argument("--keep-range", action="store_true", help="do not change the scene frame range")
    return p


def run(args) -> dict | list:
    c = args.cmd
    if c == "install-addon":
        return addon.install(args.blender)
    if c == "addon-zip":
        return {"ok": True, "zip": str(addon.build_zip(args.out))}
    if c == "sketchfab-login":
        return _sketchfab_login()
    if c == "sketchfab-logout":
        from . import config
        existed = config.SKETCHFAB_TOKEN_FILE.exists()
        config.SKETCHFAB_TOKEN_FILE.unlink(missing_ok=True)
        return {"ok": True, "removed": existed}
    if c == "status":
        return ops.status()
    if c == "scene":
        return ops.scene_info(args.limit)
    if c == "exec":
        if args.code is not None:
            code = args.code
        elif args.file == "-":
            code = sys.stdin.read()
        elif args.file:
            with open(args.file, encoding="utf-8") as f:
                code = f.read()
        else:
            raise SystemExit("exec needs a file, - or -c CODE")
        return ops.execute(code, args.title, not args.query)
    if c == "screenshot":
        return ops.screenshot(args.max_width, args.mode, args.path)
    if c == "undo":
        return ops.undo(args.steps)
    if c == "sources":
        return ops.list_sources()
    if c == "search":
        return ops.search(args.source, args.query, args.kind, args.limit, args.license,
                          args.animated, args.max_faces)
    if c == "info":
        return ops.asset_info(args.source, args.asset_id, args.resolution, args.file_index)
    if c == "download":
        return ops.download(args.source, args.asset_id, args.resolution, args.file_index, args.yes)
    if c == "list":
        return ops.downloaded()
    if c == "pack-models":
        return ops.pack_models(args.folder, args.filter, args.limit)
    if c == "import":
        return ops.import_asset(args.folder, args.model, args.location, args.height, args.scale,
                                args.objects, args.tiling, args.strength, args.rotation)
    if c == "animate":
        return ops.set_animation(args.object, args.action, not args.keep_range)
    raise SystemExit(f"unknown command {c}")


def main(argv=None) -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    args = build_parser().parse_args(argv)
    try:
        res = run(args)
    except (BridgeError, AssetError) as e:
        res = {"ok": False, "error": str(e)}
    _print(res)
    ok = res.get("ok", True) if isinstance(res, dict) else True
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
