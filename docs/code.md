# The code: compiler and build flags (USA)

What the shapes of the machine code say about how the game was built. Everything here was
measured on the player's own dump with `tools/thumb.py` and the code map
(`build/codemap.json`, see [rommap.md](rommap.md)); no other team's work was used.

## The compiler: an old GCC Thumb back end

Counts over the 6,918 functions of the code block (`0x08000000`-`0x080C57D8`):

| Shape | Count | What it says |
|---|---:|---|
| Copy between low registers written `adds rD, rS, #0` | 30,507 | The GCC 2.x Thumb back end prints a move as `add rD, rS, #0`. Later GCC versions use `movs rD, rS` (encoded as `lsls rD, rS, #0`), which never occurs. |
| `movs rD, rS` / `lsls rD, rS, #0` | 0 | |
| Return through `pop {..., rX}` then `bx rX` | 5,311 functions | Thumb interworking (`-mthumb-interwork`): a return that may land in ARM code. |
| Return with `pop {..., pc}` | 99 functions | Code built without interworking (most of them in the C library, `0x080C0000`-`0x080C5630`). |
| `bl` used as a long branch inside a function | many | The old Thumb back end's "far jump" for branches out of range of `b`. |
| Shifts by 16 or 24 (`lsls` 4,997, `lsrs`/`asrs` 3,900) | 8,897 | Truncation to 16 and 8 bits after arithmetic, as GCC 2.x emits for `short`/`char` values. |
| Literal pools right after the function, `.align 2` filled with `0x0000` | everywhere | GCC's constant pools. |

This matches the GCC 2.9x-based compiler used for GBA games of that time, `agbcc`, which the
project is allowed to use for matching (see [cleanroom.md](cleanroom.md)). Whether a given
function matches will be decided by compiling it, not by these counts.

## Optimization levels

Functions do not all come from the same flags:

| Prologue shape | Functions | Where |
|---|---:|---|
| `push {..., lr}`, no frame pointer (optimized) | 6,101 | everywhere |
| `push {r7, lr}` ... `mov r7, sp` / `add r7, sp, #n`, every argument stored to the frame and reloaded before each use (unoptimized, `-O0`) | 595 | `0x08000B58`-`0x08004408`, `0x0806BA4C`-`0x080780C4`, `0x080B0320`-`0x080B2F94`, and `0x0803F828` |
| Leaf, no `push` | 206 | everywhere |

So at least three ranges of source files were built without optimization (for example the
copy queue `0x08003078` and the drawing wrapper `0x08004388`), and the rest with optimization
(probably `-O2`). Each file has to be matched with its own flags: the boundaries above are the
first guess at where files start and end.

Some unoptimized functions also keep dead branches: an unconditional `b` right after another
`b` or a literal pool, which nothing reaches (listed in `tools/found.txt`).

## Libraries linked in

- **A C library** at `0x080C0000`-`0x080C5630`, built without interworking. Its data sits at
  `0x08CF634C`-`0x08CF6A94` and holds a malloc state laid out as in Doug Lea's malloc (bin
  heads that point at themselves, a trim threshold of `0x20000`, an initial break of -1), and
  the formatting tables of a `printf` (powers of ten up to 1e22, a locale record) at
  `0x08B85698`. This is a newlib-style library: once its version is known, its functions do
  not need to be decompiled.
- **The sound engine** around `0x080BD000`-`0x080C0000`: ARM and Thumb routines, track command
  handler tables (`0x08677394`, `0x08677618`), BIOS calls (`swi 0x2A`), and a RAM image of its
  work area at `0x08FFF6E0` left at the end of the ROM.
- **BIOS wrappers** at `0x080BFA0C`-`0x080BFC74` (CpuSet, CpuFastSet, LZ77, RLE, soft reset) and
  the call-through-register veneers `bx r0`...`bx r7` used for function pointers.
- **Thumb-to-ARM veneers** at the end of the code block (`bx pc`, `nop`, ARM `b`).

## Next

- Build agbcc locally in `compilers/` (never committed) with the ARM binutils, and write
  `tools/match.py`: compile one C function with given flags, assemble it, and compare its bytes
  with the ROM.
- Start with small leaf functions of the optimized code and one function of each unoptimized
  range, to confirm the flags of each range.
