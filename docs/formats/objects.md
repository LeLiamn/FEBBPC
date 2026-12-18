# Data found through the code that uses it

`tools/callargs.py` works out the constant arguments of every `bl` call (25,914 calls) from the
straight-line code before it. `tools/objects.py` then reads the data passed to the consumers
below, with sizes taken from the arguments or from the data itself.

## Task scripts

- Started by `0x08004494` (script, parent), and also passed to `0x080044F8`, `0x0800486C`,
  `0x08004794`, `0x080046A8` (r0 and r1) and `0x08004758` (r1). `0x08004494` allocates an object
  and stores the script address at offsets 0 and 4 (start and current command).
- A command is 8 bytes: 16-bit opcode, 16-bit argument, 32-bit address. Opcode 0 ends the
  script. The interpreter's handler table at `0x08B858A4` holds 26 Thumb addresses, so opcodes
  are 0-25.
- Measured over the 768 scripts passed directly: opcodes 2, 3, 4, 20, 22 and 24 carry a function
  address; opcodes 5, 6, 8, 9 and 13 carry the address of another script; 11, 12, 14, 15, 16, 17,
  23 and 25 carry none.
- 803 scripts, 50,576 bytes.

## Palettes

- `0x08001084` (source, offset, size in bytes): copies into the palette buffer with CpuSet.
- `0x080505F0`, `0x08050634` (source, size): copy with CpuSet, then mark the palettes for upload
  (`0x0800105C`).
- 255 palettes passed as constants.

## Plain copies

- `0x080BFF98` (destination, source, size), and the BIOS wrappers `0x080BFA0C` (CpuFastSet) and
  `0x080BFA10` (CpuSet: count in bits 0-20, 32-bit units if bit 26, fill if bit 24).

## The decompression dispatcher

`0x08013168` (source, destination) picks a routine from the table at `0x08B928BC` by the
stream's header type and by whether the destination is VRAM: type `0x00` is plain data behind a
size header (`0x080130F4`), `0x10` LZ77 (BIOS), `0x20` Huffman (BIOS), `0x30` RLE (BIOS). It has
294 callers; the 162 constant sources are all LZ77/RLE streams already in the map.
