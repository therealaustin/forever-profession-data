"""Rebuild tools/known_ids.json from a Skillionaire checkout.

Skillionaire's Data/Generated/*.lua files are generated from the WoW: Forever
client's own DB2 tables. Their recipe spell IDs are the full list of recipes
the client knows, so a submitted recipe ID outside that list is junk or from a
newer patch, and is held back.

Usage: python -I tools/refresh_known.py <path to Skillionaire checkout>
Re-run it after Skillionaire's client data is refreshed for a new patch.
"""

import json
import pathlib
import re
import sys

ROW = re.compile(r'^R\((\d+),\s*"([a-z]+)"', re.M)
BUILD = re.compile(r"client build ([0-9.]+)")


def main(root):
    gen = pathlib.Path(root) / "Data" / "Generated"
    recipes, build = set(), None
    for f in sorted(gen.glob("*.lua")):
        src = f.read_text(encoding="utf-8", errors="replace")
        recipes.update(int(m.group(1)) for m in ROW.finditer(src))
        b = BUILD.search(src)
        build = build or (b and b.group(1))
    if not recipes:
        sys.exit("no recipes found under %s" % gen)
    out = pathlib.Path(__file__).with_name("known_ids.json")
    out.write_text(json.dumps({"clientBuild": build, "recipes": sorted(recipes)}, separators=(",", ":")) + "\n")
    print("%d recipes from client build %s -> %s" % (len(recipes), build, out))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
