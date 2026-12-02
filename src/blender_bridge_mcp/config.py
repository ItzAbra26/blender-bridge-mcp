"""Paths and settings. Everything can be overridden with environment variables."""
import os
from pathlib import Path

from . import __version__

#: Private per-user folder: live-bridge connection file, Sketchfab token, screenshots.
HOME = Path(os.environ.get("BLENDER_BRIDGE_HOME") or Path.home() / ".blender_bridge")
CONNECTION_FILE = HOME / "connection.json"
SCREENSHOT_DIR = HOME / "screenshots"
SKETCHFAB_TOKEN_FILE = HOME / "sketchfab_token"

#: Downloaded assets live here (one folder per asset, each with an asset.json).
ASSETS_DIR = Path(os.environ.get("BLENDER_BRIDGE_ASSETS") or Path.home() / "BlenderBridge" / "assets")
CACHE_DIR = ASSETS_DIR / ".cache"

REPO_URL = "https://github.com/ItzAbra26/blender-bridge-mcp"
USER_AGENT = f"blender-bridge-mcp/{__version__} (+{REPO_URL})"

BLENDER_SIDE_DIR = Path(__file__).parent / "blender_side"
