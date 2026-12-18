"""Find the code in a GBA ROM by following the control flow (recursive descent).

Seeds: the entry point (ARM), and every word in the ROM that holds an odd ROM address (on the
ARMv4T an odd address means "Thumb code here"). From each seed, instructions are followed through
branches, calls (BL), and "ldr rX, =addr / bx rX" pairs. A seed whose code runs into an invalid
instruction, or into bytes already known as compressed data, is dropped.

Thumb switch tables ("mov pc, rX" fed by a table of addresses right after the code) are read
with their bound from the "cmp rX, #N" before them.

Usage:
  py tools/codemap.py ROM.gba [--streams build/streams.json] [--out build/codemap.json]
"""

import argparse
import bisect
import json
import struct
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from thumb import Rom, thumb, arm, ROM_BASE


class Mapper:
    def __init__(self, rom, blocked):
        self.rom = rom
        self.blocked = blocked  # sorted [(start, end)] of bytes that are not code
        self.bstarts = [b[0] for b in blocked]
        self.owner = {}  # instruction address -> (mode, size)
        self.lits = set()  # addresses of literal-pool words
        self.funcs = {}  # entry -> mode
        self.tables = []  # (addr, count)

    def is_blocked(self, a):
        i = bisect.bisect_right(self.bstarts, a) - 1
        return i >= 0 and self.blocked[i][1] > a

    def trace(self, entry, mode):
        """Follow the code from entry. Return (insns, lits, calls, tables) or None if invalid.

        A Thumb BL to a near address that is not a function start (no "push") is the compiler's
        long branch inside a function: the code after it may be a literal pool, so that path is
        "soft" and is dropped alone if it turns out invalid."""
        res = self.walk([entry], mode, {}, set())
        if res is None:
            return None
        seen, lits, calls, tables, soft = res
        while soft:
            a = soft.pop()
            if a in seen:
                continue
            r = self.walk([a], mode, seen, lits)
            if r is None:
                continue
            s2, l2, c2, t2, soft2 = r
            if any(l in seen for l in l2) or any(x in lits for x in s2):
                continue
            seen.update(s2)
            lits |= l2
            calls += c2
            tables += t2
            soft += soft2
        return seen, lits, calls, tables

    def walk(self, starts, mode, base_seen, base_lits):
        seen = {}
        lits = set()
        calls = []
        tables = []
        soft = []
        work = list(starts)
        while work:
            a = work.pop()
            while True:
                if a in seen or a in base_seen or a in self.owner:
                    if a in self.owner and self.owner[a][0] != mode:
                        self.why = (1, hex(a)); return None
                    break
                if (not self.rom.inside(a) or self.is_blocked(a) or a in self.lits or a in lits
                        or a in base_lits):
                    self.why = (2, hex(a)); return None
                try:
                    ins = thumb(self.rom.r16, a) if mode == "thumb" else arm(self.rom.r32, a)
                except struct.error:
                    self.why = (3, hex(a)); return None
                if ins.flow == "bad":
                    self.why = (4, hex(a)); return None
                seen[a] = (mode, ins.size)
                if ins.lit is not None:
                    if not self.rom.inside(ins.lit):
                        self.why = (5, hex(a)); return None
                    lits.add(ins.lit)
                f = ins.flow
                if mode == "arm" and (ins.raw & 0x0FFF0000) == 0x028F0000:
                    # add rX, pc, #imm: the address of more ARM code (handlers set up at runtime)
                    v, rot = ins.raw & 0xFF, ((ins.raw >> 8) & 15) * 2
                    v = ((v >> rot) | (v << (32 - rot))) & 0xFFFFFFFF if rot else v
                    calls.append((a + 8 + v, "arm"))
                if f == "call":
                    t = ins.target
                    if mode == "thumb" and abs(t - a) < 0x8000 and not self.is_push(t):
                        work.append(t)  # long branch inside the function
                        soft.append(a + ins.size)
                        break
                    calls.append((t, mode))
                    a += ins.size
                    continue
                if f in ("jump", "cjump") and ins.target is not None:
                    work.append(ins.target)
                    if f == "jump":
                        break
                    a += ins.size
                    continue
                if f == "cjump":  # conditional return (ARM)
                    a += ins.size
                    continue
                if f == "ijump":
                    # bx rX after "ldr rX, =lit": a call or tail jump to a known address
                    tgt = self.lit_target(seen, lits, a, mode, ins)
                    if tgt:
                        calls.append(tgt)
                    tbl = self.switch_table(seen, a, mode, ins, None)
                    if tbl:
                        taddr, targets = tbl
                        tables.append((taddr, len(targets)))
                        for k in range(len(targets)):
                            lits.add(taddr + 4 * k)
                        work.extend(targets)
                    # "mov lr, pc; bx rX" is a call: the code goes on after it
                    if self.prev_text(a - (2 if mode == "thumb" else 4), mode).startswith("mov lr, pc"):
                        a += ins.size
                        continue
                    break
                if f == "ret":
                    break
                a += ins.size
        return seen, lits, calls, tables, soft

    def is_push(self, a):
        try:
            return thumb(self.rom.r16, a).text.startswith("push") and "lr" in thumb(self.rom.r16, a).text
        except struct.error:
            return False

    def prev_text(self, a, mode):
        try:
            ins = thumb(self.rom.r16, a) if mode == "thumb" else arm(self.rom.r32, a)
            return ins.text
        except struct.error:
            return ""

    def lit_target(self, seen, lits, a, mode, ins):
        if not isinstance(ins.target, tuple):
            return None
        reg = "r%d" % ins.target[1]
        step = 2 if mode == "thumb" else 4
        for back in range(1, 8):
            p = a - back * step
            if p not in seen:
                break
            t = self.prev_text(p, mode)
            if t.startswith("ldr %s, [pc" % reg) and "=0x" in t:
                lit = int(t.split("=0x")[1], 16)
                v = self.rom.r32(lit)
                if self.rom.inside(v & ~1):
                    return (v & ~1, "thumb" if v & 1 else "arm")
                return None
            if (" %s," % reg) in t:
                break
        return None

    def switch_table(self, seen, a, mode, ins, last_cmp):
        if mode != "thumb" or not ins.text.startswith("mov pc,"):
            return None
        # look back for "ldr rY, =table"
        for back in range(1, 8):
            p = a - back * 2
            t = self.prev_text(p, mode)
            if t.startswith("ldr r") and "[pc" in t:
                lit = int(t.split("=0x")[1], 16)
                taddr = self.rom.r32(lit)
                break
        else:
            return None
        if not self.rom.inside(taddr):
            return None
        count = None
        for back in range(1, 14):
            t = self.prev_text(a - back * 2, mode)
            if t.startswith("cmp r") and ", #0x" in t:
                count = int(t.split("#0x")[1], 16) + 1
                break
        if count is None or count > 512:
            count = 0
            while count < 512 and taddr + 4 * count < ROM_BASE + len(self.rom.data):
                v = self.rom.r32(taddr + 4 * count)
                if not (abs(v - a) < 0x4000 and not v & 1):
                    break
                count += 1
        targets = []
        for k in range(count):
            v = self.rom.r32(taddr + 4 * k)
            if not self.rom.inside(v):
                return None
            targets.append(v & ~1)
        return taddr, targets

    def add(self, entry, mode):
        if entry in self.funcs or entry in self.owner:
            return True
        res = self.trace(entry, mode)
        if res is None:
            return False
        seen, lits, calls, tables = res
        # literal pools must not sit on traced code
        if any(l in seen or l in self.owner for l in lits):
            return False
        self.owner.update(seen)
        self.lits |= lits
        self.tables += tables
        self.funcs[entry] = mode
        for t, m in calls:
            self.pending.append((t, m))
        return True

    def run(self, seeds):
        self.pending = list(seeds)
        ok = bad = 0
        while self.pending:
            e, m = self.pending.pop()
            if self.add(e, m):
                ok += 1
            else:
                bad += 1
        return ok, bad


