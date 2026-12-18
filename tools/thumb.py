"""A small ARMv4T disassembler: the whole Thumb set and the common ARM instructions.

Written from the ARM7TDMI data sheet / ARM Architecture Reference Manual (Thumb formats 1-19,
ARM data processing, branches, loads and stores, block transfers, SWI). It is meant for quick
looks and for following the control flow (tools/codemap.py), not as a full assembler round trip.

Usage:
  py tools/thumb.py ROM.gba ADDR [COUNT]      Thumb at ADDR (add "--arm" for ARM)
"""

import struct
import sys

ROM_BASE = 0x08000000
REG = ["r0", "r1", "r2", "r3", "r4", "r5", "r6", "r7",
       "r8", "r9", "r10", "r11", "r12", "sp", "lr", "pc"]
COND = ["eq", "ne", "cs", "cc", "mi", "pl", "vs", "vc",
        "hi", "ls", "ge", "lt", "gt", "le", "", "nv"]


def sx(v, bits):
    m = 1 << (bits - 1)
    return (v ^ m) - m


def reglist(mask, extra=None):
    regs = [REG[i] for i in range(16) if mask & (1 << i)]
    if extra:
        regs.append(extra)
    return "{" + ", ".join(regs) + "}"


class Insn:
    """One decoded instruction. flow: None, 'call', 'jump', 'cjump', 'ret', 'ijump', 'swi'."""

    def __init__(self, addr, size, text, flow=None, target=None, lit=None, raw=0):
        self.addr, self.size, self.text = addr, size, text
        self.flow, self.target, self.lit, self.raw = flow, target, lit, raw

    def __repr__(self):
        return "%08X  %s" % (self.addr, self.text)


