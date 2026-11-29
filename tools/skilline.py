"""Read Skillionaire share lines ("SK3:" / "SK3Z:") as plain data.

This mirrors Skillionaire's own reader (Core/Util.lua U.Unpack,
Sharing/Compact.lua Compact.Decode and the whitelist in Sharing/Share.lua),
written so a share line can never run code:

* the text is only ever parsed by a small hand-written decoder, never eval'd;
* every size is capped (input text, decompressed bytes, nesting depth, entries
  per section, list lengths), so a decompression bomb or a giant line fails
  cleanly;
* every record is rebuilt field by field from a whitelist, and anything that
  isn't game data (free-text notes, timestamps, unknown fields) is dropped.

decode(text) returns (payload, None) or (None, reason).
"""

import base64
import math
import re
import zlib

MAX_TEXT = 512 * 1024          # longest line accepted (same as the addon)
MAX_RAW = 4 * 1024 * 1024      # longest decompressed payload
MAX_DEPTH = 12
MAX_ID = 2 ** 31
MAX_STR, MAX_NAME = 120, 64
MAX_SOURCES, MAX_REAGENTS, MAX_SERVICES = 16, 12, 250
MAX_PER_SECTION = {"recipes": 4000, "items": 12000, "npcs": 4000, "trainers": 400}
COMPACT_VERSION = 3

# Order matters: share lines store these as 1-based indexes.
PROFS = ["alchemy", "blacksmithing", "enchanting", "engineering", "leatherworking", "tailoring", "mining",
         "herbalism", "skinning", "cooking", "firstaid", "fishing", "comprehension"]
SOURCE_TYPES = ["trainer", "vendor", "reputation", "worldDrop", "dungeonDrop", "raidDrop", "quest", "crafted",
                "unknown", "drop", "gather"]
FACTIONS = ["Alliance", "Horde", "Neutral"]
ROLES = ["vendor", "trainer"]


class BadLine(Exception):
    pass


# ---------------------------------------------------------------------------
# Unpack (Core/Util.lua): positional arrays of base-36 integers and strings
# ---------------------------------------------------------------------------
def unpack(raw):
    """Parse a packed byte string. Iterative, so depth is checked, not recursed."""
    if not isinstance(raw, (bytes, bytearray)):
        raise BadLine("not bytes")
    s = bytes(raw)
    n = len(s)
    i = 0
    stack = []          # open arrays
    result = None
    done = False

    def emit(v):
        nonlocal result, done
        if stack:
            stack[-1].append(v)
        else:
            result = v
            done = True

    while i < n:
        if done:
            break
        c = s[i:i + 1]
        if c == b"_":
            emit(None); i += 1
        elif c == b"T":
            emit(True); i += 1
        elif c == b"F":
            emit(False); i += 1
        elif c == b"N":
            j = s.find(b";", i)
            if j < 0:
                raise BadLine("bad number")
            try:
                v = float(s[i + 1:j].decode("ascii"))
            except (ValueError, UnicodeDecodeError):
                raise BadLine("bad number")
            if v != v or v in (math.inf, -math.inf):
                v = None
            emit(v); i = j + 1
        elif c == b"S":
            j = s.find(b":", i)
            if j < 0:
                raise BadLine("bad string")
            digits = s[i + 1:j]
            if not re.fullmatch(rb"[0-9a-z]{1,8}", digits):
                raise BadLine("bad string")
            length = int(digits, 36)
            if j + length >= n + 1 or j + 1 + length > n:
                raise BadLine("bad string")
            emit(s[j + 1:j + 1 + length].decode("utf-8", errors="replace")); i = j + 1 + length
        elif c == b"[":
            if len(stack) >= MAX_DEPTH:
                raise BadLine("too deep")
            stack.append([]); i += 1
        elif c == b"]":
            if not stack:
                raise BadLine("unexpected ]")
            arr = stack.pop(); i += 1
            emit(arr)
        elif re.match(rb"[a-z0-9\-]", c):
            j = s.find(b",", i)
            if j < 0:
                raise BadLine("bad integer")
            tok = s[i:j]
            neg = tok.startswith(b"-")
            digits = tok[1:] if neg else tok
            if not re.fullmatch(rb"[0-9a-z]{1,11}", digits):
                raise BadLine("bad integer")
            v = int(digits, 36)
            emit(-v if neg else v); i = j + 1
        else:
            raise BadLine("unexpected byte at %d" % i)
    if not done:
        raise BadLine("unterminated")
    return result


def at(a, k):
    """Lua-style 1-based read that tolerates holes and wrong types."""
    if isinstance(a, list) and 1 <= k <= len(a):
        return a[k - 1]
    return None


