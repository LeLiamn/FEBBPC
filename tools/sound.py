"""Read the game's sound data: the song table, songs, tracks, instrument tables (voice groups),
key-split tables, wave tables and PCM samples. Writes samples as WAV files.

How it was found (docs/formats/sound.md): the code loads two neighbouring tables, the music
players at 0x0869D668 (12-byte entries of RAM addresses) and the songs at 0x0869D6E0 (8-byte
entries: song header address, then two 16-bit player numbers). Each song header is: track count
(byte), block count, priority, reverb, the voice group address, then one address per track.
The extent of every object below is measured by reading it, and the map checks that the objects
tile the sound area without overlaps.

This is the sound format of the GBA SDK's sound library, which many games share; nothing here
comes from another project's work on this game.

Usage:
  py tools/sound.py ROM.gba            write extracted/<release>/sound/ and print a summary
"""

import argparse
import hashlib
import json
import os
import struct
import sys

ROM_BASE = 0x08000000
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RELEASES = {"c735fdbb9e8abe19e0c6a44708df19acc962e204": ("us", 0x0869D6E0)}

# Track commands: byte -> number of argument bytes that always follow
FIXED_ARGS = {0xB1: 0, 0xB2: 4, 0xB3: 4, 0xB4: 0, 0xB5: 5, 0xB6: 0, 0xB7: 0, 0xB8: 0, 0xB9: 3,
              0xBA: 1, 0xBB: 1, 0xBC: 1, 0xBD: 1, 0xBE: 1, 0xBF: 1, 0xC0: 1, 0xC1: 1, 0xC2: 1,
              0xC3: 1, 0xC4: 1, 0xC5: 1, 0xC6: 1, 0xC7: 1, 0xC8: 1, 0xC9: 1, 0xCA: 1, 0xCB: 1,
              0xCC: 1, 0xCD: 2}


class Sound:
    def __init__(self, rom):
        self.rom = rom
        rel = RELEASES.get(hashlib.sha1(rom).hexdigest())
        if rel is None:
            sys.exit("unknown dump: only verified releases are read")
        self.release, self.song_table = rel
        self.objects = {}  # address -> (size, kind, extra)

    def w(self, a):
        return struct.unpack_from("<I", self.rom, a - ROM_BASE)[0]

    def inrom(self, a):
        return ROM_BASE <= a < ROM_BASE + len(self.rom)

    def add(self, a, size, kind, extra=None):
        old = self.objects.get(a)
        if old and old[0] >= size:
            return False
        self.objects[a] = (size, kind, extra)
        return old is None

    # --- songs and tracks ---
    def songs(self):
        out = []
        a = self.song_table
        while True:
            h = self.w(a)
            if not self.inrom(h):
                break
            out.append((a, h))
            a += 8
        self.add(self.song_table, a - self.song_table, "song table")
        return out

    def track(self, start):
        """Read a track to its end (0xB1). Return (size, voices used, pattern addresses)."""
        p = start - ROM_BASE
        voices = set()
        patterns = []
        last = None
        while True:
            c = self.rom[p]
            if c >= 0x80:
                if c >= 0xBD:  # waits and flow commands do not replace the running status
                    last = c
                p += 1
            elif last is None:
                raise ValueError("track 0x%08X starts with an argument" % start)
            else:
                c = last  # running status: the command repeats with new arguments
                if c <= 0xB0 or FIXED_ARGS.get(c, 1) == 0:
                    raise ValueError("track 0x%08X: argument after 0x%02X at 0x%08X" % (
                        start, c, p + ROM_BASE))
            if p - (start - ROM_BASE) > 0x10000:
                raise ValueError("track 0x%08X: no end within 64 KB" % start)
            if c == 0xB1:
                break
            if c in (0xB2, 0xB3):
                target = struct.unpack_from("<I", self.rom, p)[0]
                if c == 0xB3:
                    patterns.append(target)
                p += 4
                continue
            if c == 0xB5:
                p += 1
                patterns.append(struct.unpack_from("<I", self.rom, p)[0])
                p += 4
                continue
            if c == 0xBD:
                voices.add(self.rom[p])
            if c in FIXED_ARGS:
                p += FIXED_ARGS[c]
            elif c >= 0xCE:  # notes and end-of-tie: up to 3 optional arguments below 0x80
                for _ in range(3):
                    if self.rom[p] < 0x80:
                        p += 1
                    else:
                        break
            # 0x80-0xB0: waits, no argument
        return p - (start - ROM_BASE), voices, patterns

    # --- voice groups ---
    def voice_group(self, a, used):
        """Read the entries of a voice group up to the highest one used."""
        count = max(used) + 1 if used else 0
        done = self.groups_done.get(a, 0)
        if count <= done:
            return
        self.groups_done[a] = count
        for i in range(done, count):
            self.voice(a + 12 * i)
        self.add(a, 12 * count, "voice group")

    def voice(self, e):
        t = self.rom[e - ROM_BASE]
        ptr = self.w(e + 4)
        if t & 0x07 == 0 and t & 0xC0 == 0:  # PCM sample
            if self.inrom(ptr):
                self.sample(ptr)
        elif t & 0x07 == 3:  # programmable wave: 16 bytes of 4-bit samples
            if self.inrom(ptr):
                self.add(ptr, 16, "wave")
        elif t == 0x40:  # key split: voice group + 128-byte key table
            keys = self.w(e + 8)
            if self.inrom(keys) and self.inrom(ptr):
                self.add(keys, 128, "key split table")
                used = set(self.rom[keys - ROM_BASE + k] for k in range(128))
                self.voice_group(ptr, used)
        elif t == 0x80:  # rhythm: one voice per key
            if self.inrom(ptr):
                self.voice_group(ptr, set(range(128)))  # one voice per key

    def sample(self, a):
        flags, pitch, loop, size = struct.unpack_from("<4I", self.rom, a - ROM_BASE)
        # header + data; the data is followed by one more byte (a copy used when looping)
        self.add(a, 16 + size + 1, "sample", {"loop": bool(flags & 0x40000000), "rate": pitch / 1024,
                                              "loop_start": loop, "length": size})

    def run(self):
        self.groups_done = {}
        songs = self.songs()
        group_voices = {}
        song_info = []
        for i, (entry, h) in enumerate(songs):
            nt = self.rom[h - ROM_BASE]
            vg = self.w(h + 4)
            # an empty song (no track) only uses its first word
            self.add(h, 8 + 4 * nt if nt else 4, "song", {"id": i})
            used = set()
            todo = [self.w(h + 8 + 4 * k) for k in range(nt)]
            seen = set()
            while todo:
                t = todo.pop()
                if t in seen:
                    continue
                seen.add(t)
                size, voices, pats = self.track(t)
                self.add(t, size, "track")
                used |= voices
                todo += [p for p in pats if p not in seen]
            if nt and self.inrom(vg):
                group_voices.setdefault(vg, set()).update(used)
            song_info.append({"id": i, "header": h, "tracks": nt, "voice_group": vg,
                              "players": struct.unpack_from("<HH", self.rom, entry + 4 - ROM_BASE)})
        for vg, used in group_voices.items():
            self.voice_group(vg, used)
        return song_info


