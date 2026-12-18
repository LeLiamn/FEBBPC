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


def regions(rom):
    return read(rom)[1]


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
