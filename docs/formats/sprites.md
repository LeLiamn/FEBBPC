# Sprite animations (USA)

`tools/sprites.py` reads them. 213 animation scripts and 2,221 frames (196 KB).

## How it was found

- `0x0805041C` (and others) pass an address to `0x08006594`, which sets up an animation object
  and stores the address as its script (offsets `0x20` and `0x24`).
- `0x08006688` runs the script one 32-bit word at a time:
  - bit 31 clear: show a frame; frame address = `word & 0x0FFFFFFC` (mask read from the code),
    duration from bits 26-28 and 0-1. That is why these words look like odd addresses;
  - bits 31 and 30 set: bits 28-29 = 0 calls a function, 1 jumps to another script;
  - bit 31 set, bit 30 clear: a command in bits 24-29, through a 7-entry jump table:
    0 stays on itself (the animation stops), 1 ends, 2 loops to the start, 3 moves,
    4 waits, 5 plays a sound, 6 shows a frame with its tiles (two more words).
- `0x08006850` draws a frame: if the top half of the first word is `0xFFFF`, the low half
  counts 12-byte affine entries; then come 12-byte sprite entries until a word equal to 1.

A script is kept only if every frame it shows reads as a frame. Scripts are looked for at
every address stored in the ROM or inside decompressed streams.
