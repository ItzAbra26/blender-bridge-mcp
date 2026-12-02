"""Poly Haven - CC0 HDRIs, textures and models. https://polyhaven.com (Powered by Poly Haven)."""
from __future__ import annotations

import os
import urllib.parse

from .common import AssetError, AssetPlan, RemoteFile, cached_json, http_json

NAME = "polyhaven"
KINDS = {"hdri": "hdris", "texture": "textures", "model": "models"}
API = "https://api.polyhaven.com"
# Texture maps needed for a Principled BSDF (the rest of the set is skipped to save space)
TEXTURE_MAPS = ("Diffuse", "nor_gl", "Rough", "Metal")


def search(query: str, kind: str | None = None, limit: int = 10, **_) -> list[dict]:
    kinds = [kind] if kind else list(KINDS)
    words = query.lower().split()
    found = []
    for k in kinds:
        if k not in KINDS:
            raise AssetError(f"Poly Haven has no '{k}' assets (use hdri, texture or model)")
        assets = cached_json(f"polyhaven_{KINDS[k]}.json", f"{API}/assets?t={KINDS[k]}")
        for asset_id, a in assets.items():
            haystack = " ".join([asset_id, a.get("name", ""), a.get("category") or "",
                                 " ".join(a.get("tags", [])), " ".join(a.get("categories", []))]).lower()
            hits = sum(w in haystack for w in words)
            if words and not hits:
                continue
            found.append((hits, a.get("download_count", 0), k, asset_id, a))
    found.sort(key=lambda x: (-x[0], -x[1]))
    out = []
    for _hits, downloads, k, asset_id, a in found[:limit]:
        d = {"id": asset_id, "name": a.get("name"), "kind": k, "categories": a.get("categories", [])[:5],
             "downloads": downloads, "page": f"https://polyhaven.com/a/{asset_id}", "license": "CC0"}
        if a.get("polycount"):
            d["polycount"] = a["polycount"]
        out.append(d)
    return out


def plan(asset_id: str, resolution: str = "1k", **_) -> AssetPlan:
    q = urllib.parse.quote(asset_id)
    info = http_json(f"{API}/info/{q}")
    if "type" not in info:
        raise AssetError(f"Not found on Poly Haven: {asset_id}")
    kind = {0: "hdri", 1: "texture", 2: "model"}[info["type"]]
    files = http_json(f"{API}/files/{q}")

    def at_res(d):
        if resolution not in d:
            raise AssetError(f"Resolution {resolution} not available. Options: {', '.join(sorted(d))}")
        return d[resolution]

    remote = []
    if kind == "hdri":
        f = at_res(files["hdri"])["hdr"]
        remote.append(RemoteFile(os.path.basename(f["url"]), f["url"], f["size"], f.get("md5")))
    elif kind == "texture":
        for key in TEXTURE_MAPS:
            if key in files:
                f = at_res(files[key])["jpg"]
                remote.append(RemoteFile(os.path.basename(f["url"]), f["url"], f["size"], f.get("md5")))
    else:
        g = at_res(files["gltf"])["gltf"]
        remote.append(RemoteFile(os.path.basename(g["url"]), g["url"], g["size"], g.get("md5")))
        for rel, f in g.get("include", {}).items():
            remote.append(RemoteFile(rel, f["url"], f["size"], f.get("md5")))
    dims = [round(x / 1000, 3) for x in info.get("dimensions", [])] or None
    return AssetPlan(source=NAME, id=asset_id, name=info.get("name", asset_id), kind=kind,
                     license="CC0 (public domain)", url=f"https://polyhaven.com/a/{asset_id}",
                     files=remote, resolution=resolution, authors=list(info.get("authors", {})),
                     dimensions_m=dims, notes=["Powered by Poly Haven"])
