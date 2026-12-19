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
| Code (Thumb + ARM) | 719,436 | 4.3% |
| Literal pools | 67,432 | 0.4% |
| Switch tables | 11,488 | 0.1% |
| BIOS-compressed streams (LZ77, RLE) | 7,081,980 | 42.2% |
| Sound ([formats/sound.md](formats/sound.md)) | 4,664,828 | 27.8% |
| Text ([formats/text.md](formats/text.md)) | 637,554 | 3.8% |
| Uncompressed tiles | 962,005 | 5.7% |
| Sprite animations and definitions ([formats/sprites.md](formats/sprites.md)) | 318,473 | 1.9% |
| Events ([formats/events.md](formats/events.md)) | 269,934 | 1.6% |
| Tile maps | 243,895 | 1.5% |
| Tables | 192,063 | 1.1% |
| Task scripts, screen streams, frame lists | 67,254 | 0.4% |
| Palettes | 79,516 | 0.5% |
| Copies (link cable program, copy queue) | 24,175 | 0.1% |
| Address tables | 28,747 | 0.2% |
| Padding | 45,647 | 0.3% |
| Unused (filler, leftover program, stale copies, unreferenced objects) | 1,362,597 | 8.1% |
| Unknown | 0 | 0.0% |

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

### Status: every byte classified

Since 2026-12-19 every byte of the ROM has a kind. "Classified" means that each object has an
address, a size and a kind with a reason recorded (a reader in `tools/`, or a line of
`tools/found.txt` that names the code that reads it). It does not mean that every field of every
record is understood.

How the last 0.6 MB were found:

- Readers and rules described above (portraits, quote tables, menus, battle effects, link cable
  program, unreferenced objects next to used ones).
- `tools/found.txt`: 2,095 objects identified one by one, by reading the code behind each
  remaining literal, pointer table or record field. Each line gives its evidence.

What to keep in mind:

- Weaker evidence: in 222 lines of `found.txt` nothing points at the object (unused data:
  leftover functions, palettes, frames, stale copies); their size comes from their layout and
  from the objects around them. 16 lines are marked "unproven": the format fits but nothing
  confirms it (for example the four 128-byte tables of 0/1/2 bytes at `0x0869D3B8`, which look
  like key-split tables that no voice uses).
- Two stale copies from an older build sit at the end of the data: `0x08CF6A94`-`0x08CFA1F0`
  (data of the module at `0x080B6000`, aligned object by object with the live data at
  `0x08CED564`; the older build lacks one command in each of two task scripts) and
  `0x08CFA1F0`-`0x08CFFFB4` (link cable program and C library data, relocated by `+0x9520`).
- Known errors of the automatic rules, which do not change the totals but give some bytes the
  wrong kind: a 555-byte LZ77 run at `0x081FBF70` is two streams; a few sprite frames start one
  to three bytes earlier than their run; some event scripts stop at opcode `0x0A` before their
  real end; tile map entries and pixel rows read as pointers or padding are now corrected only
  where `found.txt` covers them. `found.txt` lists these in its evidence column.
- `tools/events.py` does not yet follow the condition table `0x08C9EA2C`, movement step lists
  and map object lists; `found.txt` covers them for now.

## Next

- Link the graphics to their palettes and to the code that loads them, to export real images
  instead of grey previews.
- Turn the families found one by one into readers (event movement lists, map object lists,
  scene records), and fix the rule errors listed above.
- Split the code block into modules (`progress/code_map.json`).
