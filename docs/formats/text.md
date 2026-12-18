# Text (USA)

All the game's text is **4,926 Huffman-coded strings**. `tools/text.py` decodes them into
`extracted/us/text.txt` (never committed).

## How it was found

1. The ROM map left a 609 KB block at `0x08AEAE8C` with near-maximal entropy.
2. A table of 4,926 words at `0x08B808AC` points into that block (byte addresses, half of them
   odd), so the block holds variable-length records.
3. Two functions load the table: `0x08012C60` (with a one-string cache) and `0x08012C9C`.
   Both pass the string address and a buffer to `0x08004364`.
4. `0x08004364` calls through the RAM word `0x03003940`. The start-up function `0x0800427C`
   copies ROM `0x08000228`-`0x080009FC` to IWRAM `0x03002F40` and stores the copied address of
   ROM `0x080006C0` in that word.
5. `0x080006C0` is an ARM routine: a binary tree walk, read instruction by instruction.

## Format

- **Tree base**: the word at `0x080006BC` (`0x08B7D71C`). **Root node**: the address held by the
  word at `0x08B808A8` (`0x08B808A4`).
- **Node**: one 32-bit word. Bit 31 clear: two 16-bit child indexes, bits 0-15 for a 0 bit,
  bits 16-31 for a 1 bit; child `i` is at `base + 4*i`. Bit 31 set: a leaf whose low byte, and
  second byte when not zero, are output.
- **Bits** are read from each source byte starting with bit 0.
- A leaf with low byte `0x00` ends the string.

| Range | Content |
|---|---|
| `0x08AEAE8C`-`0x08B7D719` | the coded strings, back to back |
| `0x08B7D71C`-`0x08B808A8` | the tree (root node at `0x08B808A4`) |
| `0x08B808A8` | address of the root node |
| `0x08B808AC`-`0x08B855A4` | the string table (4,926 addresses) |

## Decoded bytes

English text is plain ASCII. Bytes below `0x20` are control codes; `0x01` is a line break in
dialogue and `0x00` ends the string. The other codes (speaker, face, pauses, text speed...) are
not named yet: they will be from the text-drawing code.
