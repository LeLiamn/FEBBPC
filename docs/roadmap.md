# Roadmap

State on 2026-12-18. Update this page as steps are done.

## Done

- Repository layout (`tools/`, `docs/`, `docs/formats/`, `src/`, `port/`, `progress/`) and a
  `.gitignore` that keeps every game file out (`rom/`, `*.gba`, `*.sav`, `compilers/`, `build/`).
- Clean-room policy and its exposure log ([cleanroom.md](cleanroom.md)). agbcc is allowed for
  matching.
- `tools/rom_info.py`: the USA release (`AE7E` rev 0) is identified ([rom.md](rom.md)).
- The PC memory model is planned ([port.md](port.md)), and the first request for a GBA platform
  has been sent to UPP ([launcher.md](launcher.md)).
- Progress tracking: `tools/progress.py` writes `progress/report.json` (version `us`), and the
  `Progress report` workflow sends it to decompilati.onl (needs the `DECOMP_API_KEY` repository
  secret). The code total is the whole ROM until the ROM map splits code from data.

- ROM map ([rommap.md](rommap.md)): BIOS-compressed streams, the code block (6,917 functions,
  97% of it accounted for), pointer tables; the compressed streams can be extracted
  (`tools/extract.py`). The progress report now counts the real code block.

## Next

1. **Check the USA dump against No-Intro** (CRC32 / SHA-1 in [rom.md](rom.md)).
2. **Dump the Japanese and European cartridges**, identify them with `rom_info.py`, and fill
   [rom.md](rom.md).
3. **Identify the compiler from the code**: first pass done in [code.md](code.md) (an old GCC
   Thumb back end, agbcc-like; three unoptimized ranges; a newlib-style C library). Seen so far: most
   functions are optimized, but some are not. For example `0x08074554` stores every argument
   to a stack frame addressed through `r7` (`add r7, sp, #8`) and reloads it before each use,
   the shape of an unoptimized build. Some files were built with other flags, and each will
   have to be matched with its own. The code at `0x080C0000`-`0x080C4000` is a C library
   linked at the end of the code: its data sits at `0x08CF634C`-`0x08CF6A94` and includes a
   malloc state laid out as in Doug Lea's malloc (bin heads pointing at themselves, a trim
   threshold of `0x20000`, an initial break of -1), as in newlib. Identifying the library
   version tells which functions do not need to be decompiled.
4. **Build agbcc locally** in `compilers/` (never committed), and set up a script that compiles
   one function and compares it with the ROM bytes, from the start (the lesson from SW2EPC).
5. **Data:** link graphics to palettes and loaders, decode the sound (driver, samples, songs),
   find the reader of the high-entropy block at `0x08AEAE8C` ([rommap.md](rommap.md)), and
   `badges.py` adapted from SW2EPC.
6. **Ghidra in headless mode** on the ROM (ARM:LE:32:v4t, base `0x08000000`) as a rough draft,
   never published as is.
7. **Map the code**: the start-up code, interrupt handlers, main loop, the SDK libraries (sound,
   backup memory), then the game's own modules.
8. **Pick the reference release** once all three dumps are in hand, and start the address table
   between the releases.
9. **UPP side:** a `docs/platforms/gba.md` page and a cartridge probe in `upp_core`, then the
   video level (the first screen) in `upp_runtime`.
