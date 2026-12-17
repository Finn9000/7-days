"""Copy the supplied 7 Days artwork into the frontend and write the asset manifest.

    python tools/prepare_assets.py           copy new or changed files, then write the manifest
    python tools/prepare_assets.py --check   only verify; exit 1 if anything is missing or wrong

The originals in artsource_prototype/ are only ever read. Copies get lowercase snake_case
names under Mira_figma/public/assets/7-days/. Three expression sprites are written as repaired
copies instead (tools/clean_sprites.py: alpha only, colours untouched); the manifest records the
original's hash and the copy's hash for each. The PNGs are served as they are: a WebP trial
(recorded in tools/asset_audit.json) either lost colour detail (lossy) or saved too little
(lossless, 20%) to be worth a second copy.

The manifest (manifest.json next to the assets) is the single source of truth for asset ids,
paths and layout. Python reads it to validate every image it sends; the frontend only draws
the URLs the backend gives it.
"""
import hashlib
import json
import shutil
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import clean_sprites  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "artsource_prototype"
PUBLIC = ROOT / "Mira_figma" / "public"
DEST = PUBLIC / "assets" / "7-days"
MANIFEST = DEST / "manifest.json"
AUDIT = ROOT / "tools" / "asset_audit.json"
URL_BASE = "/assets/7-days"

EXPRESSIONS = [
    "angry", "annoyed", "blushing_deeply", "cold", "crying", "curious", "disappointed", "disgusted", "grieving",
    "happy", "longing", "loving", "nervous", "neutral", "obsessive", "playful", "possessive", "pouting",
    "realizing", "sad", "scared", "shocked", "shy", "smiling_sadistically", "suspicious", "threatening_01",
    "threatening_02", "threatening_03", "unhinged",
]
# activity file -> (layout, height relative to a standing full-body sprite)
ACTIVITIES = {
    "block_door": ("standing", 1.0), "cooking": ("standing", 1.0), "feeding": ("standing", 1.0),
    "gardening_1": ("crouching", 0.74), "gardening_2": ("standing", 1.0), "grab_hand": ("standing", 1.0),
    "hug": ("standing", 1.0), "leaning": ("standing", 1.0), "looking_out": ("standing", 1.0),
    "open_gate_ending": ("standing", 1.0), "prepare_cook": ("standing", 1.0), "reaching_out": ("standing", 1.0),
    "reading": ("seated", 0.8), "showering": ("standing", 1.0), "showering_done": ("standing", 1.0),
    "sitting_dining": ("seated", 0.8), "sleeping": ("lying", 0.62), "standing_behind": ("standing", 1.0),
    "standing_front_gate": ("standing", 1.0), "standing_garden": ("standing", 1.0), "takehand": ("standing", 1.0),
    "tea": ("seated", 0.8), "tea_sipping": ("seated", 0.8), "waiting_hallway": ("standing", 1.0),
}
# source file name -> logical id (backend room ids and the place Mira gardens)
BACKGROUNDS = {
    "basement.png": "basement", "bedroom.png": "bedroom", "front_gate.png": "front_gate", "garden.png": "garden",
    "Hallway.png": "hallway", "Kitchen.png": "kitchen", "Living_room.png": "living_room",
    "Storage_room.png": "storage_room",
}
# ending file -> (logical id, layout)
ENDINGS = {
    "devotion_ending.png": ("devotion", "fullframe"), "ending_escape.png": ("escape", "fullframe"),
    "ending_failure_judgment.png": ("failure_judgment", "fullframe"),
    "ending_failure_obsession.png": ("failure_obsession", "fullframe"),
    "ending_failure_trust.png": ("failure_trust", "fullframe"), "mercy_ending.png": ("mercy", "fullframe"),
    "about_to_chain.png": ("about_to_chain", "standing"), "about_to_kill.png": ("about_to_kill", "standing"),
    "kill_lunge.png": ("kill_lunge", "closeup"),
}


# Problems found by inspection that the game works around; they need an artist's touch-up.
KNOWN_ISSUES = {
    "activities/cooking.png": "No real transparency: a grey checkerboard is painted into the image. "
                              "The game shows prepare_cook.png for cooking instead.",
}
# Repaired copies (tools/clean_sprites.py): alpha restored in keyed-out dress shadows, colours untouched.
CLEANED_NOTES = {
    "expressions/mira_playful.png": "Repaired copy: keyed-out dress shadows restored. A few openings under the "
                                    "skirt and at the waist stay transparent: their stored colour is black, so "
                                    "they cannot be told apart from the old background. An artist touch-up would finish them.",
    "expressions/mira_shocked.png": "Repaired copy: keyed-out dress shadows restored.",
    "expressions/mira_disappointed.png": "Repaired copy: keyed-out dress shadows restored. A few hairline gaps "
                                         "at the hem remain.",
}

