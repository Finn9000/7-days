"""Exact, dependency-free PNG reading and writing for 8-bit RGB/RGBA images (no interlacing).

Used by tools/clean_sprites.py and its tests: every byte of colour survives a read/write round trip."""
import struct, zlib
def read(path):
    with open(path, "rb") as f:
        data = f.read()
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    pos, idat, meta = 8, [], {}
    while pos < len(data):
        n, = struct.unpack(">I", data[pos:pos+4]); t = data[pos+4:pos+8]; body = data[pos+8:pos+8+n]; pos += 12 + n
        if t == b"IHDR": meta["w"], meta["h"], meta["bd"], meta["ct"], _, _, meta["il"] = struct.unpack(">IIBBBBB", body)
        elif t == b"IDAT": idat.append(body)
        elif t == b"IEND": break
    assert meta["bd"] == 8 and meta["il"] == 0 and meta["ct"] in (2, 6), meta
    bpp = 4 if meta["ct"] == 6 else 3
    raw = zlib.decompress(b"".join(idat)); w, h = meta["w"], meta["h"]; stride = w * bpp
    out = bytearray(h * stride); prev = bytearray(stride); i = 0
    for y in range(h):
        f = raw[i]; line = bytearray(raw[i+1:i+1+stride]); i += 1 + stride
        if f == 1:
            for x in range(bpp, stride): line[x] = (line[x] + line[x-bpp]) & 255
        elif f == 2:
            for x in range(stride): line[x] = (line[x] + prev[x]) & 255
        elif f == 3:
            for x in range(stride): line[x] = (line[x] + ((line[x-bpp] if x >= bpp else 0) + prev[x]) // 2) & 255
        elif f == 4:
            for x in range(stride):
                a = line[x-bpp] if x >= bpp else 0; b = prev[x]; c = prev[x-bpp] if x >= bpp else 0
                p = a + b - c; pa, pb, pc = abs(p-a), abs(p-b), abs(p-c)
                line[x] = (line[x] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
        out[y*stride:(y+1)*stride] = line; prev = line
    return w, h, bpp, out
def _filtered_rows(w, h, bpp, px):
    """Pick, per row, the PNG filter (None, Sub, Up, Paeth) with the smallest sum of signed bytes, as libpng does."""
    stride = w * bpp
    prev = bytes(stride)
    for y in range(h):
        line = bytes(px[y*stride:(y+1)*stride])
        left = bytes(bpp) + line[:-bpp]
        upleft = bytes(bpp) + prev[:-bpp]
        sub = bytes((c - a) & 255 for c, a in zip(line, left))
        up = bytes((c - b) & 255 for c, b in zip(line, prev))
        pae = bytearray(stride)
        for x in range(stride):
            a, b, c = left[x], prev[x], upleft[x]
            p = a + b - c; pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
            pae[x] = (line[x] - (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
        cost = lambda r: sum(v if v < 128 else 256 - v for v in r)
        best = min(((cost(r), f, r) for f, r in ((0, line), (1, sub), (2, up), (4, bytes(pae)))), key=lambda t: t[0])
        yield bytes((best[1],)) + best[2]
        prev = line


def write(path, w, h, bpp, px):
    raw = b"".join(_filtered_rows(w, h, bpp, px))
    chunk = lambda t, b: struct.pack(">I", len(b)) + t + b + struct.pack(">I", zlib.crc32(t + b) & 0xffffffff)
    ct = 6 if bpp == 4 else 2
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, ct, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))
