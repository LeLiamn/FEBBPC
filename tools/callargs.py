"""Constant arguments of every call: for each Thumb "bl", the values of r0-r3 that can be worked
out from the straight-line code just before it (literal loads, immediates, adds and shifts).

It is a heuristic: a branch into the window can make a value wrong, so a finding is only used
once the data at that address agrees with it.

Usage:
  py tools/callargs.py ROM.gba                          write build/callargs.json
  py tools/callargs.py ROM.gba --callee 0x08001084      print the calls of one function
  py tools/callargs.py ROM.gba --into-unknown           callees that receive addresses of
                                                        unclassified data (build/rommap.json)
"""

import argparse
import bisect
import collections
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from thumb import Rom, thumb, ROM_BASE  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WINDOW = 16  # instructions looked at before each call


def simulate(rom, insns):
    """Run a list of instructions on r0-r7 with unknown (None) start values."""
    r = [None] * 8
    for ins in insns:
        h = ins.raw & 0xFFFF
        t = ins.text.split(" ;")[0]
        op = t.split()[0]
        try:
            if h >> 11 == 9:  # ldr rd, [pc, #]
                r[(h >> 8) & 7] = rom.r32(ins.lit)
            elif h >> 11 == 4:  # movs rd, #imm
                r[(h >> 8) & 7] = h & 0xFF
            elif h >> 11 == 6:  # adds rd, #imm
                rd = (h >> 8) & 7
                r[rd] = None if r[rd] is None else (r[rd] + (h & 0xFF)) & 0xFFFFFFFF
            elif h >> 11 == 7:  # subs rd, #imm
                rd = (h >> 8) & 7
                r[rd] = None if r[rd] is None else (r[rd] - (h & 0xFF)) & 0xFFFFFFFF
            elif h >> 11 == 0:  # lsls rd, rs, #n
                rs, rd, n = (h >> 3) & 7, h & 7, (h >> 6) & 31
                r[rd] = None if r[rs] is None else (r[rs] << n) & 0xFFFFFFFF
            elif h >> 11 == 1:  # lsrs rd, rs, #n
                rs, rd, n = (h >> 3) & 7, h & 7, (h >> 6) & 31
                r[rd] = None if r[rs] is None else r[rs] >> (n or 32)
            elif h >> 9 == 0x0E:  # adds rd, rs, #imm3
                rs, rd = (h >> 3) & 7, h & 7
                r[rd] = None if r[rs] is None else (r[rs] + ((h >> 6) & 7)) & 0xFFFFFFFF
            elif h >> 9 == 0x0C:  # adds rd, rs, rn
                rd, rs, rn = h & 7, (h >> 3) & 7, (h >> 6) & 7
                r[rd] = None if None in (r[rs], r[rn]) else (r[rs] + r[rn]) & 0xFFFFFFFF
            elif h >> 10 == 0x10 and ((h >> 6) & 15) == 9:  # negs
                rd, rs = h & 7, (h >> 3) & 7
                r[rd] = None if r[rs] is None else (-r[rs]) & 0xFFFFFFFF
            elif op == "bl":
                r[0] = r[1] = r[2] = r[3] = None
            else:
                # anything else that writes a low register makes it unknown
                if op in ("str", "strb", "strh", "cmp", "cmn", "tst", "push", "b", "stmia") or op.startswith("b"):
                    pass
                else:
                    dst = t.split()[1].rstrip(",") if len(t.split()) > 1 else ""
                    if dst.startswith("r") and dst[1:].isdigit() and int(dst[1:]) < 8:
                        r[int(dst[1:])] = None
                    if op in ("ldmia", "pop"):
                        r = [None] * 8
        except Exception:
            r = [None] * 8
    return r


def collect(rom, codemap):
    insns = sorted((a, s) for a, t, s in codemap["insns"] if t)
    addrs = [a for a, _ in insns]
    out = []
    for i, (a, s) in enumerate(insns):
        if s != 4:
            continue
        ins = thumb(rom.r16, a)
        if ins.flow != "call":
            continue
        # straight-line window: stop at a contiguous-address break
        j = i
        while j > 0 and i - j < WINDOW and addrs[j - 1] + insns[j - 1][1] == addrs[j]:
            j -= 1
            prev = thumb(rom.r16, addrs[j])
            if prev.flow in ("ret", "jump", "ijump"):
                j += 1
                break
        window = [thumb(rom.r16, addrs[k]) for k in range(j, i)]
        regs = simulate(rom, window)[:4]
        out.append([a, ins.target, regs])
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("rom")
    ap.add_argument("--callee", type=lambda s: int(s, 0))
    ap.add_argument("--into-unknown", action="store_true")
    args = ap.parse_args()
    rom = Rom(args.rom)
    path = os.path.join(ROOT, "build", "callargs.json")
    if os.path.exists(path) and (args.callee or args.into_unknown):
        calls = json.load(open(path))
    else:
        calls = collect(rom, json.load(open(os.path.join(ROOT, "build", "codemap.json"))))
        json.dump(calls, open(path, "w"))
        print("%d calls -> build/callargs.json" % len(calls))
    if args.callee:
        for a, t, regs in calls:
            if t == args.callee:
                print("0x%08X  %s" % (a, "  ".join("-" if v is None else "0x%X" % v for v in regs)))
    if args.into_unknown:
        rm = json.load(open(os.path.join(ROOT, "build", "rommap.json")))
        runs = rm["runs"]
        starts = [r[0] for r in runs]
        by = collections.defaultdict(lambda: collections.Counter())
        for a, t, regs in calls:
            for k, v in enumerate(regs):
                if v is None or not (ROM_BASE <= v < ROM_BASE + len(rom.data)):
                    continue
                i = bisect.bisect_right(starts, v) - 1
                by[(t, k)][runs[i][2]] += 1
        rows = sorted(by.items(), key=lambda kv: -kv[1]["unknown"])
        for (t, k), c in rows[:40]:
            if c["unknown"]:
                print("0x%08X arg r%d: %s" % (t, k, dict(c)))


if __name__ == "__main__":
    main()
