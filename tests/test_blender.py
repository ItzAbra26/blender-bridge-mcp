"""Runs the in-Blender test scripts when a Blender executable is available (skipped otherwise)."""
import subprocess
from pathlib import Path

import pytest

from blender_bridge_mcp.addon import find_blender

BLENDER = find_blender()
SCRIPTS = sorted((Path(__file__).parent / "blender").glob("*_e2e.py"))


@pytest.mark.skipif(not BLENDER, reason="Blender not found (set BLENDER_PATH)")
@pytest.mark.parametrize("script", SCRIPTS, ids=lambda p: p.stem)
def test_inside_blender(script):
    r = subprocess.run([BLENDER, "-b", "--factory-startup", "--python-exit-code", "1", "--python", str(script)],
                       capture_output=True, text=True, timeout=600)
    report = "\n".join(line for line in r.stdout.splitlines() if line.startswith(("PASS", "FAIL", "RESULT", "  ")))
    assert r.returncode == 0, report + "\n" + r.stderr[-2000:]
    assert "ALL PASSED" in r.stdout
