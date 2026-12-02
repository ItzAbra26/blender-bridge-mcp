"""Safe extraction and local library behaviour (no network, no Blender)."""
import json
import zipfile

import pytest

from blender_bridge_mcp import config, library
from blender_bridge_mcp.sources.common import AssetError, AssetPlan, RemoteFile


def _zip(path, files):
    with zipfile.ZipFile(path, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return path


def test_extract_keeps_only_models_and_images(tmp_path):
    archive = _zip(tmp_path / "pack.zip", {
        "Models/GLTF format/chair.glb": b"glb",
        "Models/Textures/colormap.png": b"png",
        "Models/chair.blend": b"may contain scripts",
        "install.bat": b"echo bad",
        "__MACOSX/Models/._chair.glb": b"junk",
        "License.txt": b"CC0",
    })
    dest = tmp_path / "out"
    written = library.extract_zip(archive, dest)
    assert sorted(written) == ["Models/GLTF format/chair.glb", "Models/Textures/colormap.png"]
    assert not list(dest.rglob("*.blend")) and not list(dest.rglob("*.bat"))


def test_extract_blocks_path_traversal(tmp_path):
    archive = _zip(tmp_path / "evil.zip", {"../../escaped.png": b"png"})
    dest = tmp_path / "out"
    dest.mkdir()
    with pytest.raises(AssetError, match="Suspicious path"):
        library.extract_zip(archive, dest)
    assert not (tmp_path.parent / "escaped.png").exists()


def test_extract_flatten(tmp_path):
    archive = _zip(tmp_path / "m.zip", {"deep/folder/Wood_Color.jpg": b"jpg"})
    assert library.extract_zip(archive, tmp_path / "o", flatten=True) == ["Wood_Color.jpg"]


def test_safe_path_rejects_unknown_types(tmp_path):
    with pytest.raises(AssetError, match="not allowed"):
        library.safe_path(tmp_path, "script.py")


def test_pack_models_prefers_best_format(tmp_path):
    for rel in ["FBX/Cow.fbx", "OBJ/Cow.obj", "GLB/Tree_Oak.glb", "OBJ/Tree_Pine.obj", "Textures/x.png"]:
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"x")
    res = library.pack_models(tmp_path)
    assert res["total_models"] == 3
    assert {"name": "Cow", "file": "FBX/Cow.fbx"} in res["models"]
    assert [m["name"] for m in library.pack_models(tmp_path, "tree")["models"]] == ["Tree_Oak", "Tree_Pine"]


def test_asset_folder_and_resolve(tmp_path):
    plan = AssetPlan(source="polyhaven", id="oak", name="Oak", kind="model", license="CC0",
                     url="u", files=[RemoteFile("a.glb", "http://x/a.glb", 10)], resolution="1k")
    folder = library.asset_folder(plan)
    assert folder == config.ASSETS_DIR / "polyhaven" / "oak_1k"
    folder.mkdir(parents=True)
    (folder / "asset.json").write_text(json.dumps({"kind": "model"}))
    assert library.resolve_folder("oak_1k") == folder.resolve()
    with pytest.raises(AssetError):
        library.resolve_folder("does_not_exist")