def regions(rom):
    """[(address, size, kind)] of every sound object, for tools/rommap.py."""
    s = Sound(rom)
    s.run()
    return [(a, sz, "sound: " + k) for a, (sz, k, _) in sorted(s.objects.items())]


def wav(path, pcm, rate):
    data = bytes((b + 128) & 0xFF for b in pcm)  # signed 8-bit -> unsigned 8-bit WAV
    rate = int(round(rate)) or 8000
    with open(path, "wb") as f:
        f.write(b"RIFF" + struct.pack("<I", 36 + len(data)) + b"WAVEfmt ")
        f.write(struct.pack("<IHHIIHH", 16, 1, 1, rate, rate, 1, 8))
        f.write(b"data" + struct.pack("<I", len(data)) + data)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("rom")
    args = ap.parse_args()
    rom = open(args.rom, "rb").read()
    s = Sound(rom)
    songs = s.run()
    out = os.path.join(ROOT, "extracted", s.release, "sound")
    os.makedirs(os.path.join(out, "samples"), exist_ok=True)
    kinds = {}
    for a, (size, kind, extra) in sorted(s.objects.items()):
        kinds.setdefault(kind, [0, 0])
        kinds[kind][0] += 1
        kinds[kind][1] += size
        if kind == "sample":
            pcm = rom[a + 16 - ROM_BASE:a + 16 + extra["length"] - ROM_BASE]
            wav(os.path.join(out, "samples", "%08X.wav" % a), pcm, extra["rate"])
    # overlaps between objects
    objs = sorted(s.objects.items())
    # bytes claimed by two objects of different kinds (patterns sit inside tracks and voice
    # groups share entries, so same-kind overlaps are expected)
    owner = {}
    overlaps = 0
    for a, (sz, k, _) in objs:
        for x in range(a, a + sz):
            if owner.setdefault(x, k) != k:
                overlaps += 1
    with open(os.path.join(out, "songs.json"), "w") as f:
        json.dump(songs, f, indent=1)
    with open(os.path.join(out, "objects.json"), "w") as f:
        json.dump([[a, sz, k] for a, (sz, k, _) in objs], f)
    for k, (c, b) in sorted(kinds.items()):
        print("%-16s %5d objects %9d bytes" % (k, c, b))
    print("%d song entries, %d bytes claimed by two kinds" % (len(songs), overlaps))


if __name__ == "__main__":
    main()
