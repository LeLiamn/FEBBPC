"""The game's record tables (USA): characters, classes, items, and their sub-records.

How they were found (docs/formats/tables.md):
- tools/callargs-style scan of the code for "movs rX, #stride; muls" next to a table literal
  gave the strides (52 at 0x08BDCE4C, used as (id - 1) * 52; 84 at 0x08BE015C, used as id * 84);
- a scan of the data for a byte field that counts 1, 2, 3... every <stride> bytes gave the
  counts (253 and 99 records), and found a third table of 36-byte records right after them;
- the first 16-bit field of each record is a text number (tools/text.py): character names
  ("Eliwood", "Hector"...), class names ("Lord"...), item names ("Iron sword"...). That is what
  the neutral names "characters", "classes" and "items" rest on.
- Pointer fields were found by collecting, per field offset, the values that are ROM addresses
  and the spacing between them (65-byte arrays, 12- and 24-byte records), and the formats of
  the lists by reading them (4-byte entries ending with four zero bytes; byte lists ending with
  zero).

Usage:
  py tools/tables.py ROM.gba        write extracted/<release>/tables/*.json
"""

import argparse
import hashlib
import json
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import text  # noqa: E402

ROM_BASE = 0x08000000
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RELEASES = {"c735fdbb9e8abe19e0c6a44708df19acc962e204": "us"}

# name: (address of the first record, record size, count, first id, text fields,
#        pointer fields {offset: sub-object kind})
TABLES = {
    "characters": (0x08BDCE4C, 52, 253, 1, {0x00: "name", 0x02: "description"},
                   {0x2C: "record24"}),
    "classes": (0x08BE01B0, 84, 99, 1, {0x00: "name", 0x02: "description"},
                {0x34: "list4", 0x38: "terrain", 0x3C: "terrain", 0x40: "terrain",
                 0x44: "terrain", 0x48: "terrain", 0x4C: "terrain", 0x50: "terrain"}),
    "items": (0x08BE222C, 36, 159, 0, {0x00: "name", 0x02: "description"},
              {0x0C: "record12", 0x10: "bytelist"}),
}


def u32(rom, a):
    return struct.unpack_from("<I", rom, a - ROM_BASE)[0]


def sub_size(rom, a, kind):
    o = a - ROM_BASE
    if kind == "terrain":
        return 65
    if kind == "record12":
        return 12
    if kind == "record24":
        return 24
    if kind == "bytelist":
        n = 0
        while rom[o + n]:
            n += 1
        return n + 1
    if kind == "list4":
        n = 0
        while rom[o + n:o + n + 4] != b"\0\0\0\0":
            n += 4
        return n + 4
    raise ValueError(kind)


def read(rom):
    """Return {table: [records]} and [(address, size, kind)] regions."""
    out = {}
    regions = []
    for name, (base, size, count, first, texts, ptrs) in TABLES.items():
        regions.append((base, size * count, "table: " + name))
        recs = []
        for i in range(count):
            a = base + size * i
            raw = rom[a - ROM_BASE:a - ROM_BASE + size]
            rec = {"id": first + i, "address": "0x%08X" % a, "raw": raw.hex()}
            for off, field in texts.items():
                rec[field + "_text"] = struct.unpack_from("<H", raw, off)[0]
            for off, kind in ptrs.items():
                p = u32(rom, a + off)
                if ROM_BASE <= p < ROM_BASE + len(rom):
                    n = sub_size(rom, p, kind)
                    regions.append((p, n, "table: %s %s" % (name, kind)))
                    rec["ptr_%02X" % off] = "0x%08X" % p
            recs.append(rec)
        out[name] = recs
    return out, regions


# Chapters: 67 records of 152 bytes at 0x08C9A200 (getter 0x08031574: id * 0x98). Fields
# +0x70/+0x72 and +0x74/+0x76 are title texts, +0x8C/+0x8E objective texts. Bytes at +4..+0xB
# and +0x78 index the asset table at 0x08C9C9C8 (getters 0x08031584, 0x080315A0, 0x080315BC
# and the map loader 0x080191D4).
CHAPTERS = (0x08C9A200, 152, 67)
ASSETS = 0x08C9C9C8