# ---------------------------------------------------------------------------
# Whitelist (Sharing/Share.lua), minus fields we don't publish
# ---------------------------------------------------------------------------
_ESCAPES = [
    (re.compile(r"\|\|"), ""), (re.compile(r"\|c[0-9a-fA-F]{8}"), ""), (re.compile(r"\|r"), ""),
    (re.compile(r"\|n"), " "), (re.compile(r"\|T.*?\|t"), ""), (re.compile(r"\|A.*?\|a"), ""),
    (re.compile(r"\|K.*?\|k"), ""), (re.compile(r"\|H.*?\|h(.*?)\|h"), r"\1"),
]
_CONTROL = re.compile(r"[\x00-\x1f\x7f<>]")


def text(v, limit):
    if not isinstance(v, str):
        return None
    for rx, rep in _ESCAPES:
        v = rx.sub(rep, v)
    v = _CONTROL.sub("", v).replace("|", "").strip()[:limit]
    return v or None


def num(v, lo=None, hi=None):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v or v in (math.inf, -math.inf):
        return None
    if (lo is not None and v < lo) or (hi is not None and v > hi):
        return None
    return v


def integer(v, lo, hi):
    v = num(v, lo, hi)
    return int(math.floor(v)) if v is not None else None


def ident(v):
    if isinstance(v, bool) or not isinstance(v, int) or not 1 <= v <= MAX_ID:
        return None
    return v


def coord(v):
    """Thousandths of the map (as sent) -> 0..1, rounded to 0.001."""
    v = num(v, 0, 1000)
    return round(v / 1000, 3) if v is not None else None


def skill(v): return integer(v, 0, 1000)
def money(v): return integer(v, 0, 2 ** 40)
def name(v): return text(v, MAX_NAME)
def prof(i): return PROFS[i - 1] if isinstance(i, int) and not isinstance(i, bool) and 1 <= i <= len(PROFS) else None


def faction(v):
    if isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= 3:
        return FACTIONS[v - 1]
    return v if v in FACTIONS else None


def compact(d):
    return {k: v for k, v in d.items() if v is not None}


def section(lst, fn, limit):
    """Delta-coded records -> {id: entry}. A bad record ends the section."""
    out, cur = {}, 0
    if not isinstance(lst, list):
        return out
    for rec in lst:
        if not isinstance(rec, list) or ident(at(rec, 1)) is None:
            break
        cur += rec[0]
        if cur > MAX_ID:
            break
        e = fn(rec, cur)
        if e:
            out[cur] = e
            if len(out) >= limit:
                break
    return out


def source(a, npcs):
    if not isinstance(a, list):
        return None
    t = at(a, 1)
    if not (isinstance(t, int) and not isinstance(t, bool) and 1 <= t <= len(SOURCE_TYPES)):
        return None
    s = {
        "type": SOURCE_TYPES[t - 1], "npc": ident(at(a, 2)), "mob": ident(at(a, 3)), "object": ident(at(a, 4)),
        "item": ident(at(a, 5)), "cost": money(at(a, 6)), "mapID": ident(at(a, 7)), "x": coord(at(a, 8)),
        "y": coord(at(a, 9)), "limited": True if at(a, 10) == 1 else None, "faction": faction(at(a, 11)),
        # a[12] is a free-text note: never published.
        "rep": name(at(a, 13)), "standing": name(at(a, 14)), "instance": name(at(a, 15)),
        "chance": num(at(a, 16), 0, 100), "rank": integer(at(a, 17), 0, 10), "npcName": name(at(a, 18)),
        "zone": name(at(a, 19)),
    }
    n = npcs.get(s["npc"]) if s["npc"] else None
    if n:
        if not s["mapID"]:
            s["mapID"], s["x"], s["y"] = n.get("mapID"), n.get("x"), n.get("y")
        s["npcName"] = s["npcName"] or n.get("name")
        s["faction"] = s["faction"] or n.get("faction")
    return compact(s)


def source_list(a, npcs):
    if not isinstance(a, list):
        return None
    out = [e for e in (source(v, npcs) for v in a[:MAX_SOURCES]) if e]
    return out or None


