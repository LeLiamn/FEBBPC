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
   - **Objects nothing points at.** Unused objects sit next to used ones of the same kind.
     Each rule below was checked against the whole ROM:
     - LZ77 streams that lie wholly in unclassified bytes, are 128+ bytes long and really
       compress (packed size at most 90% of the unpacked size; bytes that decode by chance
       come out as mostly literals, longer than their unpacked size);
     - tile maps (header width-1, height-1, then the entries) that fill a whole unclassified
       run of 64+ bytes exactly, alone or several in a row;
     - sprite frames, task scripts and voice group entries that fill a gap next to an object
       of the same kind exactly;
     - compact sprite animations (the strict reader of [formats/sprites.md](formats/sprites.md))
       at any 4-aligned start inside a gap;
     - palettes: a gap of whole 32-byte palettes between two graphics objects, every colour
       with bit 15 clear and at least 4 colours (by chance: once in 65,536 per palette).
   - **Battle effect frame lists**: `0x080506E4` steps through 4-byte entries {s16 frame,
     u16 duration}; frame -1, -4, -5 or -6 ends a list, -2 loops to its start, -3 goes back one
     entry. All 86 calls sit in `0x0804F4B8`-`0x0806A86C`; the targets of that code's
     literals that read as such a list are counted (112 lists).
   - **Records half read**: pieces of one size (64 bytes at most) that come back at a constant
     period between pointer runs, 3 times or more, are the other fields of the same records.
   - **Alignment**: 1-3 zero bytes between two known objects, ending on a 4-byte boundary.
   - **Objects identified one by one** (`tools/found.txt`, loaded by `tools/rodata.py`): each
     line gives an address, a size, a kind and the evidence (the code that reads the object
     and how its size follows). Most come from reading the code behind each remaining literal;
     they include missed leaf functions, sprite definitions, tables walked to an end marker,
     strings and palettes.
   - **Battle effects** (`tools/effects.py`): each effect's creating function, task script and
     per-frame handler are followed; per-frame palettes and raw 30x20 tile maps are sized from
     the frame list's highest frame.
   - **Fixed blocks** (`tools/rodata.py`): blocks whose address and size come from the code
     that reads them, e.g. the 192 icons at `0x080C5EA4` (`0x08004DEC`: `+ 128 * icon`) and
     the sine table at `0x080C5A48`.

## Results

The map also uses the readers of docs/formats/ (text, sound, task scripts, palettes, tile maps,
tables read in the code):

| Kind | Bytes | Share |
|---|---:|---:|
| Header | 192 | 0.0% |
| Code (Thumb + ARM) | 707,640 | 4.2% |
| Literal pools | 67,428 | 0.4% |
| Switch tables | 11,488 | 0.1% |
| BIOS-compressed streams (LZ77, RLE) | 7,124,774 | 42.5% |
| Sound ([formats/sound.md](formats/sound.md)) | 4,664,828 | 27.8% |
| Text ([formats/text.md](formats/text.md)) | 635,507 | 3.8% |
| Uncompressed tiles (world map, map tile animations, screen streams, portraits, icons) | 949,045 | 5.7% |
| Sprite animations ([formats/sprites.md](formats/sprites.md)) | 306,070 | 1.8% |
| Events ([formats/events.md](formats/events.md)) | 260,804 | 1.6% |
| Tile maps | 226,832 | 1.4% |
| Tables ([formats/tables.md](formats/tables.md), record lists) | 169,324 | 1.0% |
| Task scripts and screen streams ([formats/objects.md](formats/objects.md), [formats/screens.md](formats/screens.md)) | 60,780 | 0.4% |
| Palettes | 61,360 | 0.4% |
| Plain copies | 2,035 | 0.0% |
| Pointer tables | 33,692 | 0.2% |
| Padding | 55,484 | 0.3% |
| Unused space (filler, a leftover program) | 1,314,022 | 7.8% |
| Unknown | 125,911 | 0.8% |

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
- **A leftover program** at `0x08FE0000`-`0x08FE3090`: ARM branch vectors, then Thumb and ARM
  code whose 188 internal addresses point into `0x09FE0000`-`0x09FEFFFF`, where it was linked
  (this ROM ends at `0x08FFFFFF`). Nothing in the game points at it: it is not part of the game
  (probably a development tool), and is counted as unused.

### What is left (126 KB, 1,457 runs)

Solved since the first pass: the world map tiles and screen tile maps, the map tile animations
(used and unused tables), the sprite scripts, frames and compact animations, the LZ77 streams
reached from inside other streams, two link-cable programs, the world map scenes, the screen
animation streams, the named battle tables, the portraits (`0x08C96584`), the icons, the quote
tables, a debug table of unit names, record lists cut up by pointer tables, and the unused
objects found next to used ones.

Still to read (most runs are under 256 bytes). 89 KB of it is reached by something (56 KB by
a code literal), 37 KB by nothing at all. Most of the reached part belongs to the battle
effects: each effect task stores its own data in its object (`+0x48` frame list, `+0x4C` and
`+0x50` tile maps, tiles or palettes) and has its own handler, so each needs its handler read.
That is best done while decompiling those functions.

- The cluster around `0x08CF7000`-`0x08CFA000` (lists of text numbers, task scripts and records
  of mixed sizes, nothing points at most of it), and the one around `0x08B90000`.
- Raw tile map blocks without a header used by battle effects (`0x0826B454`, `0x0826BDB4`,
  passed by `0x0805D070`): parts of them were taken for pointer runs.
- The pairs of table `0x08C9D174` (an LZ77 stream and a table of 16-bit offsets,
  `0x0806D574`), `0x08BB7280` (`0x0806877C`, `0x080591BC`), and the tables around
  `0x083FC000` that mix RAM and ROM addresses.
- Event data not read yet: movement step lists (opcodes `0x25`, `0x28`, `0x2B`, `0x2C`) and
  text lists in front of some scripts.
- Constant data after the code block (`0x080C5830`-`0x080CD000`): tables of RAM addresses
  and tiles, each reached from one literal.
- The meanings of the fields of the record tables (stats, growths...).

## Next

- Link the graphics to their palettes and to the code that loads them, to export real images
  instead of grey previews.
- Read the families above.
- Split the code block into modules (`progress/code_map.json`).
