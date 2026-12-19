"""Battle effect data: frame lists and per-frame palettes.

Each battle effect is a task. The function that creates it (in 0x0804F000-0x0806B000) starts
the task with a task script (0x08004494, script in r0) and stores literals in the task object:
+0x48 a frame list, +0x4C..+0x58 the effect's data. The task script calls a handler each frame;
the handler steps the frame list with 0x080506E4 and uses the frame number it returns.

Frame lists (0x080506E4): 4-byte entries {s16 frame, u16 duration}; frame -1, -4, -5 or -6
ends the list, -2 loops to its start, -3 goes back one entry.

When the handler passes +0x4C (and +0x50) + frame * 1200 to 0x08050478, they hold one raw
30x20 tile map (1,200 bytes, no header) per frame.

When the handler passes +0x4C + frame * 32 to 0x08050634 (32 bytes to the palette buffer) or
to 0x080641C4 (8 words), +0x4C holds one 32-byte palette per frame: (highest frame + 1) * 32
bytes.

Usage:
  py tools/effects.py ROM.gba        list the effects found
"""

import re
import struct
import sys

import thumb

ROM_BASE = 0x08000000
CODE = (0x0804F000, 0x0806B000)
FRAME_STEP = 0x080506E4
START_TASK = 0x08004494
PALETTE_COPIES = (0x08050634, 0x080641C4)
RAW_MAPS = 0x08050478  # draws a raw 30x20 tile map (1,200 bytes) through 0x08066AFC/0x08066ACC
LIST_ENDS = (-1, -2, -4, -5, -6)


class Rom:
    def __init__(self, data):
        self.d = data

    def r16(self, a):
        return struct.unpack_from("<H", self.d, a - ROM_BASE)[0]

    def r32(self, a):
        return struct.unpack_from("<I", self.d, a - ROM_BASE)[0]


def disassemble(rom, lo, hi):
    r = Rom(rom)
    out, a = [], lo
    while a < hi:
        i = thumb.thumb(r.r16, a)
        out.append((a, i.text))
        a += i.size
    return out


def frame_list(rom, a):
    """(size in bytes, highest frame) of the frame list at a, or None."""
    o = a - ROM_BASE
    if o & 1 or not 0 <= o < len(rom) - 4:
        return None
    top = -1
    for step in range(512):
        if o + 4 * step + 4 > len(rom):
            return None
        f, dur = struct.unpack_from("<hH", rom, o + 4 * step)
        if f in LIST_ENDS:
            return (4 * step + 4, top) if step else None
        if f != -3:
            if not 0 <= f <= 0x3FF or not 1 <= dur <= 0x1000:
                return None
            top = max(top, f)
    return None


def find(rom):
    """Return a list of effects: {fn, script, handlers, fields {offset: literal}}."""
    r = Rom(rom)
    ins = disassemble(rom, *CODE)
    at = {a: k for k, (a, _) in enumerate(ins)}
    lit = re.compile(r"ldr (r\d), \[pc, #0x[0-9A-F]+\] ; =0x([0-9A-F]+)")
    store = re.compile(r"str (r\d), \[r\d, #0x(48|4C|50|54|58)\]")
    effects, cur, regs = [], None, {}
    for a, t in ins:
        if t.startswith("push") and "lr" in t:
            if cur and 0x48 in cur["fields"]:
                effects.append(cur)
            cur, regs = {"fn": a, "fields": {}, "script": None}, {}
            continue
        if cur is None:
            continue
        m = lit.match(t)
        if m:
            regs[m.group(1)] = r.r32(int(m.group(2), 16))
            continue
        m = store.match(t)
        if m and m.group(1) in regs:
            cur["fields"][int(m.group(2), 16)] = regs[m.group(1)]
        if t == "bl 0x%08X" % START_TASK and cur["script"] is None:
            cur["script"] = regs.get("r0")
    if cur and 0x48 in cur["fields"]:
        effects.append(cur)

    def handlers(s):
        out = []
        if not s or not ROM_BASE <= s < ROM_BASE + len(rom) - 8:
            return out
        for k in range(16):
            op, _, p = struct.unpack_from("<HHI", rom, s - ROM_BASE + 8 * k)
            if CODE[0] <= p < CODE[1] and p & 1:
                out.append(p & ~1)
            if op == 0:
                break
        return out

    def handler_kind(h):
        """'palettes' if the handler copies +0x4C + frame * 32 to the palettes, 'maps' if it
        draws +0x4C/+0x50 + frame * 1200 with RAW_MAPS, else None."""
        k = at.get(h)
        if k is None:
            return None
        seq = [t for _, t in ins[k:k + 40]]
        for j, t in enumerate(seq):
            if t == "bl 0x%08X" % FRAME_STEP:
                rest = seq[j + 1:j + 20]
                calls = [x for x in rest if x.startswith("bl ")]
                if not calls or not any("#0x4C]" in x for x in rest):
                    return None
                callee = int(calls[0][3:], 16)
                if (callee in PALETTE_COPIES
                        and any(x.endswith("#5") and x.startswith("lsls") for x in rest)):
                    return "palettes"
                # frame * 1200 as the compiler writes it: f*4+f, <<4, -f, <<4
                if callee == RAW_MAPS and sum(x.startswith("lsls") for x in rest) >= 3:
                    return "maps"
                return None
        return None

    for e in effects:
        e["handlers"] = handlers(e["script"])
        kinds = set(handler_kind(h) for h in e["handlers"])
        e["palettes"] = "palettes" in kinds
        e["maps"] = "maps" in kinds
    return effects


def regions(rom):
    regs = []
    for e in find(rom):
        fl = frame_list(rom, e["fields"][0x48])
        if not fl:
            continue
        regs.append((e["fields"][0x48], fl[0], "script: battle effect frame list"))
        pal = e["fields"].get(0x4C)
        if e["palettes"] and pal and fl[1] >= 0:
            regs.append((pal, 32 * (fl[1] + 1), "palette: battle effect palettes"))
        if e["maps"] and fl[1] >= 0:
            for f in (0x4C, 0x50):
                if f in e["fields"]:
                    regs.append((e["fields"][f], 1200 * (fl[1] + 1),
                                 "tilemap: battle effect 30x20 maps"))
    return regs


def main():
    rom = open(sys.argv[1], "rb").read()
    for e in find(rom):
        print("0x%08X script %s palettes %s %s" % (
            e["fn"], "0x%08X" % e["script"] if e["script"] else "-", e["palettes"],
            " ".join("+%02X=0x%08X" % kv for kv in sorted(e["fields"].items()))))
    print("%d bytes in %d regions" % (sum(s for _, s, _ in regions(rom)), len(regions(rom))))


if __name__ == "__main__":
    main()