def cstring_size(rom, a):
    o = a - ROM_BASE
    n = rom.index(b"\0", o) - o + 1
    return (n + 3) & ~3


def chapter_regions(rom):
    base, size, count = CHAPTERS
    regs = [(base, size * count, "table: chapters")]
    anim_tables = set()

    def asset(i, field):
        k = rom[base + size * i + field - ROM_BASE]
        return u32(rom, ASSETS + 4 * k)

    for i in range(count):
        a = base + size * i
        name = u32(rom, a)
        regs.append((name, cstring_size(rom, name), "table: chapter debug name"))
        # +6: map palettes, 0x140 bytes copied to palette offset 0xC0 (0x08019214)
        regs.append((asset(i, 6), 0x140, "palette: chapter map"))
        # +9: tile animations, 8-byte entries (duration, size, tiles) ending with a zero entry
        t = asset(i, 9)
        if t:
            anim_tables.add(t)
        # +0xA: palette animations, 8-byte entries (colours, duration, count, first) ending
        # with a zero entry
        t = asset(i, 0xA)
        if t:
            p = t
            while u32(rom, p):
                n = rom[p + 5 - ROM_BASE]
                regs.append((u32(rom, p), 2 * n, "palette: map palette animation"))
                p += 8
            regs.append((t, p + 8 - t, "table: map palette animations"))
        # +0xB: map changes, 12-byte records (id, x, y, width, height, tiles) ending with id 0xFF
        t = asset(i, 0xB)
        if t:
            p = t
            while rom[p - ROM_BASE] != 0xFF:
                w, h = rom[p + 3 - ROM_BASE], rom[p + 4 - ROM_BASE]
                tiles = u32(rom, p + 8)
                if tiles:
                    regs.append((tiles, 2 * w * h, "tilemap: map change"))
                p += 12
            regs.append((t, p + 12 - t, "table: map changes"))
    # Tile animation tables. Unused ones of the same format sit right after the used ones (e.g.
    # 0x08B95E90, 0x08B95F18): after each table, try to read another one.
    done = set()
    todo = sorted(anim_tables)
    while todo:
        t = todo.pop()
        if t in done:
            continue
        done.add(t)
        end = tile_anim_end(rom, t)
        if end is None:
            continue
        kind = "table: map tile animations" + ("" if t in anim_tables else " (unused)")
        regs.append((t, end - t, kind))
        p = t
        while p + 8 < end:
            n = struct.unpack_from("<H", rom, p + 2 - ROM_BASE)[0]
            regs.append((u32(rom, p + 4), n, "graphics: map tile animation"))
            p += 8
        if end not in anim_tables and tile_anim_end(rom, end, strict=True):
            todo.append(end)
    regs.append((ASSETS, 4 * 298, "table: chapter assets"))
    return regs


def tile_anim_end(rom, t, strict=False):
    """End of a tile animation table at t (entries: u16 duration, u16 size, tiles; a zero entry
    ends it), or None. strict: at least 2 entries, durations and sizes non-zero, sizes a whole
    number of tiles, tiles 4-aligned in ROM."""
    p = t
    while u32(rom, p + 4):
        if strict:
            d, n = struct.unpack_from("<HH", rom, p - ROM_BASE)
            g = u32(rom, p + 4)
            if not d or not n or n % 32 or g & 3 or not ROM_BASE <= g < ROM_BASE + len(rom):
                return None
        p += 8
        if p - t > 0x800:
            return None
    if strict and (p - t < 16 or u32(rom, p)):
        return None
    return p + 8


# battle tables with a debug name (12 bytes) per record, after an 8-byte header (record count,
# then a size); the stride is in the code that indexes them:
#   0x08E00008 x32 (0x08054A8C: lsls #5) battle animations: +0xC table of 12 section offsets
#     (0x60 bytes with the zero words after them), +0x10..+0x1C LZ77 streams
#   0x08FC0008 x24 (0x0804D0B8: x3, lsls #3) battle backgrounds: +0xC LZ77 tiles, +0x10
#     32-byte palette
#   0x08FD8008 x16 (0x08054C3C: lsls #4) battle palettes per character: +0xC LZ77 stream
NAMED = [
    (0x08E00008, 32, {0xC: 0x60}),
    (0x08FC0008, 24, {0x10: 0x20}),
    (0x08FD8008, 16, {}),
]


