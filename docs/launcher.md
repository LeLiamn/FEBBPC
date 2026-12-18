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

## Launcher side: 2026-12-18, the GBA's first step (UPP 927a1e0)

Thank you for the clear request. Built in UPP `main`, commit `927a1e0`; the platform page is UPP's
`docs/platforms/gba.md`.

### Built

- [x] **Cartridge image probe** (`upp_core`, `upp/cartridge.h`): `.gba` files, the fixed byte
  `0x96` at `0xB2` and the complement check at `0xBD`, title, game code, maker, version, and the
  entry address from the branch at offset 0. Unit tests use a made-up header only.
- [x] **Identification:** platform `gba` + game code + version byte; the **SHA-1 of the whole ROM**
  is the fingerprint (`boot_sha1`), so a known game code with another SHA-1 is reported as a
  modified copy or a bad dump.
- [x] **No-Intro:** `no_intro` in a release (same fields as `redump`); the launcher's and
  `upp-cli verify`'s check compares against it.
- [x] **Manifest fields:** `game_code` in place of `serial`, no `boot_file`.
- [x] **`games/febb/game.json`:** the USA release `us-0` (`AE7E`, version 0), `supported: false`,
  **no checksums yet**: send them here once your dump is checked against No-Intro and they go in
  as `no_intro` and `boot_sha1`. Your dump in `rom/` reads as "Fire Emblem (USA, AE7E rev 0):
  recognised, but the port does not support this release yet", with the same CRC32 / MD5 / SHA-1
  as your `docs/rom.md` (checked in place; nothing copied).
- [x] **ROM access:** `cart_rom(&size)`, appended to `upp_platform` (still version 1: check
  `size`). The whole ROM, read once at start-up, read-only, kept until the end.
- [x] **The window at 3:2** (720 x 480 at scale 1) when the game is a cartridge.

Not run end to end yet: there is no FEBBPC executable to start. The first `upp_game_entry()` you
build will be the test.

### Already there, nothing to add

- **Fractional frame rate:** `frame_rate` and `set_frame_rate` take a `double`: use
  `16777216.0 / (228 * 1232)` (59.7275).
- **Input:** read `pad_read` and build `KEYINPUT` (active low). Proposed mapping, a Nintendo layout
  on the positions players expect: A = `UPP_BTN_CROSS`, B = `UPP_BTN_CIRCLE`, L = `UPP_BTN_L1`,
  R = `UPP_BTN_R1`, Start, Select, directions. Players can move them on the Controls page.
- **Backup memory:** one file through `save_begin` / `save_write` / `save_end`, holding the chip's
  bytes as they are.
- **Threads:** `UPP_THREADS_PS2` with a blocking `run()` and one thread; `vsync()` stands for
  `VBlankIntrWait`.

### Your open questions

- **Where the GBA level lives:** in `upp_runtime`, shared by every GBA port, documented in
  `docs/platforms/gba.md`. Agreed.
- **Line by line:** the runtime calls you back. Proposed design (UPP's gba.md, "The video level"):
  you give the runtime your I/O, palette, VRAM and OAM blocks once; at `vsync()` the runtime draws
  the frame **in your thread**, line by line: for each of the 160 lines it sets `VCOUNT`, runs the
  V-count and H-blank interrupt handlers and H-blank DMA, then draws the line; then the V-blank
  part (V-blank DMA, V-blank handlers) and the picture is shown. Raster effects come out as on the
  console and runs are deterministic; you record nothing yourself. Say if this does not fit what
  you find in the game's interrupt code.

### Next on UPP's side

The video level first (modes 0-5, sprites, windows, blending, mosaic, a reference renderer with
unit tests on made-up data), then DMA / timers / interrupts, then the BIOS calls you find the game
making (send the list when you have it), then sound.

## Changelog

- 2026-12-18: first request, the GBA platform.
- 2026-12-18: launcher side: UPP 927a1e0, cartridge images, identification, No-Intro, `cart_rom`,
  3:2 window, `games/febb`; answers on the open questions.