def decode_payload(data):
    if not isinstance(data, list) or at(data, 1) != COMPACT_VERSION:
        raise BadLine("made by a different Skillionaire version")

    def npc(a, _id):
        e = compact({"name": name(at(a, 2)), "role": ROLES[at(a, 3) - 1] if at(a, 3) in (1, 2) else None,
                     "prof": prof(at(a, 4)), "mapID": ident(at(a, 5)), "x": coord(at(a, 6)), "y": coord(at(a, 7)),
                     "faction": faction(at(a, 8)), "zone": name(at(a, 9))})
        return e or None
    npcs = section(at(data, 4), npc, MAX_PER_SECTION["npcs"])

    def recipe(a, _id):
        p = prof(at(a, 2))
        if not p:
            return None
        reagents = None
        r = at(a, 13)
        if isinstance(r, list):
            reagents = []
            for k in range(0, min(len(r), MAX_REAGENTS * 2) - 1, 2):
                rid, cnt = ident(r[k]), integer(r[k + 1], 1, 1000)
                if rid and cnt:
                    reagents.append([rid, cnt])
            reagents = reagents or None
        flags = at(a, 11) if isinstance(at(a, 11), int) and not isinstance(at(a, 11), bool) else 0
        cd = at(a, 15)
        return compact({
            "prof": p, "product": ident(at(a, 3)),
            "productMin": integer(at(a, 4) if at(a, 4) is not None else 1, 0, 1000),
            "productMax": integer(at(a, 5) if at(a, 5) is not None else 1, 0, 1000),
            "skillUps": integer(at(a, 6) if at(a, 6) is not None else 1, 0, 10),
            "learnAt": skill(at(a, 7)), "yellow": skill(at(a, 8)), "green": skill(at(a, 9)), "grey": skill(at(a, 10)),
            "learnAtExact": True if flags % 2 == 1 else None, "greyExact": True if flags >= 2 else None,
            "reagents": reagents, "sources": source_list(at(a, 14), npcs),
            "cooldown": num(cd, 0) if not isinstance(cd, bool) else (True if cd else None),
            "name": name(at(a, 16)),
        })
    recipes = section(at(data, 2), recipe, MAX_PER_SECTION["recipes"])

    def item(a, _id):
        e = compact({"vendorBuy": money(at(a, 2)), "vendorSell": money(at(a, 3)),
                     "sources": source_list(at(a, 4), npcs)})
        return e or None
    items = section(at(data, 3), item, MAX_PER_SECTION["items"])

    def trainer(a, _id):
        services = []
        sv_list = at(a, 9)
        for sv in (sv_list[:MAX_SERVICES] if isinstance(sv_list, list) else []):
            if not isinstance(sv, list):
                continue
            ref = at(sv, 1)
            e = {"skill": skill(at(sv, 2)), "cost": money(at(sv, 3))}
            if isinstance(ref, int) and not isinstance(ref, bool):
                e["recipe"] = ident(ref)
                if not e["recipe"]:
                    continue
            else:
                e["name"] = name(ref)
                if not e["name"]:
                    continue
            services.append(compact(e))
        if not services:
            return None
        # a[8] is the sender's "last updated" clock: not published.
        return compact({"name": name(at(a, 2)), "prof": prof(at(a, 3)), "mapID": ident(at(a, 4)), "x": coord(at(a, 5)),
                        "y": coord(at(a, 6)), "faction": faction(at(a, 7)), "services": services,
                        "zone": name(at(a, 10))})
    trainers = section(at(data, 5), trainer, MAX_PER_SECTION["trainers"])

    # data[6] (recipe colour observations) is per-character and not collected yet.
    return {"recipes": recipes, "items": items, "npcs": npcs, "trainers": trainers}


# ---------------------------------------------------------------------------
# Line -> payload
# ---------------------------------------------------------------------------
def _inflate(z):
    """Deflate in any of its wrappers, refusing output past MAX_RAW."""
    for wbits in (-15, 15, 31):
        d = zlib.decompressobj(wbits)
        try:
            out = d.decompress(z, MAX_RAW + 1)
        except zlib.error:
            continue
        if len(out) > MAX_RAW or d.unconsumed_tail:
            raise BadLine("too large")
        if not d.eof:
            continue      # cut short, or not this wrapper
        return out
    raise BadLine("the line is damaged (was it copied in full?)")


def _b64(s):
    s = re.sub(r"[^A-Za-z0-9+/=]", "", s)
    s = s.rstrip("=")
    s += "=" * (-len(s) % 4)
    try:
        return base64.b64decode(s)
    except (ValueError, base64.binascii.Error):
        raise BadLine("the line is damaged (was it copied in full?)")


LINE = re.compile(r"SK3Z?:[A-Za-z0-9+/=\s]+")


def find_line(body):
    """The first share line inside an issue body (fenced or not)."""
    if not isinstance(body, str):
        return None
    m = LINE.search(body[: MAX_TEXT * 2])
    return re.sub(r"\s", "", m.group(0)) if m else None


def decode(line):
    try:
        if not isinstance(line, str) or not line:
            raise BadLine("no Skillionaire share line found")
        line = re.sub(r"\s", "", line)
        if len(line) > MAX_TEXT:
            raise BadLine("too large")
        if line.startswith("SK3Z:"):
            raw = _inflate(_b64(line[5:]))
        elif line.startswith("SK3:"):
            raw = _b64(line[4:])
        else:
            raise BadLine("not a Skillionaire share line (it should start with SK3)")
        if len(raw) > MAX_RAW:
            raise BadLine("too large")
        return decode_payload(unpack(raw)), None
    except BadLine as e:
        return None, str(e)
    except RecursionError:
        return None, "too deep"
