# Chapter events (USA)

`tools/events.py` reads them from the chapter table ([tables.md](tables.md)).

## How it was found

- Chapter field `+0x78` indexes the chapter asset table and gives an **event block**, a run of
  addresses. `0x08030EFC` takes its third address and passes it to `0x0807812C`.
- `0x0807812C` walks a **condition list**. The 16-bit word at `+0` of an entry is its type;
  the table at `0x08C9E9A4` gives, per type, a test function and the entry size in 32-bit
  words. There are 17 types, and type 0 ends the list. When a test passes, the entry's address
  argument (e.g. `+4` for type 1, `+8` for type 15) is kept as the event to run.
- **Event scripts** are 32-bit words; the opcode is the low 16 bits. The table at `0x08B90E48`
  gives, per opcode, a handler and the command size in words: 232 opcodes of 1-5 words. It was
  found as the only long table of 8-byte {Thumb address, small number} records used by the
  script code (`0x0800D634`). That function looks for opcode `0x44` with a given argument:
  `0x44` is a label. The handler of opcodes 0 and 1 (`0x0800EC40`) returns to a calling script
  if there is one, else ends: a script ends on opcode 0 or 1 unless a label follows.
- **Unit groups**: opcodes `0x32`-`0x38` take the address of 16-byte records ending with an
  all-zero record. The first byte of a record is a character number and the second a class
  number ([tables.md](tables.md)); the reader checks both ranges.

- **World map scenes**: entries 248-291 of the chapter asset table point into one block
  (`0x08CE78C8`-`0x08CED678`). Read as event scripts with the same opcode table, the 44
  scripts and two unreferenced ones (reached from inside other scripts) tile the block exactly,
  with no gap. The code that picks these entries has not been found yet.
- **Gaps**: once the scripts above are read, a gap of at most 4 KB between two event objects
  that a chain of scripts fills exactly, byte for byte, is read as those scripts (and the unit
  groups they point at). Gaps made only of zero words are left to the padding pass: zero is
  opcode 0, so they would read as empty scripts. Most scripts found this way are short
  "load a unit group, wait, end" scripts (opcodes `0x32`, `0x3B`, `0`).

## Counts

The opcode table (232 Å~ 8 bytes) and the condition type table (17 Å~ 8 bytes) are counted as
tables.

| Object | Count | Bytes |
|---|---:|---:|
| Condition lists | 217 | 21,328 |
| Event scripts | 1,702 | 142,992 |
| Unit groups | 845 | 97,568 |

Not read yet: the byte sequences passed to opcodes `0x25`, `0x28`, `0x2B`, `0x2C` (they look
like movement steps) and the text-number lists in front of some scripts (opcodes
`0x15`-`0x17`), whose length comes from the command.
