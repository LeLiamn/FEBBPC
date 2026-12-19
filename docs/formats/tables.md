# Record tables (USA)

`tools/tables.py` reads them and writes `extracted/us/tables/*.json` (never committed), with
each record's raw bytes, its text numbers and their decoded text, and its pointer fields.

## How they were found

1. **Strides from the code.** Next to a table literal, `movs rX, #n` + `muls` gives the record
   size: 52 at `0x08BDCE4C` (indexed `(id - 1) * 52`, e.g. `0x0809A20A`), 84 at `0x08BE015C`
   (indexed `id * 84` for `id > 0`, `0x0801789E`).
2. **Counts from the data.** A byte field that counts 1, 2, 3... every *stride* bytes gives the
   number of records (offset 4 in both tables): 253 and 99. The same scan found 36-byte records
   right after them (offset 6 counts).
3. **Names from the text.** The first 16-bit field of each record is a text number
   ([text.md](text.md)): "Eliwood", "Hector", "Lyn"... in the first table, "Lord"... in the
   second, "Iron sword", "Slim sword"... in the third. That is what the names characters,
   classes and items rest on. The second 16-bit field is a description text.
4. **Sub-records.** For each field offset, the values that are ROM addresses were collected with
   the spacing between them: 65-byte arrays (one byte per terrain type, by the count), 12- and
   24-byte records; the list formats were read from the data.

## Tables

| Table | First record | Size | Records | Ids |
|---|---|---:|---:|---|
| Characters | `0x08BDCE4C` | 52 | 253 | 1-253 |
| Classes | `0x08BE01B0` | 84 | 99 | 1-99 |
| Items | `0x08BE222C` | 36 | 159 | 0-158 |

The classes table directly follows the characters table, and the items table the classes
table. The code addresses the classes as `0x08BE015C + id * 84`: there is no record 0.

## Pointer fields

| Field | Points at |
|---|---|
| Character `+0x2C` | a 24-byte record (48 distinct ones) |
| Class `+0x34` | a list of 4-byte entries ending with four zero bytes |
| Class `+0x38` to `+0x50` | 65-byte arrays (one byte per terrain type) |
| Item `+0x0C` | a 12-byte record (16 distinct ones) |
| Item `+0x10` | a list of bytes ending with zero |

The meaning of the other fields (stats, growth, weapon ranks...) is not named yet: it will be
from the code that reads each field.

## Chapters

67 records of 152 bytes at `0x08C9A200`, read through the getter `0x08031574` (`id * 0x98`).
Fields `+0x70`/`+0x72` and `+0x74`/`+0x76` are title texts ("Prologue: A Girl from the
Plains", "Ch. 1: Footsteps of Fate"...), `+0x8C`/`+0x8E` objective texts ("Seize the throne",
"Defeat enemy"). Records 48-66 have no title. The record list ends where the asset table
starts. `+0x00` points at an ASCII debug name ("E22)32", "T01)00", "test").

The bytes at `+0x04`-`+0x0B` and `+0x78` are indexes into the **chapter asset table** at
`0x08C9C9C8` (298 addresses, some empty):

| Field | Read by | Asset |
|---|---|---|
| `+0x04`, `+0x05`, `+0x07`, `+0x08` | `0x080191D4`, `0x08031584` | LZ77 streams (tiles, tile configuration, map) |
| `+0x06` | `0x08019214` | map palettes: 0x140 bytes copied at palette offset 0xC0 |
| `+0x09` | `0x0802D334` | tile animations: 8-byte entries (16-bit duration, 16-bit size, tile data address), ending with a zero entry; the tile data is uncompressed (the area at `0x08379B4C`) |
| `+0x0A` | `0x0802D34E` | palette animations: 8-byte entries (colours address, duration, colour count, first colour), ending with a zero entry |
| `+0x0B` | `0x080315A0` | map changes: 12-byte records (id, x, y, width, height, 3 bytes, tile entries address), ending with id `0xFF`; `width * height` 16-bit entries each |
| `+0x78` | `0x080315BC` | to read next |

## Battle tables with debug names

