# Clean-room policy

FEBBPC finds everything on its own. Other teams have worked on this game and its series. Their
work is not read, copied or adapted here, even where its licence would allow it. This page says
what counts as a source, and logs what was seen anyway.

## Allowed sources

- **The player's own dumps** of the three releases: the code, the data, and what they show when
  run.
- **Public hardware documentation** of the Game Boy Advance and its CPU: GBATEK, ARM's
  architecture and ARM7TDMI manuals, the Thumb instruction set reference.
- **General-purpose tools** that are not about this game: disassemblers and decompilers (Ghidra,
  objdump, m2c), compilers and binutils, an emulator used as a black box to compare behaviour
  (for example mGBA), and our own scripts.
- **Catalogue facts**: the No-Intro database entries (sizes and checksums of each dump), release
  dates and titles.
- **Our own earlier projects** (SW2EPC, UPP) for methods and tools that are not about this game.

## Forbidden sources

- Decompilations, disassemblies and ports of this game or of the other Fire Emblem games on the
  GBA (their code, symbol and function names, struct layouts, file splits, notes and docs).
- ROM-hacking documentation of these games (data tables, format write-ups, editors' sources).
- Anything that ships game data.

When a name, a layout or a format is found here, the commit or the doc says how it was found
(disassembly, a data dump, a test run).

## Decisions

- **2026-12-18, the matching compiler.** The original compiler is Nintendo's SDK build of GCC for
  ARM, which is not available. The project owner allows **agbcc**, the rebuild of that compiler
  made by the GBA decompilation community: it is a tool, not work on this game. It is downloaded
  and built locally (`compilers/`, ignored by git), never committed. Only the compiler is used,
  not the decompilation projects that ship it.

## Model knowledge

The assistant that writes much of this project was trained on public text, which may include
ROM-hacking notes about these games. That knowledge is not used as a source: an address, a
format or a name only enters this repository once it has been found again in the player's dump,
and the doc or commit says how (a scan, a disassembly, a test run).

## Exposure log

Anything seen from a forbidden source, so that nobody mistakes it for our own findings.

- **2026-12-18, project set-up.** To check whether the game was already being worked on (step 1 of
  every project), the README files of five public FE7 projects were read: three decompilations
  (Japanese, American and European releases), one disassembly and one C++ port of the American
  release. They give release game codes, ROM checksums, function counts and a compiler flag. None
  of it is used: game codes and checksums in this repository come from the player's own dumps and
  are checked against No-Intro. No source file of those projects was opened.
