"""Isolate every test run: private home + asset library in a temp folder (set before imports)."""
import os
import tempfile

_ROOT = tempfile.mkdtemp(prefix="blender_bridge_tests_")
os.environ["BLENDER_BRIDGE_HOME"] = os.path.join(_ROOT, "home")
os.environ["BLENDER_BRIDGE_ASSETS"] = os.path.join(_ROOT, "assets")
os.environ.pop("SKETCHFAB_API_TOKEN", None)
