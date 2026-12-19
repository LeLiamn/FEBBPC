"""Read the chapter events (USA): event blocks, condition lists and event scripts.

How it was found (docs/formats/events.md):
- chapter field +0x78 indexes the chapter asset table (0x08C9C9C8) and gives an event block: a
  run of addresses, read by 0x08030EFC and others;
- 0x0807812C walks a condition list: entry type = 16-bit word at +0, the type table at
  0x08C9E9A4 gives per type a test function and the entry size in 32-bit words (17 types);
  type 0 ends the list;
- event scripts are 32-bit words: opcode = low 16 bits; the table at 0x08B90E48 gives per opcode
  a handler and the command size in words (232 opcodes, found through its user 0x0800D634,
  which also shows opcode 0x44 is a label). Opcodes 0 and 1 end a script (or return from a
  called one: handler 0x0800EC40).

Usage:
  py tools/events.py ROM.gba        print a summary (tools/rommap.py uses regions())
"""

import argparse
import collections
import json
import os
import struct
import sys

ROM_BASE = 0x08000000
CODE_END = 0x080C57D8
CHAPTERS, CHAPTER_SIZE, CHAPTER_COUNT = 0x08C9A200, 152, 67
ASSETS = 0x08C9C9C8
COND_TYPES, N_COND = 0x08C9E9A4, 17
OPCODES, N_OPS = 0x08B90E48, 232
LABEL = 0x44
# opcodes whose address argument is a unit group: 16-byte records (character, class, ...,
# positions, items) ending with an all-zero record; the first byte is a character number
# (tables.md) and the second a class number
UNIT_OPS = (0x32, 0x33, 0x34, 0x35, 0x36, 0x37, 0x38)
BLOCK_WORDS = 16  # addresses looked at in an event block
# asset-table entries 248-291 point into one block (0x08CE78C8-0x08CED678) that event scripts
# tile exactly: the scenes played on the world map between chapters
SCENE_ASSETS = range(248, 292)
# functions that run the event script passed in r0: every constant argument of theirs found by
# tools/callargs.py reads as a script (0x0800AF5C: 20 of 20, 0x0800AF74: 4, 0x0803DDF4: 2)
SCRIPT_RUNNERS = (0x0800AF5C, 0x0800AF74, 0x0803DDF4)
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAX_FILL = 4096  # largest gap between two event objects that fill() tries to tile


class Events:
    def __init__(self, rom):
        self.rom = rom
        self.cond_size = [self.w(COND_TYPES + 8 * i + 4) for i in range(N_COND)]
        self.op_size = [self.w(OPCODES + 8 * i + 4) for i in range(N_OPS)]
        self.objects = {}
        self.seen = set()

    def w(self, a):
        return struct.unpack_from("<I", self.rom, a - ROM_BASE)[0]

    def h(self, a):
        return struct.unpack_from("<H", self.rom, a - ROM_BASE)[0]

    def data_addr(self, v):
        return CODE_END <= v < ROM_BASE + len(self.rom)

    def add(self, a, size, kind):
        if self.objects.get(a, (0,))[0] < size:
            self.objects[a] = (size, kind)

    def condition_list(self, a):
        """Return the entry addresses (end entry included) or None if a is not a list."""
        out = []
        p = a
        for _ in range(1000):
            if not self.data_addr(p):
                return None
            t = self.h(p)
            if t >= N_COND:
                return None
            out.append(p)
            if t == 0:
                return out
            p += 4 * self.cond_size[t]
        return None

    def script(self, a):
        """Return the script size in bytes, or None if a does not hold a script."""
        if a & 3 or not self.data_addr(a):
            return None
        p = a
        for _ in range(20000):
            if not self.data_addr(p + 4):
                return None
            op = self.w(p) & 0xFFFF
            if op >= N_OPS:
                return None
            p += 4 * self.op_size[op]
            if op in (0, 1) and (self.w(p) & 0xFFFF) != LABEL:
                return p - a
        return None

    def unit_group(self, a):
        p = a
        for _ in range(64):
            if not self.data_addr(p + 16):
                return None
            rec = self.rom[p - ROM_BASE:p - ROM_BASE + 16]
            if not any(rec):
                return p + 16 - a
            if rec[0] == 0 or rec[0] > 253 or rec[1] > 99:
                return None
            p += 16
        return None

    def run(self):
        blocks = set()
        for i in range(CHAPTER_COUNT):
            k = self.rom[CHAPTERS + CHAPTER_SIZE * i + 0x78 - ROM_BASE]
            b = self.w(ASSETS + 4 * k)
            if b:
                blocks.add(b)
        todo = []
        for b in sorted(blocks):
            for j in range(BLOCK_WORDS):
                p = self.w(b + 4 * j)
                if not self.data_addr(p):
                    continue
                cl = self.condition_list(p)
                if cl and len(cl) > 1:
                    end = cl[-1] + 4 * self.cond_size[0]
                    self.add(p, end - p, "event: condition list")
                    for e in cl:
                        t = self.h(e)
                        for q in range(1, self.cond_size[t]):
                            todo.append(self.w(e + 4 * q))
                else:
                    todo.append(p)
        for k in SCENE_ASSETS:
            todo.append(self.w(ASSETS + 4 * k))
        path = os.path.join(ROOT, "build", "callargs.json")
        if os.path.exists(path):
            for _, target, args in json.load(open(path, encoding="utf-8")):
                if target in SCRIPT_RUNNERS and args[0]:
                    todo.append(args[0])
        self.follow(todo)
        self.fill()
        return self.objects

    def fill(self):
        """Read the gaps between two event objects that a chain of scripts fills exactly."""
        found = True
        while found:
            found = False
            objs = sorted(self.objects.items())
            for (a, (s, _)), (b, _) in zip(objs, objs[1:]):
                p = a + s
                if p >= b or b - p > MAX_FILL:
                    continue
                chain = []
                while p < b:
                    n = self.script(p)
                    if not n:
                        break
                    chain.append(p)
                    p += n
                # a gap of zero words reads as empty scripts: leave it to the padding pass
                if p == b and any(self.rom[a + s - ROM_BASE:b - ROM_BASE]):
                    self.follow(chain)
                    found = True
                    break

    def follow(self, todo):
        """Read the scripts in todo and the scripts and unit groups their arguments point at."""
        # scripts, and the scripts their arguments point at
        seen = self.seen
        while todo:
            a = todo.pop()
            if a in seen:
                continue
            seen.add(a)
            size = self.script(a)
            if not size:
                continue
            self.add(a, size, "event: script")
            p = a
            while p < a + size:
                op = self.w(p) & 0xFFFF
                n = self.op_size[op]
                for q in range(1, n):
                    v = self.w(p + 4 * q)
                    if not self.data_addr(v):
                        continue
                    if op in UNIT_OPS:
                        g = self.unit_group(v)
                        if g:
                            self.add(v, g, "event: unit group")
                    elif not v & 3 and v not in seen:
                        todo.append(v)
                p += 4 * n


def regions(rom):
    tables = [(OPCODES, 8 * N_OPS, "table: event opcodes"),
              (COND_TYPES, 8 * N_COND, "table: event condition types")]
    return tables + [(a, s, k) for a, (s, k) in sorted(Events(rom).run().items())]


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("rom")
    args = ap.parse_args()
    rom = open(args.rom, "rb").read()
    c = collections.Counter()
    b = collections.Counter()
    for a, s, k in regions(rom):
        c[k] += 1
        b[k] += s
    for k in c:
        print("%-22s %5d objects %8d bytes" % (k, c[k], b[k]))


if __name__ == "__main__":
    main()
