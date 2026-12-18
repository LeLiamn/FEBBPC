"""Find who refers to an address: code that loads it from a literal pool, and data words that
hold it.

Usage:
  py tools/xref.py ROM.gba ADDR [ADDR...] [--range N]    (needs build/codemap.json)

With --range N, any value in ADDR..ADDR+N-1 matches (and odd Thumb/byte addresses too).
"""

import argparse
import bisect
import json
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from thumb import Rom, thumb, ROM_BASE  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Xref:
    def __init__(self, rom_path, codemap=None):
        self.rom = Rom(rom_path)
        cm = json.load(open(codemap or os.path.join(ROOT, "build", "codemap.json")))
        self.funcs = sorted(a for a, _ in cm["functions"])
        self.lits = set(cm["lits"])
        # literal address -> instructions that load it
        self.loads = {}
        for a, is_thumb, size in cm["insns"]:
            if not is_thumb:
                continue
            h = self.rom.r16(a)
            if h >> 11 == 9:
                lit = ((a + 4) & ~3) + (h & 0xFF) * 4
                self.loads.setdefault(lit, []).append(a)
        data = self.rom.data
        self.words = struct.unpack("<%dI" % (len(data) // 4), data)

    def func_of(self, a):
        i = bisect.bisect_right(self.funcs, a) - 1
        return self.funcs[i] if i >= 0 else None

    def find(self, lo, hi):
        """All (where, value, kind, function) with lo <= value < hi."""
        out = []
        for i, w in enumerate(self.words):
            if lo <= w < hi:
                where = ROM_BASE + i * 4
                if where in self.lits:
                    for ins in self.loads.get(where, []):
                        out.append((ins, w, "code", self.func_of(ins)))
                else:
                    out.append((where, w, "data", None))
        return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("rom")
    ap.add_argument("addr", nargs="+")
    ap.add_argument("--range", type=lambda s: int(s, 0), default=1)
    args = ap.parse_args()
    x = Xref(args.rom)
    for s in args.addr:
        a = int(s, 16)
        for where, w, kind, fn in x.find(a, a + max(args.range, 2)):
            if kind == "code":
                print("0x%08X: code at 0x%08X (function 0x%08X) loads 0x%08X" % (a, where, fn, w))
            else:
                print("0x%08X: data word at 0x%08X holds 0x%08X" % (a, where, w))


if __name__ == "__main__":
    main()