def thumb(read16, addr):
    """Decode the Thumb instruction at addr. read16(addr) returns a halfword."""
    h = read16(addr)
    top = h >> 13
    if h >> 11 == 3:  # format 2: add/sub
        op = "sub" if h & 0x200 else "add"
        rn, rd = (h >> 3) & 7, h & 7
        v = (h >> 6) & 7
        src = "#%d" % v if h & 0x400 else REG[v]
        return Insn(addr, 2, "%ss %s, %s, %s" % (op, REG[rd], REG[rn], src), raw=h)
    if top == 0:  # format 1: shifts
        op = ["lsls", "lsrs", "asrs"][(h >> 11) & 3]
        off = (h >> 6) & 31
        return Insn(addr, 2, "%s %s, %s, #%d" % (op, REG[h & 7], REG[(h >> 3) & 7], off), raw=h)
    if top == 1:  # format 3: mov/cmp/add/sub imm8
        op = ["movs", "cmp", "adds", "subs"][(h >> 11) & 3]
        return Insn(addr, 2, "%s %s, #0x%X" % (op, REG[(h >> 8) & 7], h & 0xFF), raw=h)
    if h >> 10 == 0x10:  # format 4: ALU
        ops = ["ands", "eors", "lsls", "lsrs", "asrs", "adcs", "sbcs", "rors",
               "tst", "negs", "cmp", "cmn", "orrs", "muls", "bics", "mvns"]
        return Insn(addr, 2, "%s %s, %s" % (ops[(h >> 6) & 15], REG[h & 7], REG[(h >> 3) & 7]), raw=h)
    if h >> 10 == 0x11:  # format 5: hi register ops / bx
        op = (h >> 8) & 3
        rd = (h & 7) | ((h >> 4) & 8)
        rs = (h >> 3) & 15
        if op == 3:
            if rs == 14:
                return Insn(addr, 2, "bx lr", flow="ret", raw=h)
            return Insn(addr, 2, "bx %s" % REG[rs], flow="ijump", target=("reg", rs), raw=h)
        name = ["add", "cmp", "mov"][op]
        flow = "ijump" if rd == 15 and op != 1 else None
        if op == 2 and rd == 15 and rs == 14:
            flow = "ret"
        return Insn(addr, 2, "%s %s, %s" % (name, REG[rd], REG[rs]), flow=flow, raw=h)
    if h >> 11 == 9:  # format 6: ldr pc-relative
        lit = ((addr + 4) & ~3) + (h & 0xFF) * 4
        return Insn(addr, 2, "ldr %s, [pc, #0x%X] ; =0x%08X" % (REG[(h >> 8) & 7], (h & 0xFF) * 4, lit),
                    lit=lit, raw=h)
    if h >> 12 == 5:  # formats 7/8: register offset loads and stores
        ro, rb, rd = (h >> 6) & 7, (h >> 3) & 7, h & 7
        if h & 0x200:
            op = ["strh", "ldsb", "ldrh", "ldsh"][(h >> 10) & 3]
        else:
            op = ["str", "strb", "ldr", "ldrb"][(h >> 10) & 3]
        return Insn(addr, 2, "%s %s, [%s, %s]" % (op, REG[rd], REG[rb], REG[ro]), raw=h)
    if top == 3:  # format 9: imm offset
        b = h & 0x1000
        load = h & 0x800
        off = ((h >> 6) & 31) * (1 if b else 4)
        op = ("ldrb" if b else "ldr") if load else ("strb" if b else "str")
        return Insn(addr, 2, "%s %s, [%s, #0x%X]" % (op, REG[h & 7], REG[(h >> 3) & 7], off), raw=h)
    if h >> 12 == 8:  # format 10: halfword imm
        op = "ldrh" if h & 0x800 else "strh"
        return Insn(addr, 2, "%s %s, [%s, #0x%X]" % (op, REG[h & 7], REG[(h >> 3) & 7], ((h >> 6) & 31) * 2), raw=h)
    if h >> 12 == 9:  # format 11: sp-relative
        op = "ldr" if h & 0x800 else "str"
        return Insn(addr, 2, "%s %s, [sp, #0x%X]" % (op, REG[(h >> 8) & 7], (h & 0xFF) * 4), raw=h)
    if h >> 12 == 10:  # format 12: load address
        base = "sp" if h & 0x800 else "pc"
        v = (h & 0xFF) * 4
        if base == "pc":
            t = ((addr + 4) & ~3) + v
            return Insn(addr, 2, "add %s, pc, #0x%X ; =0x%08X" % (REG[(h >> 8) & 7], v, t), raw=h)
        return Insn(addr, 2, "add %s, sp, #0x%X" % (REG[(h >> 8) & 7], v), raw=h)
    if h >> 8 == 0xB0:  # format 13: sp adjust
        v = (h & 0x7F) * 4
        return Insn(addr, 2, "%s sp, #0x%X" % ("sub" if h & 0x80 else "add", v), raw=h)
    if h >> 12 == 0xB and (h >> 9) & 3 == 2:  # format 14: push/pop
        if h & 0x800:
            pc = h & 0x100
            return Insn(addr, 2, "pop %s" % reglist(h & 0xFF, "pc" if pc else None),
                        flow="ret" if pc else None, raw=h)
        return Insn(addr, 2, "push %s" % reglist(h & 0xFF, "lr" if h & 0x100 else None), raw=h)
    if h >> 12 == 0xC:  # format 15: ldmia/stmia
        op = "ldmia" if h & 0x800 else "stmia"
        return Insn(addr, 2, "%s %s!, %s" % (op, REG[(h >> 8) & 7], reglist(h & 0xFF)), raw=h)
    if h >> 8 == 0xDF:  # format 17: swi
        return Insn(addr, 2, "swi 0x%02X" % (h & 0xFF), flow="swi", target=h & 0xFF, raw=h)
    if h >> 12 == 0xD:  # format 16: conditional branch
        cond = (h >> 8) & 15
        if cond == 14:
            return Insn(addr, 2, ".hword 0x%04X ; undefined" % h, flow="bad", raw=h)
        t = addr + 4 + sx(h & 0xFF, 8) * 2
        return Insn(addr, 2, "b%s 0x%08X" % (COND[cond], t), flow="cjump", target=t, raw=h)
    if h >> 11 == 0x1C:  # format 18: branch
        t = addr + 4 + sx(h & 0x7FF, 11) * 2
        return Insn(addr, 2, "b 0x%08X" % t, flow="jump", target=t, raw=h)
    if h >> 11 == 0x1E:  # format 19: bl (two halves)
        h2 = read16(addr + 2)
        if h2 >> 11 != 0x1F:
            return Insn(addr, 2, ".hword 0x%04X ; bl prefix alone" % h, flow="bad", raw=h)
        off = sx(((h & 0x7FF) << 12) | ((h2 & 0x7FF) << 1), 23)
        t = addr + 4 + off
        return Insn(addr, 4, "bl 0x%08X" % t, flow="call", target=t, raw=h | h2 << 16)
    return Insn(addr, 2, ".hword 0x%04X" % h, flow="bad", raw=h)