def coverage(m):
    cov = set()
    for a, (md, sz) in m.owner.items():
        cov.update(range(a, a + sz))
    for l in m.lits:
        cov.update(range(l, l + 4))
    return cov


def code_block_end(m, window=0x10000, density=0.5):
    """End of the main code block: the first 64 KB window, from the ROM start, that is less
    than half code."""
    cov = coverage(m)
    a = ROM_BASE
    while True:
        n = sum(1 for x in range(a, a + window, 2) if x in cov) * 2
        if n < window * density:
            break
        a += window
    # then the last covered byte before the sparse window
    last = max(x for x in cov if x < a + window)
    return (last + 4) & ~3


def gap_pushes(m, lo, hi):
    """First "push" (2-aligned) of every uncovered gap between lo and hi."""
    cov = coverage(m)
    out = []
    a = lo
    while a < hi:
        if a in cov:
            a += 2
            continue
        b = a
        while b < hi and b not in cov:
            b += 2
        for x in range(a, b, 2):
            if m.is_push(x):
                out.append((x, "thumb"))
                break
            if not x & 3 and x + 4 <= b and (m.rom.r32(x) & 0xFFFF0000) == 0xE92D0000:
                out.append((x, "arm"))  # stmdb sp!, {...}: an ARM prologue
                break
        a = b
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("rom")
    ap.add_argument("--streams", default="build/streams.json")
    ap.add_argument("--out", default="build/codemap.json")
    args = ap.parse_args()
    rom = Rom(args.rom)
    data = rom.data
    words = struct.unpack("<%dI" % (len(data) // 4), data)
    ptrs = set(w for w in words if ROM_BASE <= w < ROM_BASE + len(data))
    blocked = []
    try:
        for s in json.load(open(args.streams)):
            if s["addr"] in ptrs:
                blocked.append((s["addr"], s["addr"] + s["packed"]))
    except FileNotFoundError:
        pass
    blocked.sort()
    m = Mapper(rom, blocked)
    # the entry point first, then BL-reachable code, then odd pointers (function tables)
    seeds = [(w & ~1, "thumb") for w in sorted(ptrs, reverse=True) if w & 1]
    seeds.append((ROM_BASE + 0xC0, "arm"))
    # odd pointers are only trusted when they point at a prologue (push)
    seeds = [sd for sd in seeds if sd[1] == "arm" or m.is_push(sd[0])]
    ok, bad = m.run(seeds)
    # second pass: functions nothing points at (dead code, or reached through RAM copies), found
    # as a "push" at the start of a gap inside the code block
    end = code_block_end(m)
    while True:
        gap_seeds = gap_pushes(m, ROM_BASE, end)
        o2, b2 = m.run(gap_seeds)
        ok += o2
        bad += b2
        if not o2:
            break
    code = sum(s for _, s in m.owner.values())
    print("code block 0x%08X-0x%08X" % (ROM_BASE, end), file=sys.stderr)
    print("functions %d (rejected seeds %d), code bytes %d, literal words %d, switch tables %d" % (
        len(m.funcs), bad, code, len(m.lits), len(m.tables)), file=sys.stderr)
    out = {
        "code_block": [ROM_BASE, end],
        "functions": sorted([[a, md] for a, md in m.funcs.items()]),
        "insns": sorted([[a, md == "thumb", s] for a, (md, s) in m.owner.items()]),
        "lits": sorted(m.lits),
        "tables": sorted(m.tables),
    }
    json.dump(out, open(args.out, "w"))


if __name__ == "__main__":
    main()