def named_regions(rom):
    regs = []
    for base, stride, subs in NAMED:
        count = u32(rom, base - 8)
        regs.append((base - 8, 8 + stride * count, "table: battle (named records)"))
        for i in range(count):
            for field, size in subs.items():
                regs.append((u32(rom, base + stride * i + field), size, "table: battle sub-record"))
    return regs


# Portraits: 0x08006B20 returns 0x08C96584 + 28 * id. Id 0 is not a record (the bytes there
# belong to what comes before), ids 1-228 are. Each record:
#   +0x00 LZ77 portrait tiles (or 0)   +0x04 LZ77 mini portrait (or 0)
#   +0x08 32-byte palette              +0x0C 0x600 bytes of raw tiles: mouth and eye frames (or 0)
#   +0x10 LZ77 class card image, used when +0x00 is 0
#   +0x14 four bytes (mouth x, y, eye x, y)   +0x18 u32 flags
PORTRAITS = (0x08C96584, 28, 229)
MOUTH_SIZE = 0x600


def portrait_regions(rom):
    base, stride, count = PORTRAITS
    regs = [(base + stride, stride * (count - 1), "table: portraits")]
    for i in range(1, count):
        r = base + stride * i
        regs.append((u32(rom, r + 8), 32, "palette: portrait"))
        if u32(rom, r + 12):
            regs.append((u32(rom, r + 12), MOUTH_SIZE, "graphics: portrait mouth frames"))
    return regs


# A debug table nothing points at: 253 records (as many as characters) of 12 bytes
# {number, class name, character name}, the names being ASCII strings ("FIGHTER", "ELIWOD"),
# 4-byte aligned, at 0x083B7F4C-0x083B8A88. Before it, 0x08C97E90-0x08C97F3C holds class lists
# (bytes ending with 0): items point at some (+0x10), a pointer table in the code at
# 0x08027500 at others.
DEBUG_NAMES = (0x08C97F3C, 12, 253)
CLASS_LISTS = (0x08C97E90, 0x08C97F3C)


def debug_regions(rom):
    base, stride, count = DEBUG_NAMES
    regs = [(base, stride * count, "table: debug unit names")]
    for i in range(count):
        for f in (4, 8):
            a = u32(rom, base + stride * i + f)
            regs.append((a, (cstring_size(rom, a) + 3) & ~3, "text: debug name"))
    a, end = CLASS_LISTS
    while a < end:
        n = sub_size(rom, a, "bytelist")
        regs.append((a, min(n, end - a), "table: class list"))
        a += n
    return regs


# Record tables read by a loop in the code: (address, record size, count or end rule, kind).
# The end rule ("u16", v) or ("u8", v) ends the table with the record whose first field is v,
# that record included; ("u8", v, offset) looks at the byte at that offset instead.
#   0x08C99700: 0x08024D76 masks the index with 0x7F and loads record * 8: {u16, u16, LZ77}; 88
#     records with a valid stream
#   0x08C999C0: 0x0806B9C8 walks 16-byte records until a first u16 of 0xFFFF
#   0x08C9A1C0: 0x0802699C walks 8-byte records until a first byte of 0
LOOPED = [
    (0x08C99700, 8, 88, "table: records (8 bytes, stream)"),
    (0x08C999C0, 16, ("u16", 0xFFFF), "table: records (16 bytes)"),
    (0x08C9A1C0, 8, ("u8", 0), "table: records (8 bytes)"),
    # quote tables (unit, chapter or 0x43 for any, ..., text): 0x08079320 and 0x080793B0
    # walk 12-byte records, 0x08079368 16-byte ones, until a first byte of 0; 0x080792EC walks
    # 16-byte records until a byte of 0 at +1; 0x08078A98 20-byte records until a first 0
    (0x08C9EAF4, 12, ("u8", 0), "table: quotes"),
    (0x08C9F130, 12, ("u8", 0), "table: quotes"),
    (0x08C9F16C, 12, ("u8", 0), "table: quotes"),
    (0x08C9F22C, 12, ("u8", 0), "table: quotes"),
    (0x08C9F2EC, 16, ("u8", 0), "table: quotes"),
    (0x08C9EDA0, 16, ("u8", 0, 1), "table: quotes"),
    (0x08C9F9F4, 20, ("u8", 0), "table: quotes"),
    # 0x0801B52C walks 16-byte records from 0x08CE4D28 up to the end address 0x08CE5378, where
    # a record of -1 stops the other readers
    (0x08CE4D28, 16, ("u32", 0xFFFFFFFF), "table: records (16 bytes, chapter, text)"),
    # 0x080AB494 walks words from 0x08CE538C until a negative one (0x080AC398 loads the word
    # before them)
    (0x08CE5388, 4, ("u32", 0xFFFFFFFF), "table: word list"),
]