def arm(read32, addr):
    """Decode the ARM instruction at addr (common forms only; others print as .word)."""
    w = read32(addr)
    cond = COND[w >> 28]
    c = (w >> 28) != 14
    if (w & 0x0FFFFFF0) == 0x012FFF10:
        rn = w & 15
        if rn == 14:
            return Insn(addr, 4, "bx%s lr" % cond, flow="cjump" if c else "ret", raw=w)
        return Insn(addr, 4, "bx%s %s" % (cond, REG[rn]), flow="ijump", target=("reg", rn), raw=w)
    if (w >> 25) & 7 == 5:
        t = addr + 8 + sx(w & 0xFFFFFF, 24) * 4
        link = w & 0x1000000
        flow = "call" if link else ("cjump" if c else "jump")
        return Insn(addr, 4, "b%s%s 0x%08X" % ("l" if link else "", cond, t), flow=flow, target=t, raw=w)
    if (w >> 24) & 15 == 15:
        return Insn(addr, 4, "swi%s 0x%06X" % (cond, w & 0xFFFFFF), flow="swi", raw=w)
    if (w >> 26) & 3 == 1:  # single data transfer
        load, byte = w & 0x100000, w & 0x400000
        rn, rd = (w >> 16) & 15, (w >> 12) & 15
        up = 1 if w & 0x800000 else -1
        op = ("ldr" if load else "str") + cond + ("b" if byte else "")
        if not (w & 0x2000000):
            off = (w & 0xFFF) * up
            lit = addr + 8 + off if rn == 15 and w & 0x1000000 else None
            txt = "%s %s, [%s, #%d]" % (op, REG[rd], REG[rn], off)
            if lit is not None:
                txt += " ; =0x%08X" % lit
            flow = "ijump" if load and rd == 15 else None
            return Insn(addr, 4, txt, flow=flow, lit=lit, raw=w)
        return Insn(addr, 4, "%s %s, [%s, %s...]" % (op, REG[rd], REG[rn], REG[w & 15]), raw=w)
    if (w >> 25) & 7 == 4:  # block transfer
        load = w & 0x100000
        rn = (w >> 16) & 15
        mode = ["da", "ia", "db", "ib"][(w >> 23) & 3]
        op = ("ldm" if load else "stm") + cond + mode
        flow = ("ret" if not c else "cjump") if load and w & 0x8000 else None
        return Insn(addr, 4, "%s %s%s, %s" % (op, REG[rn], "!" if w & 0x200000 else "", reglist(w & 0xFFFF)),
                    flow=flow, raw=w)
    if (w >> 26) & 3 == 0 and not ((w & 0x0E000090) == 0x00000090):  # data processing
        ops = ["and", "eor", "sub", "rsb", "add", "adc", "sbc", "rsc",
               "tst", "teq", "cmp", "cmn", "orr", "mov", "bic", "mvn"]
        op = (w >> 21) & 15
        if (w & 0x0FBF0FFF) == 0x010F0000:
            return Insn(addr, 4, "mrs%s %s, %s" % (cond, REG[(w >> 12) & 15], "spsr" if w & 0x400000 else "cpsr"), raw=w)
        if (w & 0x0DB0F000) == 0x0120F000:
            return Insn(addr, 4, "msr%s %s, ..." % (cond, "spsr" if w & 0x400000 else "cpsr"), raw=w)
        rn, rd = (w >> 16) & 15, (w >> 12) & 15
        if w & 0x2000000:
            rot = ((w >> 8) & 15) * 2
            v = w & 0xFF
            v = ((v >> rot) | (v << (32 - rot))) & 0xFFFFFFFF if rot else v
            src = "#0x%X" % v
        else:
            src = REG[w & 15] + ("" if (w >> 4) & 0xFF == 0 else ", <shift>")
        s = "s" if w & 0x100000 and op < 8 or (op >= 8 and False) else ""
        if op in (13, 15):
            txt = "%s%s%s %s, %s" % (ops[op], cond, s, REG[rd], src)
        elif 8 <= op <= 11:
            txt = "%s%s %s, %s" % (ops[op], cond, REG[rn], src)
        else:
            txt = "%s%s%s %s, %s, %s" % (ops[op], cond, s, REG[rd], REG[rn], src)
        flow = None
        if rd == 15 and not (8 <= op <= 11):
            flow = "ijump" if not c else "cjump"
            if op == 13 and not (w & 0x2000000) and (w & 15) == 14:
                flow = "ret" if not c else "cjump"
        return Insn(addr, 4, txt, flow=flow, raw=w)
    if (w & 0x0FC000F0) == 0x00000090:
        return Insn(addr, 4, "mul/mla%s ..." % cond, raw=w)
    if (w & 0x0F8000F0) == 0x00800090:
        return Insn(addr, 4, "umull/smull%s ..." % cond, raw=w)
    if (w & 0x0E000090) == 0x00000090:
        return Insn(addr, 4, "ldrh/strh/swp%s ..." % cond, raw=w)
    return Insn(addr, 4, ".word 0x%08X" % w, flow="bad", raw=w)


class Rom:
    def __init__(self, path):
        self.data = open(path, "rb").read()

    def r16(self, a):
        return struct.unpack_from("<H", self.data, a - ROM_BASE)[0]

    def r32(self, a):
        return struct.unpack_from("<I", self.data, a - ROM_BASE)[0]

    def inside(self, a):
        return ROM_BASE <= a < ROM_BASE + len(self.data)


def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    rom = Rom(sys.argv[1])
    is_arm = "--arm" in sys.argv
    args = [a for a in sys.argv[2:] if not a.startswith("--")]
    a = int(args[0], 16) & ~1
    n = int(args[1]) if len(args) > 1 else 32
    for _ in range(n):
        i = arm(rom.r32, a) if is_arm else thumb(rom.r16, a)
        print(i)
        a += i.size


if __name__ == "__main__":
    main()
