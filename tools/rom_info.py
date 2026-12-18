"""Identify a Game Boy Advance ROM image: cartridge header, checksums and save type.

Everything here comes from the public description of the GBA cartridge header (GBATEK), not from
any other project's work on a particular game.

The CRC32, MD5 and SHA-1 of the whole file can be compared with the cartridge's entry in the
No-Intro database (datomatic.no-intro.org).

Usage:
    py tools/rom_info.py rom/<image>.gba [more images...]
    py tools/rom_info.py --json rom/<image>.gba
"""
import hashlib
import json
import os
import re
import sys
import zlib

ROM_BASE = 0x08000000
HEADER_SIZE = 0xC0

# Last letter of the game code (GBATEK, "GBA Cartridge Header").
REGION_LETTERS = {
    "J": "Japan",
    "E": "USA / English",
    "P": "Europe / elsewhere",
    "D": "German",
    "F": "French",
    "I": "Italian",
    "S": "Spanish",
}

# The official SDK's backup-memory libraries leave an ID string in the ROM, such as
# "SRAM_V113". It tells which kind of save chip the cartridge has.
SAVE_ID = re.compile(rb"(EEPROM_V|SRAM_F_V|SRAM_V|FLASH1M_V|FLASH512_V|FLASH_V)(\d{3})")
SAVE_KIND = {
    "EEPROM_V": "EEPROM (512 bytes or 8 KB)",
    "SRAM_V": "SRAM (32 KB)",
    "SRAM_F_V": "FRAM (32 KB)",
    "FLASH_V": "Flash (64 KB)",
    "FLASH512_V": "Flash (64 KB)",
    "FLASH1M_V": "Flash (128 KB)",
}


def header_complement(header):
    """The header check byte at 0xBD: computed over 0xA0..0xBC."""
    check = 0
    for b in header[0xA0:0xBD]:
        check = (check - b) & 0xFF
    return (check - 0x19) & 0xFF


def entry_point(word):
    """The first word is an ARM branch ("B <entry>") to the start-up code."""
    if (word >> 24) != 0xEA:
        return None
    offset = word & 0x00FFFFFF
    if offset & 0x00800000:
        offset -= 0x01000000
    return ROM_BASE + 8 + offset * 4


def text(raw):
    return raw.split(b"\0", 1)[0].decode("ascii", "replace")


def rom_info(path):
    with open(path, "rb") as f:
        data = f.read()
    if len(data) < HEADER_SIZE:
        raise ValueError(f"{path}: {len(data)} bytes, too small for a GBA ROM")
    h = data[:HEADER_SIZE]
    code = text(h[0xAC:0xB0])
    entry = entry_point(int.from_bytes(h[0:4], "little"))
    saves = sorted({(m.group(1).decode(), m.group(2).decode(), m.start())
                    for m in SAVE_ID.finditer(data)}, key=lambda s: s[2])
    # Padding at the end of the ROM (the size actually used by the game).
    end = len(data)
    pad = data[-1]
    if pad in (0x00, 0xFF):
        while end > 0 and data[end - 1] == pad:
            end -= 1
    return {
        "file": os.path.basename(path),
        "size": len(data),
        "used_size": end,
        "padding_byte": f"0x{pad:02x}" if end < len(data) else None,
        "title": text(h[0xA0:0xAC]),
        "game_code": code,
        "region": REGION_LETTERS.get(code[3:4], "unknown") if len(code) == 4 else "unknown",
        "maker_code": text(h[0xB0:0xB2]),
        "fixed_96h": h[0xB2] == 0x96,
        "unit_code": h[0xB3],
        "device_type": h[0xB4],
        "version": h[0xBC],
        "header_check": f"0x{h[0xBD]:02x}",
        "header_check_ok": header_complement(h) == h[0xBD],
        "entry_point": f"0x{entry:08x}" if entry is not None else None,
        "logo_crc32": f"{zlib.crc32(h[0x04:0xA0]) & 0xFFFFFFFF:08x}",
        "save_ids": [{"id": f"{k}{v}", "kind": SAVE_KIND[k], "rom_offset": f"0x{o:06x}"}
                     for k, v, o in saves],
        "crc32": f"{zlib.crc32(data) & 0xFFFFFFFF:08x}",
        "md5": hashlib.md5(data).hexdigest(),
        "sha1": hashlib.sha1(data).hexdigest(),
    }


def print_info(info):
    print(f"File         : {info['file']}")
    print(f"Size         : {info['size']:,} bytes ({info['size'] / 1048576:g} MB)")
    if info["padding_byte"]:
        print(f"Used         : {info['used_size']:,} bytes (padded with {info['padding_byte']})")
    print(f"Title        : {info['title']}")
    print(f"Game code    : {info['game_code']} ({info['region']})")
    print(f"Maker code   : {info['maker_code']}")
    print(f"Version      : {info['version']}")
    print(f"Header check : {info['header_check']} "
          f"({'OK' if info['header_check_ok'] else 'WRONG'}), "
          f"fixed byte {'OK' if info['fixed_96h'] else 'WRONG'}")
    print(f"Entry point  : {info['entry_point'] or 'not a branch'}")
    for s in info["save_ids"] or [{"id": "none found", "kind": "no backup memory library",
                                   "rom_offset": "-"}]:
        print(f"Save         : {s['id']} -> {s['kind']} (at {s['rom_offset']})")
    print(f"CRC32        : {info['crc32']}")
    print(f"MD5          : {info['md5']}")
    print(f"SHA-1        : {info['sha1']}")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    args = sys.argv[1:]
    as_json = "--json" in args
    paths = [a for a in args if a != "--json"]
    if not paths:
        print(__doc__)
        sys.exit(1)
    infos = [rom_info(p) for p in paths]
    if as_json:
        print(json.dumps(infos if len(infos) > 1 else infos[0], indent=2))
        return
    for i, info in enumerate(infos):
        if i:
            print()
        print_info(info)


if __name__ == "__main__":
    main()
