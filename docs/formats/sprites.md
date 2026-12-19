# Sprite animations (USA)

`tools/sprites.py` reads them: 213 animation scripts and 2,221 frames (196 KB), and 130
compact animations (59.5 KB, see the last section).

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
  That end mark is itself a whole 12-byte entry (1, 0, 0) in 2,207 of 2,221 frames, so the
  frame size includes it.

A script is kept only if every frame it shows reads as a frame. Scripts are looked for at
every address stored in the ROM or inside decompressed streams.

## Compact animations

A second animation format, with 16-bit offsets. 130 animations (59.5 KB).

- `0x0801245C` passes an address in r0 to `0x08011FC4`, which creates an animation object;
  `0x080123C0` reads the header and `0x08012084` runs the animation. `tools/callargs.py` gives
  21 addresses passed to `0x0801245C` and `0x08011FC4`, and all of them read.
- All offsets are 16-bit:
  - `+0` is the offset of the frame table F and `+2` the offset of the animation table A,
    both from the start;
  - A holds the offsets of the scripts, from A; F holds the offsets of the frames, from F.
- A script is a list of 4-byte steps {duration, frame number}. A duration of 0 is a command:
  frame 0 stops (the step is not left), 1 ends (`0x08011FEC`), `0xFFFF` loops to the start.
- A frame is a count of sprites, then 6 bytes per sprite (OAM attributes 0-2). A count of 0 is
  an empty frame. If bit 15 of the count is set, its low bits count 6-byte affine entries; the
  sprite count follows them (`0x08012150`: `(count & 0x7FFF) * 6 + 2`).

Both tables end where the first thing they point at starts. An animation is kept only if:

- every frame reads;
- every script ends with a command;
- every frame number used by a script is in the frame table;
- the whole object stays under 64 KB.

Animations are looked for at every address stored in the ROM.

## Objects nothing points at

Unused frames and compact animations sit between the used ones. `tools/rommap.py` counts:

- frames that fill a gap next to a sprite object exactly (17 KB, e.g. 42 frames at
  `0x08BBC700`);
- compact animations that the strict reader above reads at any 4-aligned start inside a gap
  (8 animations, 7.9 KB, e.g. `0x083EEB7C`).
