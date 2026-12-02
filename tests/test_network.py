"""Smoke tests against the real (free) APIs. Run with: pytest -m network"""
import pytest

from blender_bridge_mcp import ops

pytestmark = pytest.mark.network


def test_polyhaven_live():
    res = ops.search("polyhaven", "wood table", kind="model", limit=3)
    assert res and all(r["license"] == "CC0" for r in res)
    info = ops.asset_info("polyhaven", res[0]["id"])
    assert info["total_size"] and info["download_from"] == "dl.polyhaven.org"


def test_ambientcg_live():
    res = ops.search("ambientcg", "wood floor", kind="texture", limit=3)
    assert res
    info = ops.asset_info("ambientcg", res[0]["id"])
    assert info["files"][0].endswith(")")


def test_sketchfab_search_live():
    res = ops.search("sketchfab", "chair", limit=3)
    assert res and all("NonCommercial" not in (r["license"] or "") for r in res)
