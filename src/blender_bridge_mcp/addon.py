"""Locate Blender, package the Blender Bridge add-on and install it."""
from __future__ import annotations

import glob
import os
import platform
import re
import shutil
import subprocess
import tempfile
import tomllib
import zipfile
from pathlib import Path

_HERE = Path(__file__).resolve().parent
ADDON_CANDIDATES = [
    _HERE / "addon" / "blender_bridge",                         # installed wheel
    _HERE.parent.parent / "blender_addon" / "blender_bridge",   # source checkout / uv run
]


def addon_source() -> Path:
    for p in ADDON_CANDIDATES:
        if (p / "blender_manifest.toml").exists():
            return p
    raise FileNotFoundError("Blender Bridge add-on source not found in this installation")


def addon_version() -> str:
    with open(addon_source() / "blender_manifest.toml", "rb") as f:
        return tomllib.load(f)["version"]


def build_zip(out_dir: Path | None = None) -> Path:
    """Build an installable extension zip (manifest at the zip root, as Blender expects)."""
    src = addon_source()
    out_dir = Path(out_dir or tempfile.mkdtemp(prefix="blender_bridge_"))
    out_dir.mkdir(parents=True, exist_ok=True)
    zip_path = out_dir / f"blender_bridge-{addon_version()}.zip"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(src.iterdir()):
            if f.is_file() and f.suffix in (".py", ".toml"):
                z.write(f, f.name)
    return zip_path


def find_blender() -> str | None:
    """Best-effort search for the newest Blender executable."""
    env = os.environ.get("BLENDER_PATH")
    if env and Path(env).exists():
        return env
    on_path = shutil.which("blender")
    if on_path:
        return on_path
    system = platform.system()
    if system == "Windows":
        patterns = [r"C:\Program Files\Blender Foundation\Blender *\blender.exe"]
    elif system == "Darwin":
        patterns = ["/Applications/Blender*.app/Contents/MacOS/Blender"]
    else:
        patterns = ["/opt/blender*/blender", "/snap/bin/blender", os.path.expanduser("~/blender*/blender")]
    found = [p for pat in patterns for p in glob.glob(pat)]

    def version_key(p):
        nums = [int(x) for x in re.findall(r"\d+", p)]
        return nums or [0]

    return max(found, key=version_key) if found else None


def install(blender: str | None = None) -> dict:
    """Install (or update) the add-on into the user's Blender via Blender's own extension CLI."""
    blender = blender or find_blender()
    zip_path = build_zip()
    if not blender:
        return {"ok": False, "zip": str(zip_path),
                "error": "Blender not found. Set BLENDER_PATH, or install the zip manually: "
                         "Edit > Preferences > Get Extensions > Install from Disk."}
    cmd = [blender, "--factory-startup", "--command", "extension", "install-file",
           "-r", "user_default", "-e", str(zip_path)]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    ok = r.returncode == 0
    return {"ok": ok, "blender": blender, "zip": str(zip_path),
            "output": (r.stdout + r.stderr).strip()[-800:],
            **({"next": "Restart Blender if it is open, then press N > Bridge > Connect."} if ok else {})}
