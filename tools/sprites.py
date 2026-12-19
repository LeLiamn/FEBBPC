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
                # the end mark is a whole 12-byte entry (1, 0, 0) in 2,207 of 2,221 frames
                if self.data(p + 8) and self.w(p + 4) == 0 and self.w(p + 8) == 0:
                    return p + 12 - a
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


class Packed:
    """The second, compact animation format (docs/formats/sprites.md, "Compact animations").

    0x08011FC4 starts one with a data address; 0x080123C0 reads the header and 0x08012084 runs
    it. All offsets are 16-bit and relative:
      +0 offset of the frame table F, +2 offset of the animation table A (from the start);
      A: offsets of the scripts, from A; F: offsets of the frames, from F;
      script: 4-byte steps {duration, frame number}; duration 0 is a command: frame 0 stops,
      1 ends, 0xFFFF loops to the start;
      frame: count of sprites (0 for an empty frame), then 6 bytes per sprite (OAM attributes
      0-2); if bit 15 of the count is set, its low bits count 6-byte affine entries placed before the sprite count.
    """

    def __init__(self, rom):
        self.rom = rom
        self.n = len(rom)

    def h(self, a):
        return struct.unpack_from("<H", self.rom, a - ROM_BASE)[0]

    def data(self, a):
        return CODE_END <= a < ROM_BASE + self.n - 2

    def frame_end(self, p):
        if not self.data(p):
            return None
        c = self.h(p)
        if c & 0x8000:
            p += 2 + 6 * (c & 0x7FFF)
            if not self.data(p):
                return None
            c = self.h(p)
        if c > 128:  # 0 is an empty frame
            return None
        return p + 2 + 6 * c

    def read(self, a):
        """Return the size in bytes, or None."""
        if a & 3 or not self.data(a + 4):
            return None
        fo, ao = self.h(a), self.h(a + 2)
        if fo < 4 or fo & 1 or ao & 1 or ao == fo or max(fo, ao) > 0x8000:
            return None
        F, A = a + fo, a + ao
        if not self.data(F) or not self.data(A):
            return None
        # the tables end where the first thing they point at starts
        first = min(F + self.h(F), A + self.h(A))
        nf = (first - F) // 2 if F < first else 0
        na = (first - A) // 2 if A < first else 0
        if A > F:
            nf = min(nf, (A - F) // 2)
        else:
            na = min(na, (F - A) // 2)
        if not 0 < nf <= 1024 or not 0 < na <= 256:
            return None
        end = max(F + 2 * nf, A + 2 * na)
        for i in range(nf):
            e = self.frame_end(F + self.h(F + 2 * i))
            if e is None:
                return None
            end = max(end, e)
        for i in range(na):
            p = A + self.h(A + 2 * i)
            for _ in range(1024):
                if not self.data(p + 4):
                    return None
                d, f = self.h(p), self.h(p + 2)
                p += 4
                if d == 0:
                    if f in (0, 1, 0xFFFF):
                        break
                    return None
                if f >= nf:
                    return None
            else:
                return None
            end = max(end, p)
        if end - a > 0x10000:
            return None
        return end - a


def regions(rom, seeds=None):
    s = Sprites(rom)
    if seeds is None:
        words = struct.unpack("<%dI" % (len(rom) // 4), rom)
        seeds = set(v for v in words if CODE_END <= v < ROM_BASE + len(rom) and not v & 3)
        path = os.path.join(ROOT, "build", "inner.json")
        if os.path.exists(path):
            seeds |= set(int(k) for k in json.load(open(path)))
    out = {}
    packed = Packed(rom)
    for a in sorted(seeds):
        size = packed.read(a)
        if size:
            out[a] = (size, "sprite: compact animation")
            continue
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
