"""Classify every byte of a GBA ROM: header, code, literal pools, compressed streams, pointer
tables, padding, and what is still unknown.

It combines tools/codemap.py (the code) and tools/gbacomp.py (the BIOS-compressed streams that
something points at), and adds:
- pointer tables: runs of 3 or more aligned words that all hold ROM addresses;
- padding: runs of 16 or more 0x00 or 0xFF bytes.

Usage:
  py tools/rommap.py ROM.gba        writes build/rommap.json and prints a summary
"""

import argparse
import collections
import json
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gbacomp  # noqa: E402
import objects  # noqa: E402
import sound  # noqa: E402
import text  # noqa: E402

ROM_BASE = 0x08000000
KINDS = ["unknown", "header", "code", "literal", "switch", "compressed", "pointers", "padding",
         "text", "sound", "script", "palette", "copy", "tilemap", "graphics", "table"]


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("rom")
    ap.add_argument("--codemap", default="build/codemap.json")
    ap.add_argument("--streams", default="build/streams.json")
    ap.add_argument("--out", default="build/rommap.json")
    args = ap.parse_args()
    rom = open(args.rom, "rb").read()
    n = len(rom)
    kind = bytearray(n)  # index into KINDS

    def mark(a, size, k, only_unknown=True):
        o = a - ROM_BASE
        for i in range(max(o, 0), min(o + size, n)):
            if not only_unknown or kind[i] == 0:
                kind[i] = k

    mark(ROM_BASE, 0xC0, 1)
    cm = json.load(open(args.codemap))
    for a, _, size in cm["insns"]:
        mark(a, size, 2)
    for a in cm["lits"]:
        mark(a, 4, 3)
    for a, count in cm["tables"]:
        mark(a, 4 * count, 4, only_unknown=False)

    words = struct.unpack("<%dI" % (n // 4), rom)
    ptrs = set(w for w in words if ROM_BASE <= w < ROM_BASE + n)
    try:
        streams = json.load(open(args.streams))
    except FileNotFoundError:
        streams = gbacomp.scan(rom)
    used = [s for s in streams if s["addr"] in ptrs]
    for s in used:
        mark(s["addr"], s["packed"], 5)

    # formats read by a checked decoder (docs/formats/)
    known = text.regions(rom) + sound.regions(rom) + objects.regions(rom)
    for a, size, k in known:
        mark(a, size, KINDS.index(k.split(":")[0]))

    # tile maps (docs/formats/objects.md): a pointed-at object whose header (width-1,
    # height-1) gives a size that fills the space up to the next pointed-at address exactly
    # (or up to 3 bytes of zero padding)
    unknown_k = 0
    targets = sorted(set(w for i, w in enumerate(words)
                         if ROM_BASE <= w < ROM_BASE + n and kind[w - ROM_BASE] == unknown_k
                         and kind[i * 4] in (0, 2, 3, 6)))
    for j, t in enumerate(targets):
        o = t - ROM_BASE
        if o & 1:
            continue
        end = o
        while end < n and kind[end] == unknown_k:
            end += 1
        if j + 1 < len(targets):
            end = min(end, targets[j + 1] - ROM_BASE)
        size = 2 + 2 * (rom[o] + 1) * (rom[o + 1] + 1)
        e = o + size
        if e <= end and end - e < 4 and not any(rom[e:end]):
            mark(t, size, KINDS.index("tilemap"))

    # pointer tables
    i = 0
    tables = []
    while i < len(words):
        j = i
        while j < len(words) and ROM_BASE <= words[j] < ROM_BASE + n and kind[j * 4] == 0:
            j += 1
        if j - i >= 3:
            tables.append((ROM_BASE + i * 4, j - i))
            mark(ROM_BASE + i * 4, (j - i) * 4, 6)
        i = max(j, i + 1)

    # padding
    i = 0
    while i < n:
        if kind[i] == 0 and rom[i] in (0, 0xFF):
            j = i
            while j < n and kind[j] == 0 and rom[j] == rom[i]:
                j += 1
            if j - i >= 16:
                mark(ROM_BASE + i, j - i, 7)
            i = j
        else:
            i += 1

    # runs
    runs = []
    i = 0
    while i < n:
        j = i
        while j < n and kind[j] == kind[i]:
            j += 1
        runs.append([ROM_BASE + i, j - i, KINDS[kind[i]]])
        i = j
    total = collections.Counter()
    for _, size, k in runs:
        total[k] += size
    for k in KINDS:
        print("%-10s %9d bytes  %5.1f%%" % (k, total[k], 100.0 * total[k] / n))
    unk = sorted((r for r in runs if r[2] == "unknown"), key=lambda r: -r[1])
    print("largest unknown runs:")
    for a, size, _ in unk[:15]:
        print("  0x%08X %8d" % (a, size))
    json.dump({"runs": runs, "pointer_tables": tables, "streams": used,
               "code_block": cm.get("code_block")}, open(args.out, "w"))


if __name__ == "__main__":
    main()
