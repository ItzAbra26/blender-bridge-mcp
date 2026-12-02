"""Shared pieces for asset sources: HTTP, caching and the download plan data model."""
from __future__ import annotations

import hashlib
import json
import os
import time
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .. import config


class AssetError(RuntimeError):
    """Something about an asset or source that the user/assistant should know."""


@dataclass
class RemoteFile:
    path: str            # relative path inside the asset folder
    url: str | None      # None = resolved at download time (e.g. Sketchfab signed URLs)
    size: int            # bytes
    md5: str | None = None


@dataclass
class AssetPlan:
    """Everything needed to ask the user for permission and then download an asset."""
    source: str
    id: str
    name: str
    kind: str                    # hdri | texture | model | pack
    license: str
    url: str                     # human page of the asset
    files: list[RemoteFile]
    resolution: str = ""
    authors: list[str] = field(default_factory=list)
    attribution: str | None = None
    requirements: str | None = None
    commercial_use: bool = True
    dimensions_m: list[float] | None = None
    folder_name: str | None = None
    notes: list[str] = field(default_factory=list)
    other_files: list[str] = field(default_factory=list)

    @property
    def total_size(self) -> int:
        return sum(f.size for f in self.files)

    def summary(self) -> dict:
        """What the assistant shows the user before asking to download."""
        hosts = sorted({urllib.parse.urlparse(f.url).netloc for f in self.files if f.url})
        d = {"source": self.source, "id": self.id, "name": self.name, "kind": self.kind,
             "license": self.license, "commercial_use": self.commercial_use, "page": self.url,
             "download_from": ", ".join(hosts) or self.source, "file_count": len(self.files),
             "total_size": human_size(self.total_size),
             "files": [f"{f.path} ({human_size(f.size)})" for f in self.files]}
        for key in ("resolution", "authors", "attribution", "requirements", "dimensions_m",
                    "notes", "other_files"):
            value = getattr(self, key)
            if value:
                d[key] = value
        return d

    def metadata(self) -> dict:
        d = asdict(self)
        d.pop("files")
        d.pop("other_files")
        return d


def human_size(n: int) -> str:
    return f"{n / 1e6:.1f} MB" if n >= 100_000 else f"{n / 1e3:.0f} KB"


def http_get(url: str, headers: dict | None = None, timeout: float = 60) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": config.USER_AGENT, **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def http_json(url: str, headers: dict | None = None):
    return json.loads(http_get(url, headers).decode("utf-8"))


def cached_json(name: str, url: str, hours: float = 24):
    """GET a JSON document, cached on disk (keeps load on the free APIs low)."""
    path = config.CACHE_DIR / name
    if path.exists() and time.time() - path.stat().st_mtime < hours * 3600:
        return json.loads(path.read_text(encoding="utf-8"))
    data = http_json(url)
    write_cache(name, data)
    return data


def read_cache(name: str, max_age_h: float | None = None):
    path = config.CACHE_DIR / name
    if not path.exists() or (max_age_h and time.time() - path.stat().st_mtime > max_age_h * 3600):
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def write_cache(name: str, data) -> None:
    config.CACHE_DIR.mkdir(parents=True, exist_ok=True)
    (config.CACHE_DIR / name).write_text(json.dumps(data), encoding="utf-8")


def download(url: str, dest: Path, md5: str | None = None, headers: dict | None = None) -> None:
    """Stream ``url`` to ``dest`` and verify the MD5 when the source publishes one."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": config.USER_AGENT, **(headers or {})})
    h = hashlib.md5()
    tmp = dest.with_name(dest.name + ".part")
    with urllib.request.urlopen(req, timeout=120) as r, open(tmp, "wb") as f:
        while chunk := r.read(1 << 20):
            h.update(chunk)
            f.write(chunk)
    if md5 and h.hexdigest() != md5:
        tmp.unlink()
        raise AssetError(f"Corrupted download (MD5 mismatch): {url}")
    os.replace(tmp, dest)
