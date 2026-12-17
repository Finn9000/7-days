"""The art manifest: the one place that knows which image ids exist and where they are.

tools/prepare_assets.py writes Mira_figma/public/assets/7-days/manifest.json from the supplied
artwork. Python reads it here to validate every image it sends to the frontend, so a mapping can
never point at a file that is not there, and the frontend never builds an asset path itself.
"""
import json
from functools import lru_cache
from pathlib import Path

MANIFEST_PATH = Path(__file__).resolve().parent.parent / "Mira_figma" / "public" / "assets" / "7-days" / "manifest.json"
FALLBACK_EXPRESSION = "expression.neutral"


@lru_cache(maxsize=1)
def manifest():
    try:
        return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        # A missing or broken manifest must not stop the game: it runs without images.
        return {"version": 0, "assets": {}}


def entry(asset_id):
    """The manifest entry for a usable asset, or None."""
    e = manifest()["assets"].get(asset_id)
    return e if e and e.get("usable", True) else None


def exists(asset_id):
    return entry(asset_id) is not None


def ids(category):
    return sorted(k for k, e in manifest()["assets"].items() if e["category"] == category and e.get("usable", True))


def url(asset_id):
    e = entry(asset_id)
    return e["src"] if e else None


def image(asset_id, fallback=FALLBACK_EXPRESSION):
    """What the frontend needs to draw one image: id, url, layout and size. None if unknown.

    `fallback` names the asset to show if this one fails to load in the browser.
    """
    e = entry(asset_id)
    if not e:
        return None
    out = {"id": asset_id, "url": e["src"], "layout": e["layout"], "scale": e["scale"],
           "width": e["width"], "height": e["height"]}
    fb = url(fallback) if fallback and fallback != asset_id else None
    if fb:
        out["fallback"] = fb
    return out
