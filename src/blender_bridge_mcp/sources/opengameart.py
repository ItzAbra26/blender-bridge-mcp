"""Kenney and Quaternius packs (CC0), downloaded from their official OpenGameArt.org uploads.

Their own websites do not allow programmatic downloads (Kenney returns "forbidden" to non-browser
clients, Quaternius links to Google Drive), and we do not try to work around that. OpenGameArt
hosts the same packs with direct links. Its robots.txt asks for 10 s between requests: respected,
and the per-author catalog is cached for a week.

Before every download the page is checked: the uploader must be the expected author and the
license must be CC0, otherwise nothing is downloaded.
"""
from __future__ import annotations

import html
import os
import re
import time
import urllib.parse

from .common import AssetError, AssetPlan, RemoteFile, http_get, read_cache, write_cache

SITE = "https://opengameart.org"
AUTHORS = {"kenney": "/users/kenney", "quaternius": "/users/quaternius"}
MODEL_EXTS = (".zip", ".glb", ".gltf", ".fbx", ".obj")
_last_request = [0.0]


def _get(url: str) -> str:
    wait = 10 - (time.time() - _last_request[0])  # OpenGameArt robots.txt: Crawl-delay 10
    if wait > 0:
        time.sleep(wait)
    try:
        return http_get(url).decode("utf-8", "replace")
    finally:
        _last_request[0] = time.time()


def _text(fragment: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>|\s+", " ", fragment)).strip()


def _titles(page: str) -> list[tuple[str, str]]:
    return re.findall(r'art-preview-title"><a href="/content/([^"]+)">(.*?)</a>', page, re.S)


def catalog(author: str, days: int = 7) -> list[dict]:
    """3D packs by the author: their official 'All CC0' collection ∩ OpenGameArt's 3D search."""
    cache_name = f"opengameart_{author}.json"
    cached = read_cache(cache_name, max_age_h=days * 24)
    if cached is not None:
        return cached
    cc0 = {slug: _text(t) for slug, t in _titles(_get(f"{SITE}/content/all-cc0-uploader-{author}"))}
    in_3d: list[str] = []
    for page in range(10):
        q = urllib.parse.urlencode({"keys": author, "field_art_type_tid[]": 10, "sort_by": "count",
                                    "sort_order": "DESC", "items_per_page": 48, "page": page})
        rows = _titles(_get(f"{SITE}/art-search-advanced?{q}"))
        new = [s for s, _ in rows if s not in in_3d]
        if not new:
            break
        in_3d += new
        if len(rows) < 48:
            break
    result = [{"id": s, "name": cc0[s], "rank": i} for i, s in enumerate(in_3d) if s in cc0]
    write_cache(cache_name, result)
    return result


def make_source(author: str):
    """Build a source module-like object for one author (kenney / quaternius)."""

    def search(query: str, limit: int = 10, **_) -> list[dict]:
        words = query.lower().split()
        rows = []
        for p in catalog(author):
            hits = sum(w in (p["id"] + " " + p["name"]).lower() for w in words)
            if words and not hits:
                continue
            rows.append((-hits, p["rank"], p))
        rows.sort(key=lambda r: r[:2])
        return [{"id": p["id"], "name": p["name"], "kind": "pack", "license": "CC0",
                 "page": f"{SITE}/content/{p['id']}"} for _, _, p in rows[:limit]]

    def plan(asset_id: str, file_index: int | None = None, **_) -> AssetPlan:
        url = f"{SITE}/content/{urllib.parse.quote(asset_id)}"
        page = _get(url)
        m = re.search(r'field-name-author-submitter.*?<a href="(/users/[^"]+)"', page, re.S)
        uploader = m.group(1) if m else None
        if uploader != AUTHORS[author]:
            raise AssetError(f"This page was not uploaded by {author} (uploader: {uploader}). Not downloading.")
        licenses = re.findall(r"class='license-name'>([^<]+)<", page)
        if "CC0" not in licenses:
            raise AssetError(f"License is {licenses or 'unknown'}, not CC0. Not downloading.")
        title = re.search(r'property="dc:title"><h2>(.*?)</h2>', page, re.S)
        files = [RemoteFile(urllib.parse.unquote(os.path.basename(u)), u, int(n)) for u, n in re.findall(
            r'<a href="(https://opengameart\.org/sites/default/files/[^"]+)" type="[^"]*length=(\d+)"', page)]
        if not files:
            raise AssetError("The page has no downloadable files")
        if file_index is not None:
            chosen = files[file_index]
        else:  # prefer archives / model formats
            chosen = min(files, key=lambda f: next(
                (i for i, e in enumerate(MODEL_EXTS) if f.path.lower().endswith(e)), 99))
        notes = ["Downloaded from the author's official OpenGameArt.org upload"]
        if author == "kenney":
            notes.append("Optional donation: https://kenney.nl/donate")
        else:
            notes.append("Optional support: https://www.patreon.com/quaternius")
        return AssetPlan(source=author, id=asset_id, name=_text(title.group(1)) if title else asset_id,
                         kind="pack", license="CC0 (public domain)", url=url, files=[chosen],
                         authors=[author.capitalize()], folder_name=asset_id, notes=notes,
                         other_files=[f"[{i}] {f.path}" for i, f in enumerate(files) if f is not chosen])

    return search, plan
