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
import bisect
import collections
import json
import math
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import effects  # noqa: E402
import events  # noqa: E402
import gbacomp  # noqa: E402
import objects  # noqa: E402
import rodata  # noqa: E402
import sound  # noqa: E402
import screens  # noqa: E402
import sprites  # noqa: E402
import tables as record_tables  # noqa: E402
import text  # noqa: E402

ROM_BASE = 0x08000000
KINDS = ["unknown", "header", "code", "literal", "switch", "compressed", "pointers", "padding",
         "text", "sound", "script", "palette", "copy", "tilemap", "graphics", "table", "unused", "event", "sprite"]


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
    # a stream counts when something points at it: a word of the ROM, or a word inside a
    # stream already counted once decompressed (animation scripts point at their sheets this
    # way); repeat until no new stream is reached
    by_addr = {s["addr"]: s for s in streams}
    used_set = set()
    inner = set()
    while True:
        new = [a for a in by_addr if a not in used_set and (a in ptrs or a in inner)]
        if not new:
            break
        for a in new:
            used_set.add(a)
            s = by_addr[a]
            fn = gbacomp.lz77 if s["kind"] == "lz77" else gbacomp.rle
            data, _ = fn(rom, a - ROM_BASE)
            for v in struct.unpack_from("<%dI" % (len(data) // 4), data):
                if ROM_BASE <= v < ROM_BASE + n:
                    inner.add(v)
    used = [by_addr[a] for a in sorted(used_set)]
    for s in used:
        mark(s["addr"], s["packed"], 5)
    ptrs |= inner

    # formats read by a checked decoder (docs/formats/)
    known = (text.regions(rom) + sound.regions(rom) + objects.regions(rom) + record_tables.regions(rom)
             + events.regions(rom) + sprites.regions(rom) + screens.regions(rom)
             + rodata.regions(rom))
    for a, size, k in known:
        mark(a, size, KINDS.index(k.split(":")[0]))

    # tile maps (docs/formats/objects.md): a pointed-at object whose header (width-1,
    # height-1) gives a size that fills the space up to the next pointed-at address exactly
    # (or up to 3 bytes of zero padding)
    unknown_k = 0
    targets = sorted(set(w for i, w in enumerate(words)
                         if ROM_BASE <= w < ROM_BASE + n and kind[w - ROM_BASE] == unknown_k
                         and kind[i * 4] in (0, 2, 3, 6))
                     | set(v for v in inner if kind[v - ROM_BASE] == unknown_k))
    for j, t in enumerate(targets):
        o = t - ROM_BASE
        if o & 1:
            continue
        end = o
        while end < n and kind[end] == unknown_k:
            end += 1
        if j + 1 < len(targets):
            end = min(end, targets[j + 1] - ROM_BASE)
        if (rom[o] + 1) * (rom[o + 1] + 1) < 4:
            continue  # too small to tell from other data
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

    # record lists cut up by a pointer table: when the targets of a pointer table (4 or more
    # distinct ones) split a stretch of unclassified bytes into pieces whose sizes share a
    # divisor of 4 or more (the record size) and are at most 4 KB, the stretch is a table of
    # records (e.g. 0x08B98908: 61 lists of 16-byte records that 0x080375B8 indexes). The last
    # piece runs to the next classified byte, at most as long as the longest other piece.
    weak = (0, 6, KINDS.index("tilemap"))
    cut = bytearray(n)  # bytes this pass has marked
    code_end = cm["code_block"][1] if cm.get("code_block") else ROM_BASE
    for a, count in tables:
        t = sorted(set(words[(a - ROM_BASE) // 4 + k] for k in range(count)))
        # (targets inside the table itself mark its end: 0x08B98908 points at itself)
        t = [x for x in t if code_end <= x < ROM_BASE + n and not a <= x < a + 4 * count]
        if len(t) < 4:
            continue
        diffs = [y - x for x, y in zip(t, t[1:])]
        g = 0
        for x in diffs:
            g = math.gcd(g, x)
        if g < 4 or max(diffs) > 4096:
            continue
        lo = t[0] - ROM_BASE
        e = t[-1] - ROM_BASE
        while e < n and kind[e] == 0 and e - (t[-1] - ROM_BASE) < max(diffs):
            e += 1
        if not all(k in weak or cut[i]
                                             for i, k in enumerate(kind[lo:e], lo)):
            continue
        mark(t[0], e - lo, KINDS.index("table"))
        cut[lo:e] = b"\x01" * (e - lo)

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

    # unused space: 0x08D00000-0x08E00000 repeats a 16 KB pattern (96% of the bytes equal 16 KB
    # later), mostly 0x00/0xFF with flipped bits, and nothing points into it. Elsewhere, runs of
    # 4 KB or more of unclassified bytes that match the same pattern (80%+ per 256 bytes) are
    # the same filler.
    pattern = rom[0xD04000:0xD08000]
    chunk = 256
    good = []
    for o in range(0, n, chunk):
        if any(kind[o:o + chunk]) and not all(k in (0, 7) for k in kind[o:o + chunk]):
            good.append(False)
            continue
        ref = pattern[o % 0x4000:o % 0x4000 + chunk]
        good.append(sum(1 for x, y in zip(rom[o:o + chunk], ref) if x == y) >= 0.8 * chunk)
    i = 0
    while i < len(good):
        j = i
        while j < len(good) and good[j]:
            j += 1
        if j - i >= 16:
            mark(ROM_BASE + i * chunk, (j - i) * chunk, KINDS.index("unused"), only_unknown=False)
        i = max(j, i + 1)

    # streams nothing points at, kept when they fill a whole unclassified run exactly (up to
    # 15 zero bytes of alignment): e.g. the two copies of a link-cable program at 0x08CF0F80 and
    # 0x08CFA4A0, which decompress to GBA start-up code
    for st in streams:
        o = st["addr"] - ROM_BASE
        e = o + st["packed"]
        if st["addr"] in used_set or kind[o] or (o and not kind[o - 1]):
            continue
        if any(kind[o:e]):
            continue
        f = e
        while f < n and not kind[f] and f - e < 16 and not rom[f]:
            f += 1
        if f < n and not kind[f]:
            continue
        mark(st["addr"], st["packed"], KINDS.index("compressed"))

    # more filler: runs of 1 KB or more of unclassified bytes where 90%+ of the bytes are
    # near 0x00 or 0xFF (at most 1 bit set or cleared) and that no code literal or pointer
    # table word points into. All of them sit after 0x08F00000, among the filler blocks.
    popcount = [bin(i).count("1") for i in range(256)]
    real = sorted(set(w for i, w in enumerate(words)
                      if ROM_BASE <= w < ROM_BASE + n and kind[i * 4] in (3, 6)))
    i = 0
    while i < n:
        if kind[i]:
            i += 1
            continue
        j = i
        while j < n and not kind[j]:
            j += 1
        k = bisect.bisect_left(real, ROM_BASE + i)
        pointed = k < len(real) and real[k] < ROM_BASE + j
        if j - i >= 1024 and not pointed:
            near = sum(1 for b in rom[i:j] if popcount[b] >= 7 or popcount[b] <= 1)
            if near >= 0.9 * (j - i):
                mark(ROM_BASE + i, j - i, KINDS.index("unused"))
        # the same filler with more bits flipped: after 0x08F00000, unreferenced runs of 256+
        # bytes that differ from the 16 KB pattern by under 2.5 bits per byte on average (real
        # data, packed or not, is near 4)
        if (j - i >= 256 and not pointed and i >= 0xF00000 and not kind[i]
                and sum(popcount[b ^ pattern[o % 0x4000]] for o, b in enumerate(rom[i:j], i))
                < 2.5 * (j - i)):
            mark(ROM_BASE + i, j - i, KINDS.index("unused"))
        i = j

    # streams nothing points at that do not fill their run (most are 30x20 tile maps or whole
    # tile sheets, e.g. 0x082B92F4): kept when the whole stream lies in unclassified bytes, is
    # 128+ bytes long and really compresses (packed <= 90% of the unpacked size). Bytes that
    # are not a stream but happen to decode (zero-heavy tiles) come out as mostly literals,
    # longer than their unpacked size.
    for st in streams:
        o = st["addr"] - ROM_BASE
        e = o + st["packed"]
        if (st["addr"] in used_set or st["packed"] < 128 or st["packed"] > 0.9 * st["size"]
                or any(kind[o:e])):
            continue
        mark(st["addr"], st["packed"], KINDS.index("compressed"))

    # tile maps nothing points at (mostly 30x20 screens, 1,204 bytes): kept when one or more of
    # them, each header (width-1, height-1) followed by its entries, fill a whole unclassified
    # run of 64+ bytes exactly (up to 3 zero bytes of alignment between and after them)
    tilemap_k = KINDS.index("tilemap")

    def tilemap_chain(o, e):
        p, maps = o, []
        while True:
            q = p
            while q < e and q - p < 4 and q & 3 and not rom[q]:
                q += 1
            if e - q <= 3 and not any(rom[q:e]):
                return maps
            w, h = rom[q] + 1, rom[q + 1] + 1
            if not 2 <= w <= 64 or not 2 <= h <= 64 or q + 2 + 2 * w * h > e:
                return None
            maps.append((q, 2 + 2 * w * h))
            p = q + 2 + 2 * w * h

    i = 0
    while i < n:
        if kind[i]:
            i += 1
            continue
        j = i
        while j < n and not kind[j]:
            j += 1
        if j - i >= 64:
            for st in sorted({i, (i + 1) & ~1, (i + 3) & ~3}):
                maps = tilemap_chain(st, j)
                if maps:
                    for q, size in maps:
                        mark(ROM_BASE + q, size, tilemap_k)
                    break
        i = j

    # battle effects (tools/effects.py): frame lists, one palette or one raw 30x20 tile map per
    # frame; a data block is kept only if it does not run into another object
    pad_k = KINDS.index("padding")
    for a, size, k in effects.regions(rom):
        o = a - ROM_BASE
        own = KINDS.index(k.split(":")[0])
        if not k.startswith("script") and any(x not in (0, pad_k, own) for x in kind[o:o + size]):
            continue
        mark(a, size, own)

    # frame lists also passed in other ways: the literals of the effect code that read as one
    for lit in cm["lits"]:
        if effects.CODE[0] <= lit < effects.CODE[1]:
            t = words[(lit - ROM_BASE) // 4]
            if code_end <= t < ROM_BASE + n and kind[t - ROM_BASE] == 0:
                fl = effects.frame_list(rom, t)
                if fl:
                    mark(t, fl[0], KINDS.index("script"))

    def gaps(min_size=1):
        """Unclassified runs (start, end), as offsets."""
        i = 0
        while i < n:
            if kind[i]:
                i += 1
                continue
            j = i
            while j < n and not kind[j]:
                j += 1
            if j - i >= min_size:
                yield i, j
            i = j

    def fill_chain(size_of, next_to, k, min_size=1):
        """Mark the gaps next to an object of kind next_to that objects read by size_of
        (address -> size or None) fill exactly, up to 3 bytes, and that are not all zero."""
        for i, j in list(gaps(min_size)):
            if not ((i and kind[i - 1] == next_to) or (j < n and kind[j] == next_to)):
                continue
            if not any(rom[i:j]):
                continue
            p, found = i, []
            while p < j:
                f = size_of(ROM_BASE + p)
                if not f or p + f > j:
                    break
                found.append((p, f))
                p += f
            if found and j - p <= 3:
                for q, f in found:
                    mark(ROM_BASE + q, f, k)

    # sprite frames no script shows (docs/formats/sprites.md), and task scripts nothing points
    # at (objects.py): gaps next to the same kind of object that they fill exactly
    fill_chain(sprites.Sprites(rom).frame, KINDS.index("sprite"), KINDS.index("sprite"))
    fill_chain(lambda a: objects.script_size(rom, a), KINDS.index("script"),
               KINDS.index("script"), 16)

    # compact sprite animations nothing points at: any 4-aligned start inside a gap where the
    # strict reader (sprites.Packed: every frame, script and frame number checked) reads an
    # animation of 64+ bytes that stays inside the gap
    packed = sprites.Packed(rom)
    for i, j in list(gaps(64)):
        p = (i + 3) & ~3
        while p + 8 <= j:
            size = packed.read(ROM_BASE + p)
            if size and size >= 64 and p + size <= j:
                mark(ROM_BASE + p, size, KINDS.index("sprite"))
                p = (p + size + 3) & ~3
                continue
            p += 4

    # records half read: unclassified pieces of one size (64 bytes at most) that come back at a
    # constant period between pointer runs, 3+ times, are the other fields of the records
    def run_list():
        out, i = [], 0
        while i < n:
            j = i
            while j < n and kind[j] == kind[i]:
                j += 1
            out.append((i, j - i, kind[i]))
            i = j
        return out

    rl = run_list()
    ptr_k = KINDS.index("pointers")
    i = 0
    while i + 2 < len(rl):
        o, size, k = rl[i]
        if k or size > 64 or rl[i + 1][2] != ptr_k:
            i += 1
            continue
        period = rl[i + 2][0] - o
        j = i
        while (j + 2 < len(rl) and rl[j][2] == 0 and rl[j][1] == size and rl[j + 1][2] == ptr_k
               and rl[j + 2][0] - rl[j][0] == period):
            j += 2
        if (j - i) // 2 >= 3:
            for q in range(i, j, 2):
                mark(ROM_BASE + rl[q][0], size, KINDS.index("table"))
            i = j
        else:
            i += 1

    # voice group entries past the highest one a song uses (sound.py reads up to that one):
    # 12-byte entries {type, key, ..., address or square wave settings, ADSR} that fill a gap
    # next to sound data exactly. Types with a sample or a sub-table need a ROM address.
    def voice_entry(a):
        o = a - ROM_BASE
        if o + 12 > n:
            return None
        t = rom[o]
        ptr = struct.unpack_from("<I", rom, o + 4)[0]
        if t in (0x00, 0x08, 0x10, 0x18, 0x03, 0x0B, 0x40, 0x80):
            return 12 if ROM_BASE <= ptr < ROM_BASE + n else None
        if t in (0x01, 0x02, 0x04, 0x09, 0x0A, 0x0C):
            return 12
        return None

    fill_chain(voice_entry, KINDS.index("sound"), KINDS.index("sound"), 12)

    # palettes nothing points at: a gap of whole 32-byte palettes between two graphics objects
    # (packed graphics, palette, tiles, tile map or padding on both sides), every colour with
    # bit 15 clear and at least 4 different colours. Odd bytes have bit 7 clear once in two;
    # 16 colours in a row with it clear happen by chance once in 65,536.
    gfx = set(KINDS.index(k) for k in ("compressed", "palette", "graphics", "tilemap",
                                       "padding", "unused"))
    for i, j in list(gaps(32)):
        if i & 1 or (j - i) % 32 or not i or j >= n:
            continue
        if kind[i - 1] not in gfx or kind[j] not in gfx:
            continue
        cols = struct.unpack_from("<%dH" % ((j - i) // 2), rom, i)
        if any(c & 0x8000 for c in cols) or len(set(cols)) < 4:
            continue
        mark(ROM_BASE + i, j - i, KINDS.index("palette"))

    # Thumb-to-ARM veneers: bx pc, nop (0x46C0), then an ARM branch (0xEAxxxxxx); the code map
    # only follows the bx pc
    code_k = KINDS.index("code")
    for o in range(0, code_end - ROM_BASE, 4):
        if (rom[o:o + 4] == b"\x78\x47\xc0\x46" and rom[o + 7] == 0xEA
                and kind[o] == code_k and not kind[o + 2]):
            mark(ROM_BASE + o + 2, 6, code_k)

    # address lists: a gap of 16+ bytes whose words (from the first 4-byte boundary, up to 3
    # bytes left over) are all EWRAM, IWRAM or ROM addresses, at least half of them RAM ones
    # (e.g. 0x080C5830, 0x080C5CC8: lists of variable addresses nothing reads)
    def is_addr(v):
        return (0x02000000 <= v < 0x02040000 or 0x03000000 <= v < 0x03008000
                or ROM_BASE <= v < ROM_BASE + n)

    for i, j in list(gaps(16)):
        p = (i + 3) & ~3
        cnt = (j - p) // 4
        if cnt < 4 or any(rom[p + 4 * cnt:j]) or any(rom[i:p]):
            continue
        ws = struct.unpack_from("<%dI" % cnt, rom, p)
        if all(is_addr(v) for v in ws) and 2 * sum(v < ROM_BASE for v in ws) >= cnt:
            mark(ROM_BASE + i, j - i, KINDS.index("pointers"))

    # list ends: one zero word between two pointer runs ends the pointer list before it (e.g.
    # the lists at 0x08CE6980-0x08CE6A14)
    ptr_k = KINDS.index("pointers")
    for i, j in list(gaps(4)):
        if (j - i == 4 and not i & 3 and not any(rom[i:j]) and i >= 4 and j < n
                and kind[i - 1] == ptr_k and kind[j] == ptr_k):
            mark(ROM_BASE + i, 4, ptr_k)

    # alignment: 1-3 zero bytes between two known objects, ending on a 4-byte boundary
    i = 0
    while i < n:
        if kind[i]:
            i += 1
            continue
        j = i
        while j < n and not kind[j]:
            j += 1
        if j - i <= 3 and not j & 3 and j < n and not any(rom[i:j]):
            mark(ROM_BASE + i, j - i, KINDS.index("padding"))
        i = j

    # objects identified one by one from their reading code (tools/found.txt) take precedence
    # over the guesses of the pointer-run and padding rules: tile map entries such as 0x0854
    # read as 0x08540854 pointers, zero colours and pixel rows read as padding
    weak_k = (KINDS.index("pointers"), KINDS.index("padding"))
    for a, size, k in rodata.found():
        o, kk = a - ROM_BASE, KINDS.index(k.split(":")[0])
        for i in range(max(o, 0), min(o + size, n)):
            if kind[i] in weak_k:
                kind[i] = kk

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