# Menus: the code passes the address of a 36-byte menu record (0x0801B8D0 loads 0x08B95848,
# 0x08027AE4 0x08B958FC...); +8 points at its list of 36-byte commands. All 21 menu records sit
# at 0x08B95824 + 36 * k, and every command list they point at starts at 0x08B94600 + 36 * k:
# 129 command records up to the first menu.
MENUS = [(0x08B94600, 36, 129, "table: menu commands"), (0x08B95824, 36, 21, "table: menus")]


# Scene records: 8 rows of 44 bytes at 0x08CEED60 (read at 0x080BA054 and 0x080BA2B8): 7 LZ77
# streams, then 4 tile maps with a header (width-1, height-1), each 0x204 bytes apart.
SCENE_ROWS = (0x08CEED60, 44, 8)


def scene_regions(rom):
    base, stride, count = SCENE_ROWS
    regs = []
    for r in range(count):
        for f in range(7, 11):
            a = u32(rom, base + stride * r + 4 * f)
            if a:
                o = a - ROM_BASE
                regs.append((a, 2 + 2 * (rom[o] + 1) * (rom[o + 1] + 1), "tilemap: scene"))
    return regs


def looped_regions(rom):
    regs = [(base, stride * count, kind) for base, stride, count, kind in MENUS]
    for base, stride, count, kind in LOOPED:
        if isinstance(count, tuple):
            fmt, end = count[:2]
            field = count[2] if len(count) > 2 else 0
            n = 0
            code = {"u8": "<B", "u16": "<H", "u32": "<I"}[fmt]
            while struct.unpack_from(code, rom, base + stride * n + field - ROM_BASE)[0] != end:
                n += 1
            count = n + 1
        regs.append((base, stride * count, kind))
    return regs


def regions(rom):
    return (read(rom)[1] + chapter_regions(rom) + named_regions(rom) + portrait_regions(rom)
            + debug_regions(rom) + looped_regions(rom) + scene_regions(rom))


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("rom")
    args = ap.parse_args()
    rom = open(args.rom, "rb").read()
    release = RELEASES.get(hashlib.sha1(rom).hexdigest())
    if release is None:
        sys.exit("unknown dump: only verified releases are read")
    tables, regs = read(rom)
    t = text.Text(rom)
    out_dir = os.path.join(ROOT, "extracted", release, "tables")
    os.makedirs(out_dir, exist_ok=True)
    for name, recs in tables.items():
        for r in recs:
            for k in list(r):
                if k.endswith("_text") and r[k] < t.count:
                    r[k[:-5]] = text.show(t.string(r[k])[0])
        with open(os.path.join(out_dir, name + ".json"), "w", encoding="utf-8") as f:
            json.dump(recs, f, indent=1, ensure_ascii=False)
        print("%-10s %4d records" % (name, len(recs)))
    print("%d bytes in %d regions" % (sum(s for _, s, _ in regs), len(regs)))


if __name__ == "__main__":
    main()
