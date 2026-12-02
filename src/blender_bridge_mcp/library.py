"""Local asset library: download plans, safe extraction, listing and pack browsing."""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import time
import zipfile
from pathlib import Path

from . import config
from .sources import sketchfab
from .sources.common import AssetError, AssetPlan, download, human_size

MODEL_EXTS = (".glb", ".gltf", ".fbx", ".obj")  # preference order
# Only images and models are ever written to disk. Never .blend (may contain scripts) or executables.
ALLOWED_EXTS = {".jpg", ".jpeg", ".png", ".tga", ".bmp", ".exr", ".hdr", ".bin", ".mtl", *MODEL_EXTS}
MAX_EXTRACTED = 2 * 1024 ** 3   # zip-bomb guard
MAX_FILES = 20_000


def asset_folder(plan: AssetPlan) -> Path:
    name = plan.folder_name or (plan.id if plan.kind == "pack" else f"{plan.id}_{plan.resolution}")
    return config.ASSETS_DIR / plan.source / name


def safe_path(base: Path, relative: str) -> Path:
    """Resolve ``relative`` inside ``base``; refuse path traversal and unexpected file types."""
    base = base.resolve()
    dest = (base / relative).resolve()
    if os.path.commonpath([base, dest]) != str(base):
        raise AssetError(f"Suspicious path in asset: {relative}")
    if dest.suffix.lower() not in ALLOWED_EXTS:
        raise AssetError(f"File type not allowed: {relative}")
    return dest


def extract_zip(zip_path: Path, dest: Path, flatten: bool = False) -> list[str]:
    """Extract only images and models, never outside ``dest``, with size/count limits."""
    written, total = [], 0
    with zipfile.ZipFile(zip_path) as z:
        infos = [i for i in z.infolist() if not i.is_dir()]
        if len(infos) > MAX_FILES:
            raise AssetError(f"Archive has too many files ({len(infos)})")
        for info in infos:
            name = info.filename
            if "__MACOSX" in name or os.path.splitext(name)[1].lower() not in ALLOWED_EXTS:
                continue  # .blend, .txt, .mtlx, executables... are skipped
            total += info.file_size
            if total > MAX_EXTRACTED:
                raise AssetError("Archive expands to more than 2 GB; not extracting")
            rel = os.path.basename(name) if flatten else name
            out = safe_path(dest, rel)
            out.parent.mkdir(parents=True, exist_ok=True)
            with z.open(info) as src, open(out, "wb") as dst:
                shutil.copyfileobj(src, dst)
            written.append(rel.replace("\\", "/"))
    return written


def download_plan(plan: AssetPlan) -> tuple[Path, bool]:
    """Download (or reuse) an asset. Returns (folder, already_present)."""
    dest = asset_folder(plan)
    if (dest / "asset.json").exists():
        return dest, True
    config.ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="dl_", dir=config.ASSETS_DIR))
    zips = Path(tempfile.mkdtemp(prefix="zip_", dir=config.ASSETS_DIR))
    try:
        written: list[str] = []
        for f in plan.files:
            url = f.url or (sketchfab.signed_url(plan.id) if plan.source == "sketchfab" else None)
            if not url:
                raise AssetError(f"No download URL for {f.path}")
            if f.path.lower().endswith(".zip"):
                archive = zips / "archive.zip"
                download(url, archive, f.md5)
                written += extract_zip(archive, work, flatten=(plan.source == "ambientcg"))
                archive.unlink()
            else:
                download(url, safe_path(work, f.path), f.md5)
                written.append(f.path)
        if not written:
            raise AssetError("The download contained no usable images or models")
        meta = plan.metadata()
        meta.update(downloaded=time.strftime("%Y-%m-%d %H:%M"), file_count=len(written))
        if plan.kind != "pack":
            meta["files"] = written
        (work / "asset.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists():
            shutil.rmtree(dest)
        os.replace(work, dest)
    finally:
        for d in (work, zips):
            if d.exists():
                shutil.rmtree(d, ignore_errors=True)
    return dest, False


def list_downloaded() -> list[dict]:
    out = []
    if not config.ASSETS_DIR.exists():
        return out
    for meta_path in sorted(config.ASSETS_DIR.glob("*/*/asset.json")):
        m = json.loads(meta_path.read_text(encoding="utf-8"))
        folder = meta_path.parent
        size = sum(p.stat().st_size for p in folder.rglob("*") if p.is_file())
        d = {"folder": str(folder), "source": m["source"], "name": m["name"], "kind": m["kind"],
             "license": m["license"], "size": human_size(size)}
        if m.get("attribution"):
            d["attribution"] = m["attribution"]
        out.append(d)
    return out


def pack_models(folder: str | Path, filter_text: str = "", limit: int = 60) -> dict:
    """Models inside a pack, one per name, in the preferred format (glb > gltf > fbx > obj)."""
    folder = Path(folder)
    best: dict[str, tuple[int, str, str]] = {}
    for p in folder.rglob("*"):
        ext = p.suffix.lower()
        if ext not in MODEL_EXTS:
            continue
        key = p.stem.lower()
        prio = MODEL_EXTS.index(ext)
        if key not in best or prio < best[key][0]:
            best[key] = (prio, p.stem, p.relative_to(folder).as_posix())
    words = filter_text.lower().split()
    hits = sorted((v for k, v in best.items() if all(w in k for w in words)), key=lambda v: v[1].lower())
    return {"total_models": len(best), "matching": len(hits),
            "models": [{"name": n, "file": f} for _, n, f in hits[:limit]]}


def resolve_folder(folder_or_id: str) -> Path:
    """Accept an absolute folder, a path relative to the library, or a bare asset folder name."""
    p = Path(folder_or_id)
    candidates = [p, config.ASSETS_DIR / folder_or_id]
    candidates += list(config.ASSETS_DIR.glob(f"*/{folder_or_id}"))
    for c in candidates:
        if (c / "asset.json").exists():
            return c.resolve()
    raise AssetError(f"No downloaded asset at '{folder_or_id}'. Use list_downloaded_assets.")
