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
