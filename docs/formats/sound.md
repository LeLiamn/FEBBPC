# Sound (USA)

`tools/sound.py` reads every song, track, instrument table and sample, checks that objects of
different kinds never share a byte, and writes the samples as WAV files into
`extracted/us/sound/` (never committed). In total it accounts for **4,659,560 bytes**.

## How it was found

- The ROM map showed long runs of small byte-to-byte steps: signed 8-bit PCM.
- Searching for pointer tables whose targets look like song headers found the song table at
  `0x0869D6E0`; the code loads it together with the music player table at `0x0869D668`
  (functions `0x08003F14`, `0x08014D80`, `0x080401EC`, `0x080676E8`, `0x080B2624`).
- The game uses the sound library of the GBA SDK, a format many games share. Every structure
  below was checked on this dump by reading it to its end: each track must end on its end
  command, and the objects must tile the sound area without conflicts.

## Structures

| Object | Layout | Count |
|---|---|---|
| Player table `0x0869D668` | 12-byte entries of RAM addresses | |
| Song table `0x0869D6E0` | 8 bytes: song header address, two 16-bit player numbers | 1,000 entries, 563 distinct headers, 433 empty |
| Song header | track count, block count, priority, reverb (bytes), voice group address, one address per track | 563 |
| Track | a command stream, see below | 2,522 (665 KB) |
| Voice group | 12-byte voices; type byte 0x00/0x08 PCM, 0x03/0x0B wave, 0x40 key split, 0x80 rhythm (one voice per key) | 126 (157 KB) |
| Key split table | 128 bytes: voice number per key | |
| Wave | 16 bytes of 4-bit samples | 3 |
| Sample | flags (bit 30 = loops), pitch (rate x 1024), loop start, length, then signed 8-bit PCM and one extra byte | 425 (4.2 MB) |

### Track commands

- `0x80`-`0xB0`: waits. `0xB1`: end. `0xB2` jump + 4-byte address, `0xB3` call a pattern +
  address, `0xB4` return, `0xB5` repeat count + address, `0xB9` 3 bytes, `0xBA`-`0xCD` one byte
  (`0xCD`: two), `0xBD` selects the voice.
- `0xCE`-`0xFF`: notes, followed by up to 3 argument bytes below `0x80`.
- A byte below `0x80` in command position repeats the last command of `0xBD` or above with new
  arguments (running status). Waits and flow commands do not change it: this was seen in the
  track at `0x08AA37D7`, where notes follow waits with no command byte.
