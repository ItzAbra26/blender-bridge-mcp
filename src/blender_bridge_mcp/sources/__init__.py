"""Asset sources. Every source exposes ``search(query, ...)`` and ``plan(asset_id, ...)``."""
from __future__ import annotations

from . import ambientcg, opengameart, polyhaven, sketchfab
from .common import AssetError, AssetPlan

_kenney_search, _kenney_plan = opengameart.make_source("kenney")
_quaternius_search, _quaternius_plan = opengameart.make_source("quaternius")

SOURCES = {
    "polyhaven": {"search": polyhaven.search, "plan": polyhaven.plan, "kinds": ["hdri", "texture", "model"],
                  "account": False, "about": "Realistic HDRIs, PBR textures and models (CC0). Powered by Poly Haven."},
    "ambientcg": {"search": ambientcg.search, "plan": ambientcg.plan, "kinds": ["hdri", "texture"],
                  "account": False, "about": "PBR materials and HDRIs (CC0)."},
    "kenney": {"search": _kenney_search, "plan": _kenney_plan, "kinds": ["pack"], "account": False,
               "about": "Clean low-poly packs: nature, city, furniture, vehicles, characters (CC0)."},
    "quaternius": {"search": _quaternius_search, "plan": _quaternius_plan, "kinds": ["pack"], "account": False,
                   "about": "Low-poly packs incl. rigged + animated characters and animals (CC0)."},
    "sketchfab": {"search": sketchfab.search, "plan": sketchfab.plan, "kinds": ["model"], "account": True,
                  "about": "Huge model library, per-model CC licenses. Optional: needs the user's own token."},
}


def get(source: str) -> dict:
    if source not in SOURCES:
        raise AssetError(f"Unknown source '{source}'. Available: {', '.join(SOURCES)}")
    return SOURCES[source]


__all__ = ["SOURCES", "AssetError", "AssetPlan", "get"]
