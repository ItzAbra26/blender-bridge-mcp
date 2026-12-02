"""Sketchfab (optional) - downloadable models, each with its own Creative Commons license.

Sketchfab requires every end user to authenticate with *their own* account, so this source is
disabled until the user stores their personal API token (``blender-bridge sketchfab-login`` or the
SKETCHFAB_API_TOKEN environment variable). Searching works without a token; downloading needs it.
License, author attribution and "Models provided by Sketchfab" are always shown.
"""
from __future__ import annotations

import os
import re
import urllib.error
import urllib.parse

from .. import config
from .common import AssetError, AssetPlan, RemoteFile, http_json, read_cache, write_cache

NAME = "sketchfab"
API = "https://api.sketchfab.com/v3"
LICENSE_FILTERS = ("commercial", "cc0", "by", "all")
PROVIDED_BY = "Models provided by Sketchfab (https://sketchfab.com)"


def token() -> str:
    value = os.environ.get("SKETCHFAB_API_TOKEN", "").strip()
    if not value and config.SKETCHFAB_TOKEN_FILE.exists():
        value = config.SKETCHFAB_TOKEN_FILE.read_text(encoding="utf-8").strip()
    if not value:
        raise AssetError("Sketchfab is not set up: the user must run `blender-bridge sketchfab-login` "
                         "in their own terminal (uses their own free Sketchfab account).")
    return value


def has_token() -> bool:
    try:
        token()
        return True
    except AssetError:
        return False


def _api(path: str, auth: bool = False):
    headers = {"Authorization": f"Token {token()}"} if auth else {}
    try:
        return http_json(API + path, headers)
    except urllib.error.HTTPError as e:  # never echo the token, only the status
        hint = {401: "invalid or expired token", 403: "this model cannot be downloaded",
                404: "not found", 429: "rate limited, try again later"}.get(e.code, "")
        raise AssetError(f"Sketchfab answered HTTP {e.code} {hint}".strip()) from None


def license_ok(label: str | None, wanted: str) -> bool:
    label = (label or "").lower()
    if wanted == "all":
        return True
    if wanted == "cc0":
        return "cc0" in label
    if wanted == "by":
        return label == "cc attribution"
    return label.startswith("cc") and "noncommercial" not in label  # commercial use allowed


def _size_cache(new: dict | None = None) -> dict:
    data = read_cache("sketchfab_sizes.json") or {}
    if new:
        data.update(new)
        write_cache("sketchfab_sizes.json", data)
    return data


def search(query: str, limit: int = 10, license: str = "commercial", animated: bool = False,
           max_faces: int | None = None, **_) -> list[dict]:
    # The API's own `license` filter is unreliable (multiple values are ignored), so licenses are
    # filtered client-side over up to 4 pages of results.
    params = [("type", "models"), ("downloadable", "true"), ("q", query), ("count", 24),
              ("sort_by", "-likeCount"), ("archives_flavours", "false")]
    if animated:
        params.append(("animated", "true"))
    if max_faces:
        params.append(("max_face_count", max_faces))
    path = "/search?" + urllib.parse.urlencode(params)
    out, sizes = [], {}
    for _ in range(4):
        d = _api(path)
        for m in d.get("results", []):
            glb = (m.get("archives") or {}).get("glb") or {}
            if glb.get("size"):
                sizes[m["uid"]] = glb["size"]
            label = (m.get("license") or {}).get("label")
            if not license_ok(label, license):
                continue
            out.append({"id": m["uid"], "name": m["name"], "kind": "model", "author": m["user"]["username"],
                        "license": label, "faces": m.get("faceCount"),
                        "animations": m.get("animationCount") or 0,
                        "glb_size": f"{glb['size'] / 1e6:.1f} MB" if glb.get("size") else "?",
                        "likes": m.get("likeCount"), "page": m.get("viewerUrl")})
        nxt = d.get("next")
        if len(out) >= limit or not nxt:
            break
        path = nxt.replace(API, "")
    _size_cache(sizes)
    return out[:limit]


def plan(asset_id: str, **_) -> AssetPlan:
    m = _api(f"/models/{urllib.parse.quote(asset_id)}")
    if not m.get("isDownloadable"):
        raise AssetError("This model is not downloadable")
    size = _size_cache().get(asset_id)
    if not size:
        raise AssetError("Unknown download size: find the model with search_assets first "
                         "(search results include the size)")
    lic = m.get("license") or {}
    author = m["user"].get("displayName") or m["user"]["username"]
    slug = re.sub(r"[^a-z0-9]+", "_", m["name"].lower()).strip("_")[:40] or "model"
    attribution = (f"\"{m['name']}\" by {author} ({m.get('viewerUrl')}), licensed under "
                   f"{lic.get('fullName', lic.get('label'))} ({lic.get('url')})")
    return AssetPlan(source=NAME, id=asset_id, name=m["name"], kind="model",
                     license=lic.get("label", "unknown"), url=m.get("viewerUrl"),
                     files=[RemoteFile(f"{slug}.glb", None, size)], resolution="glb",
                     authors=[author], attribution=attribution, requirements=lic.get("requirements"),
                     commercial_use=license_ok(lic.get("label"), "commercial"),
                     folder_name=f"{slug}_{asset_id[:8]}", notes=[PROVIDED_BY])


def signed_url(asset_id: str) -> str:
    """Temporary GLB URL for the authenticated user (requested only at download time)."""
    d = _api(f"/models/{urllib.parse.quote(asset_id)}/download", auth=True)
    glb = d.get("glb") or {}
    if not glb.get("url"):
        raise AssetError(f"Sketchfab offers no GLB for this model (available: {', '.join(d) or 'none'})")
    return glb["url"]
