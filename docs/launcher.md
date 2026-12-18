# Notes for the UPP launcher

This file is how FEBBPC and UPP talk to each other: dated sections, *This project* for requests
and *Launcher side* for answers, and a changelog at the end. The authoritative interface is UPP's
`include/upp/upp.h`; this project adapts when it changes.

FEBBPC is UPP's **first Game Boy Advance game**, and its first cartridge game. Every request below
is written for any GBA game, never as a special case for this one.

## This project: 2026-12-18, a new platform (Game Boy Advance)

Hardware facts are from GBATEK. They must be checked against it before code depends on them.

### Launcher and `upp_core`

- [ ] **A cartridge image probe.** A `.gba` file has no file system: the header at offset 0 gives
  the title (`0xA0`, 12 bytes), the game code (`0xAC`, 4 bytes, the last letter is the region),
  the maker code (`0xB0`), the version (`0xBC`) and a check byte (`0xBD`). The fixed byte `0x96`
  at `0xB2` and a correct check byte make a good test that the file is a GBA ROM.
- [ ] **Identification.** A release is matched by platform + game code + version. The whole ROM
  plays the role of the boot executable: its SHA-1 tells a good dump from a modified or bad one.
- [ ] **Verification against No-Intro** in place of Redump: the manifest needs a `no_intro` block
  (`size`, `crc32`, `md5`, `sha1`) next to `redump`. Reading a 16 to 32 MB file is instant, so it
  can be checked every time.
- [ ] **Manifest fields** for cartridges: `game_code` in place of `serial`, and no `boot_file`.

### `upp_runtime`

- [ ] **ROM access.** The port needs the whole ROM in memory, read-only (the CPU runs from it and
  the data tables point into it): one call that returns its bytes and size.
- [ ] **Video.** 240 x 160 pixels, 15-bit colour. A frame is 228 lines of 1,232 cycles at
  16.78 MHz, which is about 59.73 frames per second: `set_frame_rate` needs a fractional rate.
- [ ] **A GBA video level (PPU), with a reference renderer.** Modes 0 to 5 (tiled backgrounds,
  rotated and scaled backgrounds, bitmaps), sprites (normal and affine), windows, colour effects
  (blending, fade), mosaic. It must draw **line by line**, because games change registers between
  lines (H-blank interrupts and H-blank DMA) for raster effects.
- [ ] **A GBA sound level.** Two 8-bit PCM channels (Direct Sound A and B) fed through FIFOs by DMA
  on timer overflow, plus the four tone and noise channels of the older Game Boy, mixed and pushed
  to `audio_push`. Most games mix their music in software into the PCM channels.
- [ ] **DMA (4 channels) and timers (4)** with their start conditions (now, V-blank, H-blank,
  sound FIFO).
- [ ] **Interrupts.** V-blank, H-blank, V-count match, timers, DMA, keypad, serial, cartridge:
  callbacks in interrupt context, like `vblank_add` today, and the `IE` / `IF` / `IME` registers.
- [ ] **BIOS calls in C** (no BIOS file is ever shipped or loaded): waiting for an interrupt
  (`Halt`, `IntrWait`, `VBlankIntrWait`), division, square root, arc tangent, memory copy and fill
  (`CpuSet`, `CpuFastSet`), decompression (LZ77, run-length, Huffman, bit unpacking), affine set-up
  (`BgAffineSet`, `ObjAffineSet`), reset calls and the sound helpers. The list is checked against
  the calls the game actually makes.
- [ ] **Input.** Ten buttons: A, B, Select, Start, the four directions, L and R, read through the
  `KEYINPUT` register.
- [ ] **Backup memory.** SRAM / FRAM (32 KB), Flash (64 or 128 KB) or EEPROM (512 bytes or 8 KB),
  kept as one file in one save folder through the existing `save_*` calls. The save file should be
  the same bytes as the cartridge's chip, so a player can bring their own save across.
- [ ] **Threads.** The GBA has none: one main loop plus interrupt handlers. A blocking `run()` with
  `vsync()` standing for `VBlankIntrWait` should be enough.

### Open questions

- Should the GBA level live in `upp_runtime` (shared by every GBA port, as UPP's rules suggest),
  with a page `docs/platforms/gba.md` in UPP?
- Line-by-line drawing: the game's H-blank handlers must run between lines. Does the runtime call
  the port back once per line while it renders a frame, or does the port record the register
  changes per line?

## Changelog

- 2026-12-18: first request, the GBA platform.
