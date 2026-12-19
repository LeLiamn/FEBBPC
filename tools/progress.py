"""Build a progress report in the decompilati.onl format (https://decompilati.onl/docs/report-format).

The report needs the player's own ROM (to check which release is measured), so it is generated
locally and committed as progress/report.json; the GitHub workflow sends it to decompilati.onl.

Usage:
  py tools/progress.py ROM.gba              write progress/report.json
  py tools/progress.py ROM.gba --print      print the report instead

How it counts:
- The code areas and their ranges come from progress/code_map.json (ROM addresses, end
  excluded).
- The data numbers come from build/rommap.json (made by tools/rommap.py from the same ROM):
  everything outside the code block is data, and a byte is "done" when a checked reader
  accounts for it (DONE_KINDS below). See docs/rommap.md.
- Every decompiled function in src/ carries a tag right before it:
      /* 0x08012345, 124 bytes */                     decompiled, not matching
      /* 0x08012345, 124 bytes, matching */           recompiles byte for byte
  A function counts in the area whose range holds its address.
"""

import argparse
import hashlib
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAP = os.path.join(ROOT, "progress", "code_map.json")
ROMMAP = os.path.join(ROOT, "build", "rommap.json")
# kinds of tools/rommap.py whose bytes are read by a checked reader (docs/rommap.md)
# ("pointers": runs of words that are all addresses, docs/rommap.md; "code" and "literal" past
# the code block: veneers and functions found one by one, tools/found.txt)
DONE_KINDS = ("compressed", "padding", "text", "sound", "script", "palette", "copy", "tilemap",
              "graphics", "table", "unused", "event", "sprite", "pointers", "code", "literal")
OUT = os.path.join(ROOT, "progress", "report.json")
SRC = os.path.join(ROOT, "src")

# Releases measured by this project, by the SHA-1 of the player's dump (see docs/rom.md).
RELEASES = {
    "c735fdbb9e8abe19e0c6a44708df19acc962e204": "us",  # AE7E rev 0
}

TAG = re.compile(r"/\*\s*0x([0-9A-Fa-f]{8}),\s*(\d+)\s*bytes(,\s*matching)?")


def scan_src():
    """Return [(address, size, matching)] for every tagged function in src/."""
    found = {}
    for folder, _, files in os.walk(SRC):
        for name in files:
            if not name.endswith((".c", ".h", ".s")):
                continue
            with open(os.path.join(folder, name), encoding="utf-8") as f:
                for m in TAG.finditer(f.read()):
                    found[int(m.group(1), 16)] = (int(m.group(2)), bool(m.group(3)))
    return sorted((a, s, mt) for a, (s, mt) in found.items())


def build_area(area, funcs):
    if "children" in area:
        children = [build_area(c, funcs) for c in area["children"]]
        out = {"name": area["name"], "children": children}
        if area.get("description"):
            out["description"] = area["description"]
        return out
    start, end = (int(x, 16) for x in area["range"])
    mine = [f for f in funcs if start <= f[0] < end]
    matching = sum(s for _, s, mt in mine if mt)
    non_matching = sum(s for _, s, mt in mine if not mt)
    desc = area.get("description", "")
    desc = (desc + " " if desc else "") + "Range 0x%08X-0x%08X; %d function(s) decompiled" % (
        start, end, len(mine))
    return {
        "name": area["name"],
        "description": desc,
        "code": {"total": max(end - start, matching + non_matching),
                 "matching": matching, "non_matching": non_matching},
        "decompiled_functions": {"count": len(mine),
                                 "matching": sum(1 for f in mine if f[2])},
    }


def sum_code(areas):
    total = {"total": 0, "matching": 0, "non_matching": 0}
    for a in areas:
        code = a["code"] if "code" in a else sum_code(a["children"])
        for k in total:
            total[k] += code[k]
    return total


def function_total():
    """Functions found by tools/codemap.py in the code block."""
    path = os.path.join(ROOT, "build", "codemap.json")
    if not os.path.exists(path):
        sys.exit("build/codemap.json is missing: run tools/codemap.py first (docs/rommap.md)")
    with open(path, encoding="utf-8") as f:
        cm = json.load(f)
    lo, hi = cm["code_block"]
    return sum(1 for a, _ in cm["functions"] if lo <= a < hi)


def data_numbers(rom_size):
    if not os.path.exists(ROMMAP):
        sys.exit("build/rommap.json is missing: run tools/gbacomp.py scan, tools/codemap.py and "
                 "tools/rommap.py first (docs/rommap.md)")
    with open(ROMMAP, encoding="utf-8") as f:
        rm = json.load(f)
    lo, hi = rm["code_block"]
    done = 0
    for a, size, kind in rm["runs"]:
        if kind in DONE_KINDS:
            # only what lies outside the code block
            inside = max(0, min(a + size, hi) - max(a, lo))
            done += size - inside
    return {"total": rom_size - (hi - lo), "done": done}


def build_report(rom_path):
    with open(rom_path, "rb") as f:
        sha1 = hashlib.sha1(f.read()).hexdigest()
    version = RELEASES.get(sha1)
    if version is None:
        sys.exit("unknown dump (SHA-1 %s): only verified releases are measured" % sha1)
    with open(MAP, encoding="utf-8") as f:
        code_map = json.load(f)
    funcs = scan_src()
    areas = [build_area(a, funcs) for a in code_map["areas"]]
    report = {
        "unit": "bytes",
        "version": version,
        "code": sum_code(areas),
        "data": data_numbers(len(open(rom_path, "rb").read())),
        "functions": {"total": function_total(), "matching": sum(1 for f in funcs if f[2])},
        "layout": "treemap",
        "areas": areas,
    }
    return report


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("rom")
    ap.add_argument("--print", action="store_true", help="print instead of writing the file")
    args = ap.parse_args()
    report = build_report(args.rom)
    text = json.dumps(report, indent=2) + "\n"
    if args.print:
        sys.stdout.write(text)
        return
    with open(OUT, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    code = report["code"]
    done = code["matching"] + code["non_matching"]
    print("%s: %d / %d bytes decompiled (%.2f%%), %d matching" % (
        report["version"], done, code["total"], 100.0 * done / code["total"], code["matching"]))


if __name__ == "__main__":
    main()
