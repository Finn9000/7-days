"""The three repaired sprites: colours, size and the transparent surroundings are exactly the originals'.

Only alpha may rise, only inside the figure, and the originals in artsource_prototype/ are untouched."""
import hashlib
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import clean_sprites  # noqa: E402
import pngio  # noqa: E402

PUBLIC = ROOT / "Mira_figma" / "public"
MANIFEST = json.loads((PUBLIC / "assets" / "7-days" / "manifest.json").read_text(encoding="utf-8"))["assets"]


class SpriteCleanup(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pairs = {}
        for rel in clean_sprites.TARGETS:
            entry = next(e for e in MANIFEST.values() if e["src"].endswith(rel))
            cls.pairs[rel] = (entry, pngio.read(ROOT / entry["source"]), pngio.read(PUBLIC / entry["src"].lstrip("/")))

    def test_only_the_three_named_sprites_are_repaired(self):
        cleaned = sorted(e["src"].split("7-days/")[1] for e in MANIFEST.values() if "cleaned" in e)
        self.assertEqual(cleaned, sorted(clean_sprites.TARGETS))

    def test_originals_are_untouched(self):
        for rel, (entry, _, _) in self.pairs.items():
            self.assertEqual(hashlib.sha256((ROOT / entry["source"]).read_bytes()).hexdigest(),
                             entry["cleaned"]["source_sha256"], rel)

    def test_size_and_every_colour_are_preserved(self):
        for rel, (_, (w0, h0, b0, p0), (w1, h1, b1, p1)) in self.pairs.items():
            self.assertEqual((w0, h0, b0), (w1, h1, b1), rel)
            self.assertEqual(b1, 4, rel)
            rgb0 = bytes(v for i, v in enumerate(p0) if i % 4 != 3)
            rgb1 = bytes(v for i, v in enumerate(p1) if i % 4 != 3)
            self.assertEqual(rgb0, rgb1, f"{rel}: RGB changed")

    def test_alpha_only_rises_and_transparency_survives(self):
        for rel, (_, (w, h, _, p0), (_, _, _, p1)) in self.pairs.items():
            a0, a1 = p0[3::4], p1[3::4]
            self.assertTrue(all(y >= x for x, y in zip(a0, a1)), f"{rel}: a pixel lost opacity")
            changed = sum(x != y for x, y in zip(a0, a1))
            self.assertGreater(changed, 1000, rel)              # the holes really were repaired
            self.assertLess(changed, 0.15 * w * h, rel)          # ...and nothing like a fill of the frame
            clear = sum(v == 0 for v in a1) / (w * h)
            self.assertGreater(clear, 0.4, f"{rel}: background no longer transparent")
            for x, y in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1), (w // 2, 0)):
                self.assertEqual(a1[y * w + x], 0, f"{rel}: frame edge at {(x, y)} became opaque")

    def test_repair_is_reproducible(self):
        for rel, (entry, (w, h, _, p0), (_, _, _, p1)) in self.pairs.items():
            out, _ = clean_sprites.repair(w, h, p0)
            self.assertEqual(bytes(out), bytes(p1), rel)

    def test_png_round_trip_is_exact(self):
        import tempfile
        w, h, bpp, px = 5, 4, 4, bytearray(range(80))
        with tempfile.TemporaryDirectory() as d:
            pngio.write(Path(d) / "t.png", w, h, bpp, px)
            self.assertEqual(pngio.read(Path(d) / "t.png"), (w, h, bpp, px))


if __name__ == "__main__":
    unittest.main()
