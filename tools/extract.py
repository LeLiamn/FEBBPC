"""Extract the data found by tools/rommap.py from the player's ROM into extracted/ (never
committed).

What it writes:
  extracted/<release>/compressed/<ADDR>.<kind>.bin   every BIOS-compressed stream, decompressed
  extracted/<release>/compressed/<ADDR>.png          a preview of the stream as 4bpp 8x8 tiles
                                                     (grey levels: the palettes are not linked yet)
  extracted/<release>/index.json                     what was written, with sizes

Usage:
  py tools/extract.py ROM.gba [--rommap build/rommap.json] [--no-png]
"""

import argparse
import hashlib
import json
import os
import struct
import sys
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gbacomp  # noqa: E402

ROM_BASE = 0x08000000
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RELEASES = {"c735fdbb9e8abe19e0c6a44708df19acc962e204": "us"}


def png(path, width, height, rows):
    """Write an 8-bit greyscale PNG. rows: list of bytes, one per line."""
    raw = b"".join(b"\0" + r for r in rows)

    def chunk(t, d):
        c = struct.pack(">I", len(d)) + t + d
        return c + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)

    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n")
        f.write(chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)))
        f.write(chunk(b"IDAT", zlib.compress(raw, 9)))
        f.write(chunk(b"IEND", b""))


def tiles_4bpp(data, per_row=16):
    """Lay out 4bpp 8x8 tiles (32 bytes each) in a grid. Returns (width, height, rows)."""
    ntiles = len(data) // 32
    if ntiles == 0:
        return None
    cols = min(per_row, ntiles)
    trows = (ntiles + cols - 1) // cols
    w, h = cols * 8, trows * 8
    img = [bytearray(w) for _ in range(h)]
    for t in range(ntiles):
        tx, ty = (t % cols) * 8, (t // cols) * 8
        base = t * 32
        for y in range(8):
            for x in range(8):
                b = data[base + y * 4 + x // 2]
                v = (b >> 4) if x & 1 else (b & 15)
                img[ty + y][tx + x] = v * 17
    return w, h, [bytes(r) for r in img]


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("rom")
    ap.add_argument("--rommap", default=os.path.join(ROOT, "build", "rommap.json"))
    ap.add_argument("--no-png", action="store_true")
    args = ap.parse_args()
    rom = open(args.rom, "rb").read()
    release = RELEASES.get(hashlib.sha1(rom).hexdigest())
    if release is None:
        sys.exit("unknown dump: only verified releases are extracted")
    rm = json.load(open(args.rommap))
    out_dir = os.path.join(ROOT, "extracted", release, "compressed")
    os.makedirs(out_dir, exist_ok=True)
    index = []
    total = 0
    for s in rm["streams"]:
        off = s["addr"] - ROM_BASE
        fn = gbacomp.lz77 if s["kind"] == "lz77" else gbacomp.rle
        data, _ = fn(rom, off)
        name = "%08X.%s.bin" % (s["addr"], s["kind"])
        with open(os.path.join(out_dir, name), "wb") as f:
            f.write(data)
        if not args.no_png:
            t = tiles_4bpp(data)
            if t:
                png(os.path.join(out_dir, "%08X.png" % s["addr"]), *t)
        index.append({"addr": "0x%08X" % s["addr"], "kind": s["kind"], "packed": s["packed"],
                      "size": len(data), "file": "compressed/" + name})
        total += len(data)
    with open(os.path.join(ROOT, "extracted", release, "index.json"), "w") as f:
        json.dump(index, f, indent=1)
    print("%d streams, %d bytes decompressed -> extracted/%s/" % (len(index), total, release))


if __name__ == "__main__":
    main()
