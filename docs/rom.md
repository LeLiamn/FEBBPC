# The releases and the cartridge

The game is a 128 Mbit (16 MB) GBA cartridge. On the GBA, the cartridge *is* the executable: the
ROM is mapped at `0x08000000` and the CPU runs from it directly, with no file system.

Every value below comes from the player's own dumps, read with `tools/rom_info.py`. A checksum
only enters UPP's manifest once it has been compared with the No-Intro entry.

| Release | Game code | Version | Size | Save chip | SHA-1 | No-Intro |
|---|---|---|---|---|---|---|
| USA | `AE7E` | 0 | 16,777,216 | FRAM 32 KB (`SRAM_F_V102`) | `c735fdbb9e8abe19e0c6a44708df19acc962e204` | to check |
| Japan | | | | | | not dumped yet |
| Europe | | | | | | not dumped yet |

## USA (`AE7E`)

- Header title `FIREEMBLEME`, maker code `01`, header check byte `0xd1` (correct).
- CRC32 `2a524221`, MD5 `f1a1b9742fcd467a531dd4314c4e7d19`.
- The first word branches to the start-up code at `0x080000c0`, just after the header.
- The ROM fills the whole 16 MB: there is no padding at the end.
- The backup-memory library ID `SRAM_F_V102` (at ROM offset `0xb855a4`) means FRAM, which the
  game reads and writes like a 32 KB SRAM.
- No compiler string and no source file name in the ROM. The compiler has to be told from the
  code's shape (prologues, register use, literal pools).

## Why three releases

The aim is to play all three. Each one is a different ROM with its own addresses, so the
decompilation will name functions by the address in one reference release and keep a table of
where each function sits in the other two. Which release is the reference is decided once all
three dumps are in hand.
