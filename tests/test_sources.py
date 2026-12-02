"""Source logic with canned API responses (no network)."""
import pytest

from blender_bridge_mcp import ops
from blender_bridge_mcp.sources import opengameart, polyhaven, sketchfab
from blender_bridge_mcp.sources.common import AssetError, AssetPlan, RemoteFile

OGA_PAGE = """
<div class="field-name-title"><div property="dc:title"><h2>Nature Kit</h2></div></div>
<div class="field field-name-author-submitter"><span class='username'><a href="{user}">x</a></span></div>
<div class='license-name'>{lic}</div>
<a href="https://opengameart.org/sites/default/files/Nature%20Kit.zip" type="application/zip; length=10500000">z</a>
<a href="https://opengameart.org/sites/default/files/preview.png" type="image/png; length=1000">p</a>
"""


def test_polyhaven_search_ranks_by_matches(monkeypatch):
    fake = {"oak_tree": {"name": "Oak Tree", "tags": ["tree"], "categories": ["nature"], "download_count": 5},
            "table": {"name": "Wood Table", "tags": ["wood"], "categories": ["furniture"], "download_count": 99}}
    monkeypatch.setattr(polyhaven, "cached_json", lambda *a, **k: fake)
    res = polyhaven.search("oak tree", kind="model")
    assert [r["id"] for r in res] == ["oak_tree"]


def test_polyhaven_plan_texture_maps(monkeypatch):
    def fake_json(url):
        if "/info/" in url:
            return {"type": 1, "name": "Rosewood", "authors": {"Rob": "All"}, "dimensions": [2430, 2430]}
        def mk(n):
            return {"1k": {"jpg": {"url": f"https://dl.polyhaven.org/{n}_1k.jpg", "size": 1000, "md5": "m"}}}
        return {"Diffuse": mk("diff"), "nor_gl": mk("nor_gl"), "Rough": mk("rough"), "AO": mk("ao")}
    monkeypatch.setattr(polyhaven, "http_json", fake_json)
    p = polyhaven.plan("rosewood")
    assert p.kind == "texture" and p.dimensions_m == [2.43, 2.43]
    assert [f.path for f in p.files] == ["diff_1k.jpg", "nor_gl_1k.jpg", "rough_1k.jpg"]  # AO skipped
    assert "Powered by Poly Haven" in p.notes


def test_polyhaven_bad_resolution(monkeypatch):
    monkeypatch.setattr(polyhaven, "http_json", lambda url: {"type": 0, "name": "Sky"} if "/info/" in url
                        else {"hdri": {"1k": {"hdr": {"url": "u", "size": 1}}}})
    with pytest.raises(AssetError, match="Resolution 8k not available"):
        polyhaven.plan("sky", resolution="8k")


@pytest.mark.parametrize("user,lic,error", [
    ("/users/kenney", "CC0", None),
    ("/users/someone", "CC0", "not uploaded by kenney"),
    ("/users/kenney", "CC-BY 3.0", "not CC0"),
])
def test_opengameart_checks_author_and_license(monkeypatch, user, lic, error):
    monkeypatch.setattr(opengameart, "_get", lambda url: OGA_PAGE.format(user=user, lic=lic))
    _, plan = opengameart.make_source("kenney")
    if error:
        with pytest.raises(AssetError, match=error):
            plan("nature-kit")
    else:
        p = plan("nature-kit")
        assert p.name == "Nature Kit" and p.kind == "pack"
        assert p.files[0].path == "Nature Kit.zip" and p.files[0].size == 10_500_000
        assert p.other_files == ["[1] preview.png"]


@pytest.mark.parametrize("label,wanted,ok", [
    ("CC0 Public Domain", "commercial", True), ("CC Attribution", "commercial", True),
    ("CC Attribution-NonCommercial", "commercial", False), ("CC Attribution", "cc0", False),
    ("CC Attribution", "by", True), ("Editorial", "commercial", False), ("anything", "all", True),
])
def test_sketchfab_license_filter(label, wanted, ok):
    assert sketchfab.license_ok(label, wanted) is ok


def test_sketchfab_disabled_without_token():
    assert sketchfab.has_token() is False
    with pytest.raises(AssetError, match="sketchfab-login"):
        sketchfab.token()


def test_download_requires_confirmation(monkeypatch):
    plan = AssetPlan(source="polyhaven", id="sky", name="Sky", kind="hdri", license="CC0", url="u",
                     files=[RemoteFile("sky.hdr", "https://dl.polyhaven.org/sky.hdr", 1_400_000)], resolution="1k")
    monkeypatch.setitem(ops.sources.SOURCES["polyhaven"], "plan", lambda *a, **k: plan)
    res = ops.download("polyhaven", "sky")
    assert res["ok"] is False and "user_confirmed" in res["error"]
    assert res["total_size"] == "1.4 MB" and res["download_from"] == "dl.polyhaven.org"
