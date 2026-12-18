"""Sprite animation scripts and their frames (USA).

How it was found (docs/formats/sprites.md): 0x08006594 starts an animation object with a script
address; 0x08006688 runs the script one 32-bit word at a time:
- bit 31 clear: show a frame. Frame address = word & 0x0FFFFFFC; duration from bits 26-28 and
  0-1;
- bits 31 and 30 set: bits 28-29 = 0 calls a function, 1 jumps to another script;
- bit 31 set, bit 30 clear: command (bits 24-29): 0 stop, 1 end, 2 loop to the start, 3 move,
  4 delay, 5 sound, 6 frame with tiles (two more words: tile data address, offset). Command 0
  steps back onto itself: the animation stops there, so 0, 1 and 2 end a script.
0x08006850 draws a frame: if the first word's top half is 0xFFFF, its low half counts 12-byte
affine entries; then 12-byte sprite entries until a word equal to 1.

A script is only kept if every frame it shows reads as a frame.

Usage:
  py tools/sprites.py ROM.gba       print a summary (tools/rommap.py uses regions())
"""

import argparse
import collections
import json
import os
import struct
import sys

ROM_BASE = 0x08000000
CODE_END = 0x080C57D8
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Sprites:
    def __init__(self, rom):
        self.rom = rom
        self.n = len(rom)

    def w(self, a):
        return struct.unpack_from("<I", self.rom, a - ROM_BASE)[0]

    def data(self, a):
        return CODE_END <= a < ROM_BASE + self.n - 4

    def frame(self, a):
        """Frame size in bytes, or None."""
        if not self.data(a) or a & 3:
            return None
        p = a
        first = self.w(p)
        if first >> 16 == 0xFFFF:
            count = first & 0xFFFF
            if count == 0 or count > 32:
                return None
            p += 12 * count
        for _ in range(128):
            if not self.data(p):
                return None
            if self.w(p) == 1:
                return p + 4 - a
            p += 12
        return None

    def script(self, a):
        """Return (size, [(frame, size)]) or None."""
        if not self.data(a) or a & 3:
            return None
        p = a
        frames = []
        for _ in range(1024):
            if not self.data(p):
                return None
            x = self.w(p)
            p += 4
            if x < 0x80000000:
                f = x & 0x0FFFFFFC
                n = self.frame(f)
                if not n:
                    return None
                frames.append((f, n))
                continue
            if x & 0x40000000:
                sub = (x >> 28) & 3
                if sub == 1:  # jump: the script goes on elsewhere
                    return p - a, frames
                if sub != 0:
                    return None
                continue
            op = (x >> 24) & 0x3F
            if op > 6:
                return None
            if op in (0, 1, 2):  # 0 holds the last frame for good (0x0800670C steps back)
                return p - a, frames
            if op == 6:
                p += 8
        return None


def regions(rom, seeds=None):
    s = Sprites(rom)
    if seeds is None:
        words = struct.unpack("<%dI" % (len(rom) // 4), rom)
        seeds = set(v for v in words if CODE_END <= v < ROM_BASE + len(rom) and not v & 3)
        path = os.path.join(ROOT, "build", "inner.json")
        if os.path.exists(path):
            seeds |= set(int(k) for k in json.load(open(path)))
    out = {}
    for a in sorted(seeds):
        r = s.script(a)
        if not r or not r[1]:
            continue
        size, frames = r
        out[a] = (size, "sprite: animation script")
        for f, n in frames:
            if out.get(f, (0,))[0] < n:
                out[f] = (n, "sprite: frame")
    return [(a, sz, k) for a, (sz, k) in sorted(out.items())]


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("rom")
    args = ap.parse_args()
    rom = open(args.rom, "rb").read()
    c = collections.Counter()
    b = collections.Counter()
    for a, sz, k in regions(rom):
        c[k] += 1
        b[k] += sz
    for k in c:
        print("%-24s %5d objects %8d bytes" % (k, c[k], b[k]))


if __name__ == "__main__":
    main()
