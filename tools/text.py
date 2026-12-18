"""Decode the game's text: 4,926 Huffman-coded strings (USA release).

How it was found (docs/formats/text.md): the pointer table at 0x08B808AC is indexed by two
getters (0x08012C60, 0x08012C9C); both call 0x08004364, which jumps through a RAM pointer
(0x03003940) set by 0x0800427C to an ARM routine copied from ROM 0x080006C0 to IWRAM. That
routine walks a binary tree:

- the tree base is the word at 0x080006BC (0x08B7D71C); the root node is at the address held
  by the word at 0x08B808A8;
- a node is a 32-bit word. If bit 31 is clear it holds two 16-bit child indexes (bits 0-15 for a
  0 bit, bits 16-31 for a 1 bit); child i is at base + 4*i. If bit 31 is set it is a leaf: its
  low byte, and its second byte when not zero, are written out;
- bits are read from each source byte starting with the lowest bit;
- a leaf whose low byte is 0 ends the string.

Usage:
  py tools/text.py ROM.gba                    write extracted/<release>/text.txt
  py tools/text.py ROM.gba --id 0x123         print one string
"""

import argparse
import hashlib
import os
import struct
import sys

ROM_BASE = 0x08000000
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Per release: (string table, count, tree base, word holding the root address)
RELEASES = {
    "c735fdbb9e8abe19e0c6a44708df19acc962e204": ("us", 0x08B808AC, 4926, 0x08B7D71C, 0x08B808A8),
}


class Text:
    def __init__(self, rom):
        self.rom = rom
        rel = RELEASES.get(hashlib.sha1(rom).hexdigest())
        if rel is None:
            sys.exit("unknown dump: only verified releases are read")
        self.release, self.table, self.count, self.base, root_word = rel
        self.root = self.w(root_word)

    def w(self, a):
        return struct.unpack_from("<I", self.rom, a - ROM_BASE)[0]

    def pointer(self, i):
        return self.w(self.table + 4 * i)

    def decode_at(self, src):
        """Return (bytes, end address) for the string at src."""
        out = bytearray()
        node = self.root
        p = src - ROM_BASE
        while True:
            byte = self.rom[p]
            p += 1
            for bit in range(8):
                half = self.w(node) >> (16 if (byte >> bit) & 1 else 0) & 0xFFFF
                node = self.base + 4 * half
                v = self.w(node)
                if v & 0x80000000:
                    lo, hi = v & 0xFF, (v >> 8) & 0xFF
                    if hi:
                        out += bytes([lo, hi])
                    else:
                        if lo == 0:
                            return bytes(out), ROM_BASE + p
                        out.append(lo)
                    node = self.root

    def string(self, i):
        return self.decode_at(self.pointer(i))


def regions(rom):
    """[(address, size, kind)] of the text data, for tools/rommap.py."""
    t = Text(rom)
    lo, hi = 1 << 32, 0
    for i in range(t.count):
        src = t.pointer(i)
        lo = min(lo, src)
        hi = max(hi, t.decode_at(src)[1])
    table_end = t.table + 4 * t.count
    return [(lo, hi - lo, "text: strings"), (t.base, table_end - t.base, "text: tree and table")]


def show(b):
    """Printable form: ASCII as is, other bytes as [XX], line breaks kept."""
    s = []
    for c in b:
        if c == 0x01:
            s.append("\n")
        elif 0x20 <= c < 0x7F and c not in (0x5B, 0x5D):
            s.append(chr(c))
        else:
            s.append("[%02X]" % c)
    return "".join(s)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("rom")
    ap.add_argument("--id", type=lambda s: int(s, 0))
    args = ap.parse_args()
    t = Text(open(args.rom, "rb").read())
    if args.id is not None:
        print(show(t.string(args.id)[0]))
        return
    out_dir = os.path.join(ROOT, "extracted", t.release)
    os.makedirs(out_dir, exist_ok=True)
    lo, hi = 1 << 32, 0
    with open(os.path.join(out_dir, "text.txt"), "w", encoding="utf-8") as f:
        for i in range(t.count):
            src = t.pointer(i)
            data, end = t.decode_at(src)
            lo, hi = min(lo, src), max(hi, end)
            f.write("#%04X @%08X\n%s\n\n" % (i, src, show(data)))
    print("%d strings, compressed 0x%08X-0x%08X -> extracted/%s/text.txt" % (t.count, lo, hi, t.release))


if __name__ == "__main__":
    main()
