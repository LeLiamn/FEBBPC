# Screen animation streams (USA)

`tools/screens.py` reads them. They animate full-screen scenes by loading tiles, tile maps and
palettes frame by frame.

## How it was found

- The data near `0x08CEF000` was loaded by code (`0x080BA6D8`, `0x080BC30C`, `0x0807B818`
  and others). It holds runs of three words: a small number, a ROM address and a size.
- Each of these functions passes the address in r0 to `0x080AA78C`. That function starts a
  task (task script `0x08CE4CB0`, [objects.md](objects.md)) and keeps the address at `+0x2C`.
- The task calls `0x080AA4E4` every frame. It reads one 12-byte command, or several:

| Offset | Size | Meaning |
|---|---|---|
| `+0` | byte | type |
| `+4` | word | ROM address (types 0-3) |
| `+8` | 16 bits | size, see below |
| `+0xA` | byte | frames to wait before the next command, or loop count (type 5) |

| Type | Action |
|---|---|
| 0 | copy raw tiles with CpuFastSet (`0x080BFA0C`); size in bytes |
| 1 | decompress tiles (`0x08013168`); size = bytes the destination moves on |
| 2 | decompress a tile map and draw it (`0x080AACD8`, then the tile map drawer `0x080C57B4`) |
| 3 | load palettes (`0x08001084`); size = number of 32-byte palettes |
| 4 | loop start |
| 5 | loop back to the last type 4 |
| 6 | stop on this command |
| 8 | wait on a sound |
| 9, 10 | end the task |

## Reading

Every ROM word that points at a 4-aligned address is tried. A stream is kept only if:

- it reads to an end command (6, 9 or 10);
- every type is one of those above, and bytes 1-3 of each command are zero;
- types 0-3 point into the ROM, and types 0 and 3 have a non-zero size.

A single end command alone is not kept. The tiles of type 0 and the palettes of type 3 are
counted with their stream. Types 1 and 2 point at compressed streams, which are already counted.

## Counts

| Object | Count | Bytes |
|---|---:|---:|
| Streams | 9 | 7,356 |
| Raw tile blocks | 10 | 79,808 |
| Palettes | 7 | 224 |

All 7 calls to `0x080AA78C` that `tools/callargs.py` resolves are among the 9 streams. The other
two are a stream that a data word points at, and a tail inside another stream. The raw tile
blocks are the large unreferenced runs at `0x08659CDC`, `0x0865E1C4` and `0x086626A8`, read in
halves of `0x2000` bytes.
