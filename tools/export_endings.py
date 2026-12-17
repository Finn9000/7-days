"""Write the six ending views, exactly as the backend sends them, for the frontend ending tests.

    python tools/export_endings.py          write Mira_figma/tests/endings.fixture.json
    python tools/export_endings.py --check  exit 1 if the file is out of date (a Python test runs this)
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
FIXTURE = ROOT / "Mira_figma" / "tests" / "endings.fixture.json"


def views():
    from app import mansion as M, sprites as SP
    out = {}
    for key in SP.ENDING_ART:
        s = M.new_game("Fixture", seed=1)
        s["room"] = "bedroom"
        M.end(s, key)
        out[key] = M.ending_view(s)
    return out


def render():
    return json.dumps(views(), indent=2, ensure_ascii=False) + "\n"


if __name__ == "__main__":
    text = render()
    if "--check" in sys.argv:
        ok = FIXTURE.exists() and FIXTURE.read_text(encoding="utf-8") == text
        print("endings fixture up to date" if ok else "endings fixture is stale: run tools/export_endings.py")
        sys.exit(0 if ok else 1)
    FIXTURE.write_text(text, encoding="utf-8")
    print(f"wrote {FIXTURE.relative_to(ROOT)}")
