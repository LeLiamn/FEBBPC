"""Fixed-size data blocks whose address and size come from the code that reads them.

Each entry says how it was found (the reading code). Only blocks whose size is certain go here;
see docs/rommap.md.

Usage:
  py tools/rodata.py ROM.gba      list the blocks
"""

import os
import sys

ROM_BASE = 0x08000000

BLOCKS = [
    # build stamp strings passed to 0x08004F70 by 0x08000B36 (date, then a name)
    (0x080C57E0, 25, "text: build stamp"),
    (0x080C57FC, 9, "text: build stamp"),
    # 0x08004DEC: 0x080C5EA4 + 128 * icon, 128 bytes (2x2 tiles, 4 bpp) copied to VRAM;
    # the 192 icons end where their palettes start
    (0x080C5EA4, 192 * 128, "graphics: icons"),
    # 0x08004D2C loads 0x40 bytes (two palettes) from 0x080CBEA4, 0x08004D44 one of them
    (0x080CBEA4, 0x40, "palette: icons"),
    # sine table: 320 signed 16-bit values (4096 = 1.0), a full turn plus a quarter so that
    # 0x080C5AC8 (= +0x80, 64 entries on) reads as a cosine table
    (0x080C5A48, 320 * 2, "table: sine"),
    # the record at the end address of the table 0x08CE4D28 (0x0801B558 loads that address)
    (0x08CE5378, 16, "table: records (16 bytes, chapter, text)"),
    # four RAM buffer addresses (0x02020140, 0x02020940, 0x02021140, 0x02021340), each loaded on
    # its own by the code at 0x080ABEEC-0x080AC2A8
    (0x08CE5480, 16, "table: RAM addresses"),
    # the link cable program: 0x08043348 stores its start (0x08CF0CD0) and its size (the C library
    # data address 0x08CF634C minus the start) before sending it. It is a whole GBA program: a
    # cartridge header (title "FIREEMBLEM6", code AFEJ), ARM start-up code, and the packed
    # program at 0x08CF0F80
    (0x08CF0CD0, 0x08CF634C - 0x08CF0CD0, "copy: link cable program"),
    # a stale copy of 0x08CF0CD0-0x08CF6A94 (link cable program and C library data), linked
    # 0x9520 bytes later: every word equals the first copy's or the first copy's + 0x9520, except
    # a few in the re-entrancy structure. Nothing points at it.
    (0x08CFA1F0, 0x08CFFFB4 - 0x08CFA1F0, "unused: stale copy of 0x08CF0CD0-0x08CF6A94"),
    # C library data used by the library code at 0x080C0000-0x080C4000 (malloc and friends):
    # 0x080C00C4 and others load 0x08CF6638, a pointer to the re-entrancy structure at
    # 0x08CF634C (also loaded at 0x080433E4); 0x08CF6650 is the malloc state: 128 bin heads
    # that point 8 bytes back at themselves, then the trim threshold (0x20000), the top pad
    # (0), the initial break (-1) and the statistics, up to 0x08CF6A94
    (0x08CF634C, 0x08CF6A94 - 0x08CF634C, "table: C library data"),
    # a leftover program, not part of the game: ARM branch vectors at its start, Thumb and ARM
    # code, and 188 words pointing into 0x09FE0000-0x09FEFFFF (where it was linked; this ROM
    # ends at 0x08FFFFFF). Nothing in the game points at it; it ends with the last such word.
    (0x08FE0000, 0x3090, "unused: leftover program linked at 0x09FE0000"),
]


FOUND = os.path.join(os.path.dirname(os.path.abspath(__file__)), "found.txt")


def found():
    """The objects of tools/found.txt: (address, size, kind)."""
    out = []
    for line in open(FOUND, encoding="utf-8"):
        if line.startswith("#") or not line.strip():
            continue
        addr, size, rest = line.split(" ", 2)
        out.append((int(addr, 16), int(size), rest.split(" | evidence:")[0].strip()))
    return out


def regions(rom):
    return list(BLOCKS) + found()


def main():
    rom = open(sys.argv[1], "rb").read()
    for a, size, kind in regions(rom):
        print("0x%08X %6d  %s" % (a, size, kind))


if __name__ == "__main__":
    main()
