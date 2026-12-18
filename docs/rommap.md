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

## Results

| Kind | Bytes | Share |
|---|---:|---:|
| Header | 192 | 0.0% |
| Code (Thumb + ARM) | 707,640 | 4.2% |
| Literal pools | 67,428 | 0.4% |
| Switch tables | 11,488 | 0.1% |
| BIOS-compressed streams (LZ77, RLE) | 6,149,633 | 36.7% |
| Pointer tables (1,599 tables) | 83,208 | 0.5% |
| Padding | 532,124 | 3.2% |
| Unknown | 9,225,503 | 55.0% |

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
  (probably tile maps or other tables). Their palettes and users are not linked yet.
- **250 LZ77 streams of 8,192 bytes** around `0x08E10000`-`0x08F40000` are **not** pointed at
  directly: something reaches them through offsets or computed addresses (to find in the code).
- **Signed 8-bit PCM** (small steps from one byte to the next): large runs such as
  `0x086AB827` and `0x0881B460`. These are sound samples; their headers and the sound driver
  are next to study.
- **`0x08AEAE8C`, 609 KB with near-maximal entropy (7.97 bits per byte)**: compressed with
  something that is not a BIOS format. Its reader has to be found in the code.
- **`0x085744DC`, 282 KB of 16-bit words** counting up with flag bits (`0x1260`, `0x1261`...):
  looks like tile maps or glyph tables.

## Next

- Link the graphics to their palettes and to the code that loads them (who passes each pointer
  to the LZ77 routine).
- Find the sound driver and the sample, instrument and song headers.
- Find the reader of the high-entropy block at `0x08AEAE8C`.
- Split the code block into modules (`progress/code_map.json`).
