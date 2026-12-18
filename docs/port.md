# The PC port: memory model and conventions (plan)

Nothing is built yet. This page fixes the rules early, so that every function is written once in a
form that both the GBA build and the PC build accept (the lesson from SW2EPC). Hardware facts come
from GBATEK and must be checked against it before code depends on them.

## The GBA's address space

| Region | GBA address | Size | On the PC |
|---|---|---|---|
| BIOS | `0x00000000` | 16 KB | Not loaded. Its calls (SWI) are written in C in UPP's runtime |
| EWRAM (on board) | `0x02000000` | 256 KB | A block of the port's memory |
| IWRAM (in chip) | `0x03000000` | 32 KB | A block of the port's memory |
| I/O registers | `0x04000000` | 1 KB | A block read by the runtime's video and sound, plus write hooks |
| Palette | `0x05000000` | 1 KB | A block read by the runtime's video |
| VRAM | `0x06000000` | 96 KB | A block read by the runtime's video |
| OAM (sprites) | `0x07000000` | 1 KB | A block read by the runtime's video |
| Cartridge ROM | `0x08000000` | 16 MB here | The player's dump, loaded read-only |
| Cartridge save | `0x0E000000` | 32 KB here (FRAM) | A block saved to the player's save folder |

## The rules

- **Addresses stored in the game's data stay 32-bit GBA addresses** (`gbaptr`, a `u32`). The ROM's
  own tables are full of `0x08xxxxxx` pointers, and the RAM structures keep their GBA layout to
  the byte, so saves stay compatible with the cartridge.
- `GBA_PTR(a)` turns a GBA address into a native pointer (a table indexed by `a >> 24`, then an
  offset); `GBA_ADDR(p)` does the opposite. Native pointers exist only in local variables and
  parameters. On the GBA build both macros are plain casts.
- **I/O registers** are written through `REG_*` accessors. On the PC, writes with a side effect
  (starting a DMA or a timer, acknowledging an interrupt, feeding a sound FIFO, setting the save
  chip's state) call the runtime.
- **The same sources build for the GBA and the PC.** PC-only code sits in `#ifdef FEBB_PC` blocks.
- Functions and globals are named by address until their role is known: `func_0800XXXX`,
  `g_0200XXXX`, `g_0300XXXX`, `d_08XXXXXX` (data in the ROM).
- Code the game copies into IWRAM to run faster (ARM code) is decompiled once, at its ROM address,
  and called directly on the PC.

## Three releases

Each release has its own addresses. The sources are named after the reference release, and a table
gives each function's and each data's address in the other two. Differences between the releases
(text, fixes, removed code) are `#if` blocks on the release, and the PC port picks the release the
launcher recognised at start-up.
