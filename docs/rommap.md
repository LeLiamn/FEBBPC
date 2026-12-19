# ROM map (USA, `AE7E` rev 0)

A GBA cartridge has no file system: code and data sit side by side in one 16 MB image mapped at
`0x08000000`. This page says how each byte was classified and what is known so far. Every number
comes from the player's own dump, with the tools named below.

## How to rebuild the map

```
py tools/gbacomp.py scan rom/<image>.gba --json build/streams.json
py tools/codemap.py rom/<image>.gba
py tools/rommap.py rom/<image>.gba
py tools/extract.py rom/<image>.gba        # optional: writes extracted/us/ (never committed)
```

## Method

1. **Compressed streams** (`tools/gbacomp.py`). The GBA BIOS has decompression functions whose
   stream format is public (GBATEK): a 32-bit header with the type in bits 4-7 (1 LZ77,
   2 Huffman, 3 RLE) and the decompressed size in bits 8-31. Every 4-aligned offset is tried;
   a stream is kept when it decodes exactly to its size with no back-reference before its start.
   3,919 streams decode, and **3,585 of them are pointed at** by a word somewhere in the ROM.
   Only those are used: the rest are chance matches or streams reached in another way (see
   below).
2. **Code** (`tools/codemap.py`, with the `tools/thumb.py` disassembler). Recursive descent from
   the entry point (ARM, `0x080000C0`), from every odd ROM address stored in the ROM that points
   at a Thumb `push {..., lr}` (on the ARM7TDMI an odd address means Thumb code), and from every
   `push {..., lr}` / ARM `stmdb sp!` that starts a gap inside the code block. Branches, `bl`
   calls, `ldr rX, =addr` + `bx rX` pairs, `add rX, pc, #n` (ARM handlers set up at run time) and
   Thumb switch tables (`cmp rX, #n` ... `mov pc, rY`) are followed.
   - The compiler uses `bl` as a **long branch inside a function** (the code after it can be a
     literal pool). A `bl` to a near address that is not a `push` is followed as a jump, and the
     code after it is only kept if it decodes cleanly.
3. **The rest** (`tools/rommap.py`): runs of 3+ aligned ROM pointers are pointer tables; runs of
   16+ identical `0x00` / `0xFF` bytes are padding; everything else is "unknown".
   - **Record lists cut up by a pointer table.** The targets of a pointer table (4 or more
     distinct ones, outside the table itself) can split a stretch of unclassified bytes into
     pieces. When the piece sizes share a divisor of 4 or more (the record size) and none is
     over 4 KB, the stretch is counted as a table. The last piece runs to the next classified
     byte, but no longer than the longest other piece. Example: `0x08B98908` holds 61 pointers to
     lists of 16-byte records, which `0x080375B8` indexes with `lsls #4`.

## Results

The map also uses the readers of docs/formats/ (text, sound, task scripts, palettes, tile maps,
tables read in the code):

| Kind | Bytes | Share |
|---|---:|---:|
| Header | 192 | 0.0% |
| Code (Thumb + ARM) | 707,640 | 4.2% |
| Literal pools | 67,428 | 0.4% |
| Switch tables | 11,488 | 0.1% |
| BIOS-compressed streams (LZ77, RLE) | 7,095,518 | 42.3% |
| Sound ([formats/sound.md](formats/sound.md)) | 4,659,560 | 27.8% |
| Text ([formats/text.md](formats/text.md)) | 632,597 | 3.8% |
| Uncompressed tiles (world map, map tile animations, screen streams) | 591,789 | 3.5% |
| Sprite animations ([formats/sprites.md](formats/sprites.md)) | 264,082 | 1.6% |
| Events ([formats/events.md](formats/events.md)) | 260,804 | 1.6% |
| Tile maps | 194,376 | 1.2% |
| Tables ([formats/tables.md](formats/tables.md), record lists) | 150,673 | 0.9% |
| Task scripts and screen streams ([formats/objects.md](formats/objects.md), [formats/screens.md](formats/screens.md)) | 53,236 | 0.3% |
| Palettes | 46,456 | 0.3% |
| Plain copies | 2,035 | 0.0% |
| Pointer tables | 37,848 | 0.2% |
| Padding | 103,347 | 0.6% |
| Unused space (filler) | 1,301,955 | 7.8% |
| Unknown | 596,192 | 3.6% |

