# FEBBPC

A preservation project for **Fire Emblem** (*Fire Emblem: The Blazing Blade*, JP *Fire Emblem:
Rekka no Ken*; Game Boy Advance, Intelligent Systems / Nintendo, 2003): documentation of its data
formats, tools, and a decompilation of its code, with a native PC port running on
[UPP](https://github.com/LeLiamn/UnifiedPortProject) as the goal.

The final goal is that the **Japanese, American and European** releases all play natively, each
from the player's own cartridge dump.

**This repository contains no game files.** You need your own cartridge and a dump made from it.

## Ground rules

- **No game files**: no ROM, no save, no extracted graphics, text or music, no screenshots.
- **No copy-protection circumvention**, no BIOS, no links to game files.
- **Clean room**: everything here is found from the player's own dumps and public hardware
  documentation. Nothing is taken from other teams' work on this game or its series (their code,
  symbol names, struct layouts, notes). The full policy and the list of allowed sources are in
  [docs/cleanroom.md](docs/cleanroom.md).

## Status

| Area | State |
|---|---|
| ROM images | USA `AE7E` rev 0 identified (header checked, 16 MB, FRAM save). Japan and Europe: not dumped yet ([docs/rom.md](docs/rom.md)) |
| Compiler | Not identified yet: the ROM holds no compiler string, it will be told from the code's shape. agbcc is allowed for matching ([docs/cleanroom.md](docs/cleanroom.md)) |
| Data formats | ROM mapped ([docs/rommap.md](docs/rommap.md)): code block `0x08000000`-`0x080C57D8` (6,918 functions), 3,585 BIOS-compressed streams (6.1 MB), sound samples and a non-BIOS compressed block found; formats not decoded yet |
| Decompilation | Not started. Progress is sent to [decompilati.onl](https://decompilati.onl) (`progress/report.json`, one version per release) |
| PC port | Not started. The GBA is a new platform for UPP: what it needs is in [docs/launcher.md](docs/launcher.md), the memory model in [docs/port.md](docs/port.md) |

## Getting started

1. Dump your own cartridge and put the image in `rom/` (ignored by git).
2. Identify it: `py tools/rom_info.py rom/<image>.gba`. Compare the CRC32 / SHA-1 with the
   cartridge's entry in the [No-Intro](https://datomatic.no-intro.org/) database.

## Tools (Python 3, no dependencies)

| Tool | Purpose |
|---|---|
| `tools/rom_info.py` | Cartridge header (title, game code, region, version, header check), entry point, save chip, CRC32 / MD5 / SHA-1 |
| `tools/gbacomp.py` | GBA BIOS decompression formats (LZ77, RLE, Huffman) and a scanner that finds the streams in a ROM |
| `tools/thumb.py` | A small ARMv4T disassembler (Thumb and common ARM) |
| `tools/codemap.py` | Find the code by following the control flow from the entry point and function pointers |
| `tools/rommap.py` | Classify every byte of the ROM (code, literal pools, compressed streams, pointer tables, padding, unknown) |
| `tools/extract.py` | Extract the decompressed streams with tile previews into `extracted/` (never committed) |
| `tools/progress.py` | Build `progress/report.json` in the decompilati.onl format from the tagged functions in `src/` and the areas in `progress/code_map.json` |

## Documentation

- [docs/cleanroom.md](docs/cleanroom.md): what may and may not be used as a source
- [docs/rom.md](docs/rom.md): the releases and the cartridge
- [docs/rommap.md](docs/rommap.md): what each part of the ROM is, and how it was found
- [docs/port.md](docs/port.md): the PC port's memory model and code conventions (plan)
- [docs/launcher.md](docs/launcher.md): notes between this project and UPP (GBA platform)
- [docs/roadmap.md](docs/roadmap.md): what is done and what comes next

## Legal

This project distributes its own tools and documentation, and will distribute C source
reconstructed from the game's code for preservation and interoperability. It contains no game
files and does not circumvent any copy protection. Fire Emblem is © Nintendo / Intelligent
Systems. This project is not affiliated with or endorsed by them.