Three tables used by the battle code start with an 8-byte header (record count, then a size)
and give each record a 12-byte debug name in romanized Japanese or English (`erlm_sw1`,
`heichi1`, `lin`). They were found by searching for code literals that point at a short
lowercase name with a small count 8 bytes before it. The stride comes from the code that
indexes each table.

| Table | Records | Stride | Reader | Fields |
|---|---:|---:|---|---|
| `0x08E00008` battle animations | 162 | 32 | `0x08054A8C` (`lsls #5`) | `+0xC` table of 12 section offsets (indexed by a mode byte times 4; `0x60` bytes with the zero words after them, shorter when a stream follows sooner), `+0x10`-`+0x1C` LZ77 streams |
| `0x08FC0008` battle backgrounds | 106 | 24 | `0x0804D0B8` (×3, `lsls #3`) | `+0xC` LZ77 tiles, `+0x10` 32-byte palette |
| `0x08FD8008` battle palettes per character | 120 | 16 | `0x08054C3C` (`lsls #4`) | `+0xC` LZ77 stream of 160 bytes (5 palettes), unpacked by `0x080BFA28` |

The 32-byte palettes of the backgrounds sit just before the next LZ77 stream in 105 of 106
cases. The second header word is not used by these readers.

The battle palette table sat inside the near-uniform filler after `0x08F00000`. Once it was
counted, the filler around it was recognised too.

## Portraits

`0x08006B20` returns `0x08C96584 + 28 * id`. Id 0 is not a record (its bytes belong to what
comes before); ids 1-228 are. Each record:

| Offset | Field |
|---|---|
| `+0x00` | LZ77 portrait tiles, or 0 |
| `+0x04` | LZ77 mini portrait, or 0 |
| `+0x08` | 32-byte palette |
| `+0x0C` | `0x600` bytes of raw tiles (mouth and eye frames), or 0 |
| `+0x10` | LZ77 class card image, used when `+0x00` is 0 (33 records) |
| `+0x14` | 4 bytes: mouth x, y, eye x, y |
| `+0x18` | u32 flags |

The size of the mouth frames comes from the layout: every block runs `0x600` bytes up to the
next object. The palettes and mouth frames account for most of the zero-filled "padding" and
unknown runs that used to sit between the portrait streams.

## Tables walked by a loop

These tables have no count: the code walks them until an end record.

| Table | Record | End | Reader |
|---|---:|---|---|
| `0x08C99700` {u16, u16, LZ77} | 8 | 88 records (index masked with `0x7F`) | `0x08024D76` |
| `0x08C999C0` | 16 | first u16 = `0xFFFF` | `0x0806B9C8` |
| `0x08C9A1C0` | 8 | first byte = 0 | `0x0802699C` |
| `0x08C9EAF4`, `0x08C9F130` quotes | 12 | first byte = 0 | `0x08079320` |
| `0x08C9F16C`, `0x08C9F22C` quotes | 12 | first byte = 0 | `0x080793B0` |
| `0x08C9F2EC` quotes | 16 | first byte = 0 | `0x08079368` |
| `0x08C9EDA0` quotes | 16 | byte at `+1` = 0 | `0x080792EC` |
| `0x08C9F9F4` quotes | 20 | first byte = 0 | `0x08078A98` |

The quote records start with a unit, then a chapter (`0x43` matches any chapter, compared at
`0x08079302`), and hold text numbers and event addresses. Each table ends where the next one
starts.

## Other tables

- **Unused tile animation tables.** Tile animation tables of the chapter format (8-byte
  entries {duration, size, tiles}, ending with a zero entry) also sit unreferenced right after
  the used ones (`0x08B95E90`, `0x08B95F18`). After each table the reader tries to read another
  one: at least 2 entries, sizes a whole number of tiles, tiles 4-aligned in ROM.
- **Debug unit names** at `0x08C97F3C`: 253 records (as many as characters) of 12 bytes
  {number, class name, character name}. The names are 4-byte aligned ASCII strings at
  `0x083B7F4C`-`0x083B8A88` ("FIGHTER", "ELIWOD"). Nothing points at the table.
- **Class lists** at `0x08C97E90`-`0x08C97F3C`: bytes ending with 0. Items point at some
  (`+0x10`, compared at `0x08016864`), a pointer table in the code at `0x08027500` at others.