### The code block

- **`0x08000000`-`0x080C57D8`** (790 KB) holds all the code found: **6,917 functions**, 125
  switch tables. 97.3% of the block is accounted for; the 22 KB left are small gaps (leaf
  functions with no `push`, constant tables placed between functions).
- Past `0x080C57D8` the only "function" found (`0x08777F1E`) is a false positive: a `push`
  followed by a branch to itself, inside sound sample data. Everything after the code block is
  data.
- The start-up code is ARM: it sets the IRQ and system stacks, stores the address of an ARM
  interrupt handler (`0x080000FC`) at `0x03007FFC`, and calls the main function through a pointer
  at `0x08000220` (a Thumb address). ARM routines from `0x08000234` use IWRAM addresses
  (`0x03xxxxxx`): they are probably copied to the fast internal RAM before they run (to check).
- 16 ARM functions (516 instructions) against 6,901 Thumb ones: the game is almost entirely
  Thumb, as GBA compilers produce.

### The data (after the code block)

- **BIOS-compressed streams**: 3,560 LZ77 and 25 RLE streams that are pointed at, 6.1 MB packed,
  11.8 MB once decompressed. Previews as 4bpp tiles show graphics; some streams are not tiles
  (tile maps or other tables). The game decompresses through one dispatcher, `0x08013168`
  ([formats/objects.md](formats/objects.md)).
- **Text** and **sound**: fully read, see their pages.
- **Streams reached from inside other streams.** 288 LZ77 streams (most of them 8,192-byte
  tile sheets around `0x08E00000`-`0x08F40000`) are not pointed at by any word of the ROM; 240
  of them are pointed at by words *inside decompressed streams* (animation-like scripts such as
  the one at `0x08E0981C`). The map follows those inner pointers until nothing new is reached:
  that adds 0.9 MB of streams.
- **Unused space.** `0x08D00000`-`0x08E00000` (1 MB, on a megabyte boundary) repeats a 16 KB
  pattern: 96% of its bytes equal the byte 16 KB later, mostly `0x00`/`0xFF` with flipped bits,
  and no code or table points into it. The same pattern fills 66 KB near the end of the ROM.
  It is filler left in free space, not game data. After `0x08F00000` the same filler shows
  up with more bits flipped, between real streams and tables: unreferenced runs of 1 KB or
  more where 90% of the bytes are near `0x00`/`0xFF`, and unreferenced runs of 256 bytes or
  more that differ from the 16 KB pattern by under 2.5 bits per byte on average, are counted
  as unused (real data, packed or not, differs by about 4 bits per byte).

### What is left (0.6 MB)

Solved since the first pass: the 282 KB block at `0x085744DC` (world map tiles and screen tile
maps), the uncompressed tiles at `0x08379B4C` (map tile animations, reached from the chapter
assets), the sprite scripts and frames, the high-entropy runs (LZ77 streams reached from inside
other streams), two link-cable programs, the world map scenes (event scripts), the screen
animation streams and their raw tiles near `0x08659CDC`, the named battle tables, the compact
sprite animations, and record lists cut up by pointer tables.

Still to read:

- The pairs of table `0x08C9D174` (an LZ77 stream and a table of 16-bit offsets,
  `0x0806D574`), `0x08BB7280` (`0x0806877C`, `0x080591BC`), and the tables around
  `0x083FC000` that mix RAM and ROM addresses.
- Event data not read yet: movement step lists (opcodes `0x25`, `0x28`, `0x2B`, `0x2C`) and
  text lists in front of some scripts.
- About 31 KB of LZ77 streams that nothing points at and that do not fill their gap exactly
  (e.g. `0x082B92F4`). Most are 30x20 tile maps (1,200 bytes) or whole tile sheets.
- The meanings of the fields of the record tables (stats, growths...).
- Many small runs (under 1 KB) between known objects: 15,000 unknown runs in all, most of
  them under 256 bytes.

## Next

- Link the graphics to their palettes and to the code that loads them, to export real images
  instead of grey previews.
- Read the families above.
- Split the code block into modules (`progress/code_map.json`).
