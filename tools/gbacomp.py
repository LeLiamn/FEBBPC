"""The GBA BIOS decompression formats (LZ77, RLE, Huffman), and a scanner that finds them in a ROM.

The formats come from GBATEK ("BIOS Decompression Functions"): every stream starts with a 32-bit
header, bits 4-7 = type (1 LZ77, 2 Huffman, 3 RLE), bits 8-31 = decompressed size. Games call
the BIOS (SWI 0x11/0x12 LZ77, 0x13 Huffman, 0x14/0x15 RLE) or their own copy of the routine.
Nothing here is specific to one game.

Usage:
  py tools/gbacomp.py scan ROM.gba [--min 32] [--json out.json]   list the streams found
  py tools/gbacomp.py dump ROM.gba ADDR out.bin                     decompress one stream
"""

import argparse
import json
import struct
import sys

ROM_BASE = 0x08000000


class BadStream(Exception):
    pass


def lz77(rom, off, limit=None):
    """Decompress an LZ77 stream (type 0x10). Return (data, compressed_length)."""
    hdr = struct.unpack_from("<I", rom, off)[0]
    if hdr & 0xFF != 0x10:
        raise BadStream("not LZ77")
    size = hdr >> 8
    if size == 0 or (limit and size > limit):
        raise BadStream("bad size")
    out = bytearray()
    p = off + 4
    n = len(rom)
    while len(out) < size:
        if p >= n:
            raise BadStream("past end")
        flags = rom[p]
        p += 1
        for bit in range(8):
            if len(out) >= size:
                break
            if flags & (0x80 >> bit):
                if p + 1 >= n:
                    raise BadStream("past end")
                b0, b1 = rom[p], rom[p + 1]
                p += 2
                length = (b0 >> 4) + 3
                disp = (((b0 & 0xF) << 8) | b1) + 1
                if disp > len(out):
                    raise BadStream("window before start")
                for _ in range(length):
                    out.append(out[-disp])
            else:
                if p >= n:
                    raise BadStream("past end")
                out.append(rom[p])
                p += 1
    # The BIOS writes whole blocks: a stream may overshoot the size by a few bytes.
    return bytes(out[:size]), p - off


def rle(rom, off, limit=None):
    """Decompress an RLE stream (type 0x30). Return (data, compressed_length)."""
    hdr = struct.unpack_from("<I", rom, off)[0]
    if hdr & 0xFF != 0x30:
        raise BadStream("not RLE")
    size = hdr >> 8
    if size == 0 or (limit and size > limit):
        raise BadStream("bad size")
    out = bytearray()
    p = off + 4
    n = len(rom)
    while len(out) < size:
        if p >= n:
            raise BadStream("past end")
        flag = rom[p]
        p += 1
        if flag & 0x80:
            if p >= n:
                raise BadStream("past end")
            out += bytes([rom[p]]) * ((flag & 0x7F) + 3)
            p += 1
        else:
            k = (flag & 0x7F) + 1
            if p + k > n:
                raise BadStream("past end")
            out += rom[p:p + k]
            p += k
    if len(out) != size:
        raise BadStream("overshoot")
    return bytes(out), p - off


def huffman(rom, off, limit=None):
    """Decompress a BIOS Huffman stream (type 0x2x, x = 4 or 8 bits). Return (data, length)."""
    hdr = struct.unpack_from("<I", rom, off)[0]
    if hdr & 0xF0 != 0x20 or (hdr & 0xF) not in (4, 8):
        raise BadStream("not Huffman")
    bits = hdr & 0xF
    size = hdr >> 8
    if size == 0 or size & 3 or (limit and size > limit):
        raise BadStream("bad size")
    tree_size = rom[off + 4] * 2 + 1
    tree = off + 5
    p = off + 4 + tree_size + 1
    p = (p + 3) & ~3
    out = bytearray()
    acc = 0
    nacc = 0
    n = len(rom)
    node = tree
    while len(out) < size:
        if p + 4 > n:
            raise BadStream("past end")
        word = struct.unpack_from("<I", rom, p)[0]
        p += 4
        for i in range(32):
            bit = (word >> (31 - i)) & 1
            val = rom[node]
            child = (node & ~1) + (val & 0x3F) * 2 + 2 + bit
            if child >= tree + tree_size:
                raise BadStream("tree")
            is_leaf = val & (0x80 if bit == 0 else 0x40)
            if is_leaf:
                acc |= rom[child] << nacc
                nacc += bits
                node = tree
                if nacc == 8:
                    out.append(acc & 0xFF)
                    acc = 0
                    nacc = 0
                    if len(out) >= size:
                        break
            else:
                node = child
    return bytes(out), p - off


DECODERS = {0x10: ("lz77", lz77), 0x30: ("rle", rle)}


def scan(rom, min_size=32, max_size=0x40000, huff=False):
    """Find every 4-aligned offset that decodes as a valid stream. Returns a list of dicts."""
    found = []
    for off in range(0, len(rom) - 4, 4):
        t = rom[off]
        kind = None
        if t in DECODERS:
            kind, fn = DECODERS[t]
        elif huff and t in (0x24, 0x28):
            kind, fn = "huffman", huffman
        else:
            continue
        size = rom[off + 1] | rom[off + 2] << 8 | rom[off + 3] << 16
        if size < min_size or size > max_size:
            continue
        try:
            data, clen = fn(rom, off, max_size)
        except (BadStream, IndexError, struct.error):
            continue
        found.append({"addr": ROM_BASE + off, "kind": kind, "size": size, "packed": clen})
    return found


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("scan")
    s.add_argument("rom")
    s.add_argument("--min", type=int, default=32)
    s.add_argument("--huffman", action="store_true")
    s.add_argument("--json")
    d = sub.add_parser("dump")
    d.add_argument("rom")
    d.add_argument("addr")
    d.add_argument("out")
    args = ap.parse_args()
    rom = open(args.rom, "rb").read()
    if args.cmd == "scan":
        res = scan(rom, args.min, huff=args.huffman)
        for r in res:
            print("0x%08X %-7s size %7d packed %7d" % (r["addr"], r["kind"], r["size"], r["packed"]))
        print("%d streams" % len(res), file=sys.stderr)
        if args.json:
            json.dump(res, open(args.json, "w"), indent=1)
    else:
        off = int(args.addr, 16) - ROM_BASE if int(args.addr, 16) >= ROM_BASE else int(args.addr, 16)
        kind = rom[off]
        fn = {0x10: lz77, 0x30: rle}.get(kind) or huffman
        data, clen = fn(rom, off)
        open(args.out, "wb").write(data)
        print("%d bytes from %d packed" % (len(data), clen))


if __name__ == "__main__":
    main()
