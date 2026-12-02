"""ambientCG - CC0 PBR materials and HDRIs. https://ambientcg.com"""
from __future__ import annotations

import urllib.parse

from .common import AssetError, AssetPlan, RemoteFile, http_json

NAME = "ambientcg"
KINDS = {"hdri": "HDRI", "texture": "Material"}
API = "https://ambientcg.com/api/v2/full_json"


def search(query: str, kind: str | None = None, limit: int = 10, **_) -> list[dict]:
    kinds = [kind] if kind else list(KINDS)
    out = []
    for k in kinds:
        if k not in KINDS:
            raise AssetError("ambientCG only has 'hdri' and 'texture' assets")
        q = urllib.parse.urlencode({"type": KINDS[k], "q": query, "limit": limit, "sort": "Popular",
                                    "include": "tagData,displayData"})
        for a in http_json(f"{API}?{q}").get("foundAssets", []):
            out.append({"id": a["assetId"], "name": a.get("displayName"), "kind": k,
                        "tags": a.get("tags", [])[:8], "license": "CC0",
                        "page": f"https://ambientcg.com/view?id={a['assetId']}"})
    return out[:limit]


def plan(asset_id: str, resolution: str = "1k", **_) -> AssetPlan:
    q = urllib.parse.urlencode({"id": asset_id, "include": "downloadData,displayData"})
    found = http_json(f"{API}?{q}").get("foundAssets") or []
    if not found:
        raise AssetError(f"Not found on ambientCG: {asset_id}")
    a = found[0]
    kind = {"HDRI": "hdri", "Material": "texture"}.get(a.get("dataType"))
    if not kind:
        raise AssetError(f"Unsupported ambientCG asset type: {a.get('dataType')}")
    attribute = resolution.upper() + ("-JPG" if kind == "texture" else "")
    downloads = a["downloadFolders"]["default"]["downloadFiletypeCategories"]["zip"]["downloads"]
    chosen = next((d for d in downloads if d["attribute"] == attribute), None)
    if not chosen:
        raise AssetError(f"{attribute} not available. Options: {', '.join(d['attribute'] for d in downloads)}")
    return AssetPlan(source=NAME, id=asset_id, name=a.get("displayName", asset_id), kind=kind,
                     license="CC0 (public domain)", url=f"https://ambientcg.com/view?id={asset_id}",
                     files=[RemoteFile(chosen["fileName"], chosen["fullDownloadPath"], chosen["size"])],
                     resolution=resolution)
