"""Data objects found through the code that uses them, with their exact sizes.

Each consumer below was read in the disassembly (docs/formats/objects.md); tools/callargs.py
gives the constant arguments of every call to it.

- Task scripts: 8-byte commands (16-bit opcode, 16-bit argument, 32-bit address) ending with
  opcode 0. The interpreter's handler table (0x08B858A4) has 26 entries, so opcodes are 0-25.
  Opcodes 5, 6, 8, 9 and 13 point at other scripts, which are read too.
- Palettes: 0x08001084 (src, offset, size in bytes), 0x080505F0 and 0x08050634 (src, size).
- Copies: 0x080BFF98 (dst, src, size), the BIOS CpuFastSet wrapper 0x080BFA0C and CpuSet wrapper
  0x080BFA10 (src, dst, control).

- Tables read in the code (TABLES below): the world map (0x080B5B80 reads a 128 x 86 tile area
  in 32 x 32 blocks: 12 uncompressed 4bpp tile blocks at 0x08CE7818 and 12 tile maps at
  0x08CE7848), and the 96 screen records at 0x08B91588 (0x0800B7F0: LZ77 tiles, a tile map drawn
  by the ARM routine 0x0800043C, a 0x100-byte palette).
- Tile maps: two header bytes (width - 1, height - 1), then width x height 16-bit entries (read
  from the ARM routine 0x0800043C).

Usage:
  py tools/objects.py ROM.gba        print a summary (tools/rommap.py uses regions())
"""

import argparse
import collections
import json
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import callargs  # noqa: E402
import sprites  # noqa: E402
from thumb import Rom, ROM_BASE  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CODE_END = 0x080C57D8

SCRIPT_STARTERS = [(0x08004494, 0), (0x080046A8, 0), (0x080046A8, 1), (0x080044F8, 0),
                   (0x0800486C, 0), (0x08004794, 0), (0x08004758, 1)]
SCRIPT_OPS = (5, 6, 8, 9, 13)
OPCODES = 26


def script_size(rom, a):
    n = len(rom)
    if not ROM_BASE <= a < ROM_BASE + n or a & 3:
        return None
    p = a - ROM_BASE
    for _ in range(4096):
        if p + 8 > n:
            return None
        op = struct.unpack_from("<H", rom, p)[0]
        if op >= OPCODES:
            return None
        p += 8
        if op == 0:
            return p - (a - ROM_BASE)
    return None


def tilemap_size(rom, a):
    o = a - ROM_BASE
    return 2 + 2 * (rom[o] + 1) * (rom[o + 1] + 1)


# (table, entries, record size, slot, kind, size: a number, a list per entry, or "tilemap")
TABLES = [
    (0x08CE7818, 12, 4, 0, "graphics", [0x8000] * 8 + [0x5800] * 4),
    (0x08CE7848, 12, 4, 0, "tilemap", "tilemap"),
    (0x08B91588, 96, 12, 1, "tilemap", "tilemap"),
    (0x08B91588, 96, 12, 2, "palette", 0x100),
]


def cpuset_bytes(ctrl):
    count = ctrl & 0x1FFFFF
    unit = 4 if ctrl & (1 << 26) else 2
    return unit if ctrl & (1 << 24) else count * unit  # fill mode reads one unit


def find(rom, calls):
    objs = {}

    def add(a, size, kind):
        if not (CODE_END <= a < ROM_BASE + len(rom)) or size <= 0:
            return
        if objs.get(a, (0,))[0] < size:
            objs[a] = (size, kind)

    # task scripts, then the scripts they point at
    todo = []
    for a, t, r in calls:
        for callee, k in SCRIPT_STARTERS:
            if t == callee and r[k] is not None and script_size(rom, r[k]):
                todo.append(r[k])
    seen = set()
    while todo:
        s = todo.pop()
        if s in seen:
            continue
        seen.add(s)
        size = script_size(rom, s)
        if not size:
            continue
        add(s, size, "script")
        for p in range(s, s + size, 8):
            op, _, ptr = struct.unpack_from("<HHI", rom, p - ROM_BASE)
            if op in SCRIPT_OPS and script_size(rom, ptr):
                todo.append(ptr)
    # tables read in the code
    for table, count, stride, slot, kind, size in TABLES:
        for i in range(count):
            a = struct.unpack_from("<I", rom, table + stride * i + 4 * slot - ROM_BASE)[0]
            if size == "tilemap":
                n = tilemap_size(rom, a)
            elif isinstance(size, list):
                n = size[i]
            else:
                n = size
            add(a, n, kind)
        add(table, count * stride, "table")
    # tile maps drawn by the ARM routine (veneer 0x080C57B4: destination, source, tile base)
    for a, t, r in calls:
        if t == 0x080C57B4 and r[1] is not None and CODE_END <= r[1] < ROM_BASE + len(rom):
            add(r[1], tilemap_size(rom, r[1]), "tilemap")
    # raw tile maps (no header) drawn by 0x08066ACC / 0x08066AFC: source, destination, width,
    # height in r0-r3, 2 bytes per entry
    for a, t, r in calls:
        if t in (0x08066ACC, 0x08066AFC) and r[0] is not None and r[2] and r[3]:
            add(r[0], 2 * r[2] * r[3], "tilemap")
    # sprite definitions: a u16 count of sprites, then 6 bytes per sprite (OAM attributes 0-2);
    # bit 15 of the count announces that many 6-byte affine entries first, then the count.
    # 0x080069F4 and 0x08006A34 store r3 in a sprite queue entry (+0xC); 0x08004388 and
    # 0x080043B4 pass r2 to the drawing routine they call through a RAM pointer
    packed = sprites.Packed(rom)
    for a, t, r in calls:
        k = {0x080069F4: 3, 0x08006A34: 3, 0x08004388: 2, 0x080043B4: 2}.get(t)
        if k is not None and r[k] is not None and CODE_END <= r[k] < ROM_BASE + len(rom) - 2:
            e = packed.frame_end(r[k])
            if e:
                add(r[k], e - r[k], "sprite")
    # palettes and copies
    for a, t, r in calls:
        if t == 0x08001084 and r[0] is not None and r[2]:
            add(r[0], r[2], "palette")
        elif t in (0x080505F0, 0x08050634) and r[0] is not None and r[1]:
            add(r[0], r[1], "palette")
        elif t == 0x08003078 and r[0] is not None and r[2]:
            # queues a copy {source, destination, size in bytes}, run later (0x08003078
            # stores the three arguments in a queue entry); destinations are VRAM
            add(r[0], r[2], "graphics")
        elif t == 0x080BFF98 and r[1] is not None and r[2]:
            add(r[1], r[2], "copy")
        elif t in (0x080BFA0C, 0x080BFA10) and r[0] is not None and r[2] is not None:
            size = cpuset_bytes(r[2]) if t == 0x080BFA10 else (r[2] & 0x1FFFFF) * 4
            add(r[0], size, "copy")
    return objs


def regions(rom):
    path = os.path.join(ROOT, "build", "callargs.json")
    if os.path.exists(path):
        calls = json.load(open(path))
    else:
        calls = callargs.collect(Rom.__new__(Rom), None)
    return [(a, size, kind) for a, (size, kind) in sorted(find(rom, calls).items())]


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("rom")
    args = ap.parse_args()
    rom = open(args.rom, "rb").read()
    c = collections.Counter()
    b = collections.Counter()
    for a, size, kind in regions(rom):
        c[kind] += 1
        b[kind] += size
    for k in c:
        print("%-8s %5d objects %8d bytes" % (k, c[k], b[k]))


if __name__ == "__main__":
    main()
