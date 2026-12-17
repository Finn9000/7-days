"""Two alpha-only repairs for Mira's expression sprites, never touching their colours.

A. repair(): keyed-out holes (playful, shocked, disappointed), described below.
B. clear_gap(): leftover studio background between the boots (Phase 3, found at in-game size in the browser).
   The background remover missed the region enclosed by the legs, so a white or grey (sometimes checkered)
   strip shows between her boots in eleven sprites. Only that strip is made transparent: connected, opaque,
   near-grey bright pixels in the lower 30% of the image whose region crosses the centre line, plus a 2 px
   anti-aliased fringe whose alpha is lowered by how light it is. RGB is unchanged; no pixel gains opacity.

The background remover that produced mira_playful, mira_shocked and mira_disappointed treated the darkest
dress shadows as background and made them fully transparent. The painted colour is still stored under
those pixels (dark purple, never the near-black of the old studio background), so on a light room the
holes show as grey or white specks between the frills, at the hem and on the sleeves.

The repair only raises alpha back to 255 for:
  1. fully transparent pixels whose stored colour is the dress (max channel >= MIN_LEVEL), and that lie
     inside the figure: an opaque pixel within REACH px to the left, right, above and below;
  2. partly transparent fringe pixels of those holes (touching a pixel from step 1, enclosed the same way);
  3. pinholes of at most MAX_PINHOLE pixels left fully enclosed by the figure after steps 1 and 2.
RGB is never changed, width and height are unchanged, and no pixel loses opacity. The originals in
artsource_prototype/ are only read: the repaired copy is written to the public assets folder.

    python tools/clean_sprites.py SRC DEST
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pngio  # noqa: E402

MIN_LEVEL = 3
REACH = 90
MAX_PINHOLE = 400
# The sprites each repair is for (relative to the public assets folder); others are copied untouched.
HOLE_TARGETS = ("expressions/mira_playful.png", "expressions/mira_shocked.png", "expressions/mira_disappointed.png")
GAP_TARGETS = tuple(f"expressions/mira_{n}.png" for n in (
    "angry", "blushing_deeply", "crying", "grieving", "longing", "nervous", "possessive", "pouting", "realizing",
    "smiling_sadistically"))
TARGETS = HOLE_TARGETS + GAP_TARGETS
GAP_TOP = 0.70      # only the lower 30% of the image (legs and boots)
GAP_MIN = 80        # smaller light regions are highlights (eyelets, shine), never touched
GAP_CENTRE = 40     # the region must come within this many px of the vertical centre line
FRINGE = 2


def _reach_masks(op, w, h):
    """For every pixel: is an opaque pixel within REACH in each of the four directions?"""
    left, right, up, down = (bytearray(w * h) for _ in range(4))
    far = -10 ** 9
    for y in range(h):
        row = y * w
        last = far
        for x in range(w):
            if op[row + x]: last = x
            left[row + x] = x - last <= REACH
        last = -far
        for x in range(w - 1, -1, -1):
            if op[row + x]: last = x
            right[row + x] = last - x <= REACH
    for x in range(w):
        last = far
        for y in range(h):
            if op[y * w + x]: last = y
            up[y * w + x] = y - last <= REACH
        last = -far
        for y in range(h - 1, -1, -1):
            if op[y * w + x]: last = y
            down[y * w + x] = last - y <= REACH
    return left, right, up, down


def repair(w, h, px):
    """Return (repaired RGBA bytes, counts). px is RGBA, 4 bytes per pixel."""
    n = w * h
    op = bytearray(px[i * 4 + 3] >= 200 for i in range(n))
    left, right, up, down = _reach_masks(op, w, h)
    inside = bytearray(left[i] and right[i] and up[i] and down[i] for i in range(n))
    out = bytearray(px)
    restored = bytearray(n)
    counts = {"holes": 0, "fringe": 0, "pinholes": 0}
    for i in range(n):
        j = i * 4
        if px[j + 3] == 0 and inside[i] and max(px[j], px[j + 1], px[j + 2]) >= MIN_LEVEL:
            out[j + 3] = 255; restored[i] = 1; counts["holes"] += 1
    for y in range(1, h - 1):
        for x in range(1, w - 1):
            i = y * w + x; j = i * 4
            if 0 < px[j + 3] < 255 and inside[i] and any(
                    restored[(y + dy) * w + x + dx] for dx in (-1, 0, 1) for dy in (-1, 0, 1)):
                out[j + 3] = 255; counts["fringe"] += 1
    seen = bytearray(n)
    for s in range(n):
        if seen[s] or out[s * 4 + 3]:
            continue
        stack, region, open_region = [s], [], False
        seen[s] = 1
        while stack:
            i = stack.pop(); region.append(i)
            x, y = i % w, i // w
            if x in (0, w - 1) or y in (0, h - 1) or len(region) > MAX_PINHOLE:
                open_region = True
            for m in ((i - 1) if x else -1, (i + 1) if x < w - 1 else -1, i - w, i + w):
                if 0 <= m < n and not seen[m] and not out[m * 4 + 3]:
                    seen[m] = 1; stack.append(m)
        if not open_region:
            for i in region:
                out[i * 4 + 3] = 255
            counts["pinholes"] += len(region)
    return out, counts


def _background_like(px, i):
    r, g, b, a = px[i * 4:i * 4 + 4]
    return a >= 100 and min(r, g, b) >= 150 and max(r, g, b) - min(r, g, b) <= 28


def clear_gap(w, h, px):
    """Return (RGBA bytes with the leftover background between the boots made transparent, counts)."""
    n, y0, cx = w * h, int(h * GAP_TOP), w // 2
    out = bytearray(px)
    seen = bytearray(n)
    cleared = bytearray(n)
    counts = {"gap": 0, "fringe": 0, "regions": 0}
    for s in range(y0 * w, n):
        if seen[s] or not _background_like(px, s):
            continue
        stack, region = [s], []
        seen[s] = 1
        while stack:
            i = stack.pop(); region.append(i)
            x, y = i % w, i // w
            for m in ((i - 1) if x else -1, (i + 1) if x < w - 1 else -1, (i - w) if y > y0 else -1,
                      (i + w) if y < h - 1 else -1):
                if m >= 0 and not seen[m] and _background_like(px, m):
                    seen[m] = 1; stack.append(m)
        if len(region) < GAP_MIN or min(abs(i % w - cx) for i in region) > GAP_CENTRE:
            continue
        counts["regions"] += 1
        for i in region:
            out[i * 4 + 3] = 0; cleared[i] = 1
        counts["gap"] += len(region)
    # Anti-aliased edge: light pixels next to the cleared strip lose opacity in proportion to their lightness.
    ring = cleared
    for _ in range(FRINGE):
        nxt = bytearray(n)
        for i in range(y0 * w, n):
            if out[i * 4 + 3] == 0 or ring[i]:
                continue
            x = i % w
            if any(0 <= m < n and ring[m] for m in ((i - 1) if x else -1, (i + 1) if x < w - 1 else -1, i - w, i + w)):
                r, g, b = px[i * 4:i * 4 + 3]
                light = min(r, g, b)
                if light >= 90 and max(r, g, b) - light <= 60:
                    keep = max(0.0, min(1.0, (255 - light) / 165))
                    out[i * 4 + 3] = min(out[i * 4 + 3], int(round(px[i * 4 + 3] * keep)))
                    nxt[i] = 1; counts["fringe"] += 1
        ring = nxt
    return out, counts


def method_for(rel):
    return "gap" if rel in GAP_TARGETS else "holes"


def clean(src, dest, method="holes"):
    w, h, bpp, px = pngio.read(src)
    if bpp != 4:
        raise ValueError(f"{src} has no alpha channel")
    out, counts = (clear_gap if method == "gap" else repair)(w, h, px)
    Path(dest).parent.mkdir(parents=True, exist_ok=True)
    pngio.write(dest, w, h, 4, out)
    return counts


if __name__ == "__main__":
    print(clean(sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else "holes"))