GAP_NOTE = ("Repaired copy: leftover white/grey studio background between the boots made transparent "
            "(alpha only, colours untouched).")


def plan():
    """Every asset: (id, category, source path, destination path relative to DEST, layout, scale)."""
    out = []
    for name in EXPRESSIONS:
        out.append((f"expression.{name}", "expression", SRC / f"mira_{name}.png", f"expressions/mira_{name}.png",
                    "standing", 1.0))
    for name, (layout, scale) in ACTIVITIES.items():
        out.append((f"activity.{name}", "activity", SRC / "activities" / f"{name}.png", f"activities/{name}.png",
                    layout, scale))
    for fname, room in BACKGROUNDS.items():
        out.append((f"background.{room}", "background", SRC / "backgrounds" / fname, f"backgrounds/{room}.png",
                    "fullframe", 1.0))
    for fname, (eid, layout) in ENDINGS.items():
        kind = "ending" if layout == "fullframe" else "ending_scene"
        out.append((f"{kind}.{eid}", kind, SRC / "Ending-illustrations" / fname, f"endings/{fname.lower()}",
                    layout, 1.0))
    return out


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def png_info(path):
    """(width, height, has_alpha_channel) from the PNG header; raises ValueError if it is not a PNG."""
    with open(path, "rb") as f:
        head = f.read(33)
    if head[:8] != b"\x89PNG\r\n\x1a\n" or head[12:16] != b"IHDR":
        raise ValueError(f"{path} is not a PNG")
    w, h = struct.unpack(">II", head[16:24])
    color_type = head[25]
    return w, h, color_type in (4, 6)


def load_audit():
    if AUDIT.exists():
        return json.loads(AUDIT.read_text(encoding="utf-8")).get("files", {})
    return {}


def load_manifest():
    if MANIFEST.exists():
        return json.loads(MANIFEST.read_text(encoding="utf-8")).get("assets", {})
    return {}


def build(check_only=False):
    audit = load_audit()
    previous = {e.get("src"): e for e in load_manifest().values()}
    problems, copied, assets = [], [], {}
    for aid, cat, src, rel, layout, scale in plan():
        dest = DEST / rel
        if not src.is_file():
            problems.append(f"missing source: {src.relative_to(ROOT)}")
            continue
        cleaned = None
        if rel in clean_sprites.TARGETS:
            # A repaired derivative: rebuild it only when the original changed or the copy was altered.
            old = (previous.get(f"{URL_BASE}/{rel}") or {}).get("cleaned") or {}
            fresh = dest.is_file() and old.get("source_sha256") == sha(src) and old.get("sha256") == sha(dest)
            if not fresh:
                if check_only:
                    problems.append(f"repaired copy out of date: {rel}")
                else:
                    counts = clean_sprites.clean(src, dest, clean_sprites.method_for(rel))
                    copied.append(rel)
                    old = {"counts": counts}
            if dest.is_file():
                cleaned = {"method": f"tools/clean_sprites.py ({clean_sprites.method_for(rel)})", "source_sha256": sha(src), "sha256": sha(dest),
                           "counts": old.get("counts")}
        elif not check_only and (not dest.is_file() or sha(dest) != sha(src)):
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dest)
            copied.append(rel)
        if not dest.is_file():
            problems.append(f"not copied: {rel}")
            continue
        w, h, alpha = png_info(dest)
        entry = {"category": cat, "layout": layout, "scale": scale, "width": w, "height": h,
                 "alpha": alpha, "src": f"{URL_BASE}/{rel}", "bytes": dest.stat().st_size,
                 "source": str(src.relative_to(ROOT)).replace("\\", "/")}
        a = audit.get(rel, {})
        entry["transparent_share"] = a.get("clear")
        if rel in KNOWN_ISSUES:
            entry["note"] = KNOWN_ISSUES[rel]
        if cleaned:
            entry["cleaned"] = cleaned
            entry["note"] = CLEANED_NOTES.get(rel, GAP_NOTE)
        if cat in ("expression", "activity", "ending_scene") and not (alpha and (a.get("clear") or 0) > 0.05):
            entry.setdefault("note", "Character art without real transparency.")
            entry["usable"] = False
        else:
            entry["usable"] = True
        assets[aid] = entry
    manifest = {"version": 1, "base": URL_BASE,
                "generated_by": "tools/prepare_assets.py", "assets": dict(sorted(assets.items()))}
    if not check_only:
        MANIFEST.write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8")
    return manifest, copied, problems


if __name__ == "__main__":
    check = "--check" in sys.argv
    manifest, copied, problems = build(check)
    n = len(manifest["assets"])
    unusable = [k for k, a in manifest["assets"].items() if not a["usable"]]
    print(f"{n} assets, {len(copied)} copied, not usable on stage: {unusable or 'none'}")
    for p in problems:
        print("PROBLEM:", p)
    sys.exit(1 if problems else 0)
