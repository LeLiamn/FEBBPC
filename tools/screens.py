"""Screen animation streams (USA): lists of 12-byte commands that load tiles, tile maps and
palettes frame by frame (intro, ending and other full-screen scenes).

How it was found (docs/formats/screens.md): 0x080AA78C starts a task with a stream address in
r0 (kept at +0x2C); the task script it runs (0x08CE4CB0) calls 0x080AA4E4 every frame, which
reads 12-byte commands:
  +0 byte type, +4 address, +8 16-bit size, +0xA byte frame count
  type 0: copy raw tiles (CpuFastSet 0x080BFA0C), size in bytes
  type 1: decompress tiles (0x08013168); size = bytes the destination moves on
  type 2: decompress a tile map and draw it (0x080AACD8 -> 0x08013168, 0x080C57B4)
  type 3: load palettes (0x08001084), size = number of 32-byte palettes
  type 4: loop start, type 5: loop back to it (+0xA = count)
  type 6: stop here, types 9 and 10: end the task; type 8: wait on a sound
A stream is kept only if it reads to an end with known types and valid addresses.

Usage:
  py tools/screens.py ROM.gba       print a summary (tools/rommap.py uses regions())
"""

import argparse
import collections
import struct
import sys

ROM_BASE = 0x08000000
CODE_END = 0x080C57D8
ENDS = (6, 9, 10)
KNOWN = (0, 1, 2, 3, 4, 5, 6, 8, 9, 10)
MAX_COMMANDS = 4096


class Screens:
    def __init__(self, rom):
        self.rom = rom
        self.n = len(rom)

    def w(self, a):
        return struct.unpack_from("<I", self.rom, a - ROM_BASE)[0]

    def data(self, a):
        return CODE_END <= a < ROM_BASE + self.n

    def stream(self, a):
        """Return the list of commands (type, address, size) or None."""
        if a & 3 or not self.data(a):
            return None
        out = []
        p = a
        for _ in range(MAX_COMMANDS):
            if not self.data(p + 12):
                return None
            o = p - ROM_BASE
            t = self.rom[o]
            if t not in KNOWN or any(self.rom[o + 1:o + 4]):
                return None
            ptr = self.w(p + 4)
            size = struct.unpack_from("<H", self.rom, o + 8)[0]
            if t in (0, 1, 2, 3):
                if not self.data(ptr):
                    return None
                if t in (0, 3) and (size == 0 or ptr & 3):
                    return None
            elif ptr:
                return None
            out.append((t, ptr, size))
            p += 12
            if t in ENDS:
                return out
        return None

    def run(self):
        """Objects {address: (size, kind)} found from every word that points at a stream."""
        words = struct.unpack("<%dI" % (self.n // 4), self.rom)
        objects = {}
        for v in sorted(set(words)):
            if not self.data(v) or v & 3:
                continue
            cmds = self.stream(v)
            # a lone end command is too weak to be sure of
            if not cmds or len(cmds) < 2:
                continue
            objects[v] = (12 * len(cmds), "script: screen stream")
            for t, ptr, size in cmds:
                if t == 0:
                    objects[ptr] = (max(size, objects.get(ptr, (0,))[0]), "graphics: screen tiles")
                elif t == 3:
                    objects[ptr] = (max(32 * size, objects.get(ptr, (0,))[0]), "palette: screen palette")
        return objects


def regions(rom):
    return [(a, s, k) for a, (s, k) in sorted(Screens(rom).run().items())]


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("rom")
    ap.add_argument("-v", action="store_true", help="list the streams")
    args = ap.parse_args()
    rom = open(args.rom, "rb").read()
    c = collections.Counter()
    b = collections.Counter()
    for a, s, k in regions(rom):
        c[k] += 1
        b[k] += s
        if args.v and k.endswith("screen stream"):
            print("0x%08X %6d" % (a, s))
    for k in c:
        print("%-24s %5d objects %8d bytes" % (k, c[k], b[k]))


if __name__ == "__main__":
    sys.exit(main())
