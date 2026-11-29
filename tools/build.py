"""Merge every data/inbox submission into dist/facts.json and dist/trusted.json.

Each submission is split into small facts ("NPC 5150's name", "recipe 3275 is
sold by vendor 5154") and every distinct value counts the different players
who reported it. A value is trusted when at least MIN_CONFIRM different
players reported it and it has more reports than any other value for the same
fact, so one player (or one account sending many times) can't publish or
overwrite anything alone.

Usage: python -I tools/build.py
"""

import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
INBOX = ROOT / "data" / "inbox"
DIST = ROOT / "dist"
MIN_CONFIRM = 2
MAX_INBOX_FILE = 8 * 1024 * 1024

RECIPE_FIELDS = ("prof", "product", "productMin", "productMax", "skillUps", "learnAt", "yellow", "green", "grey",
                 "cooldown", "name", "reagents")
ITEM_FIELDS = ("vendorBuy", "vendorSell")
NPC_FIELDS = ("name", "role", "prof", "faction", "zone")
TRAINER_FIELDS = ("name", "prof", "faction", "zone")
SOURCE_FIELDS = ("type", "npc", "mob", "object", "item", "cost", "limited", "faction", "rep", "standing", "instance",
                 "chance", "rank", "npcName", "zone")


def grid(v):
    """Positions agree when they're within the same 1% square of the map."""
    return round(v, 2) if isinstance(v, (int, float)) else None


def position(e):
    if e.get("mapID") and e.get("x") is not None and e.get("y") is not None:
        return [e["mapID"], grid(e["x"]), grid(e["y"])]
    return None


def source_key(s):
    """Which source this is, so reports of the same vendor or mob add up."""
    for field in ("npc", "mob", "object", "item"):
        if s.get(field):
            return "%s:%s:%d" % (s["type"], field, s[field])
    if s.get("rep"):
        return "%s:rep:%s" % (s["type"], s["rep"])
    return None


def source_value(s):
    v = {k: s[k] for k in SOURCE_FIELDS if s.get(k) is not None}
    if s.get("chance") is not None:
        v["chance"] = round(s["chance"])     # drop rates vary run to run: compare whole percents
    pos = position(s)
    if pos:
        v["position"] = pos
    return v


def facts_of(section, entry):
    """Yield (path, value) pairs for one entry."""
    fields = {"recipes": RECIPE_FIELDS, "items": ITEM_FIELDS, "npcs": NPC_FIELDS, "trainers": TRAINER_FIELDS}[section]
    for f in fields:
        if entry.get(f) is not None:
            yield (f,), entry[f]
    if section in ("npcs", "trainers") and position(entry):
        yield ("position",), position(entry)
    for s in entry.get("sources") or []:
        key = source_key(s)
        if key:
            yield ("sources", key), source_value(s)
    for sv in entry.get("services") or []:
        key = ("recipe:%d" % sv["recipe"]) if sv.get("recipe") else ("name:%s" % sv.get("name"))
        yield ("services", key), {k: sv[k] for k in ("recipe", "name", "skill", "cost") if sv.get(k) is not None}


def load_inbox():
    subs = []
    for f in sorted(INBOX.glob("*.json"), key=lambda p: (len(p.stem), p.stem)):
        if f.stat().st_size > MAX_INBOX_FILE:
            print("skipping %s: too large" % f.name, file=sys.stderr)
            continue
        try:
            rec = json.loads(f.read_text(encoding="utf-8"))
            if rec.get("format") != 1 or not isinstance(rec.get("facts"), dict) or not rec.get("submitter"):
                raise ValueError("bad format")
        except (OSError, ValueError) as e:
            # One bad file can't stop the build.
            print("skipping %s: %s" % (f.name, e), file=sys.stderr)
            continue
        subs.append(rec)
    return subs


def tally(subs):
    """{section: {id: {path: {json value: set(submitters)}}}}"""
    votes = {}
    for rec in subs:
        who = rec["submitter"]
        for section in ("recipes", "items", "npcs", "trainers"):
            entries = rec["facts"].get(section)
            if not isinstance(entries, dict):
                continue
            for eid, entry in entries.items():
                if not isinstance(entry, dict):
                    continue
                try:
                    for path, value in facts_of(section, entry):
                        v = json.dumps(value, sort_keys=True, ensure_ascii=False)
                        votes.setdefault(section, {}).setdefault(eid, {}).setdefault(path, {}).setdefault(v, set()).add(who)
                except (TypeError, KeyError, AttributeError) as e:
                    print("skipping %s %s in issue %s: %s" % (section, eid, rec.get("issue"), e), file=sys.stderr)
    return votes


def put(out, path, value):
    if len(path) == 1:
        out[path[0]] = value
    else:
        out.setdefault(path[0], {})[path[1]] = value


def build(subs):
    votes = tally(subs)
    facts, trusted = {}, {}
    for section in sorted(votes):
        for eid in sorted(votes[section], key=lambda k: int(k)):
            f_entry, t_entry = {}, {}
            for path, values in sorted(votes[section][eid].items()):
                ranked = sorted(((len(w), v) for v, w in values.items()), key=lambda c: (-c[0], c[1]))
                put(f_entry, path, [{"value": json.loads(v), "confirmations": n} for n, v in ranked])
                best, runner = ranked[0][0], (ranked[1][0] if len(ranked) > 1 else 0)
                if best >= MIN_CONFIRM and best > runner:
                    put(t_entry, path, json.loads(ranked[0][1]))
            facts.setdefault(section, {})[eid] = f_entry
            if t_entry:
                # Sources and services read as lists in the published data.
                for k in ("sources", "services"):
                    if k in t_entry:
                        t_entry[k] = [t_entry[k][key] for key in sorted(t_entry[k])]
                trusted.setdefault(section, {})[eid] = t_entry
    meta = {
        "license": "CC0-1.0",
        "submissions": len(subs),
        "contributors": len({s["submitter"] for s in subs}),
        "lastSubmission": max((s.get("received") or "" for s in subs), default=None),
        "minConfirmations": MIN_CONFIRM,
    }
    return dict(meta=meta, **facts), dict(meta=meta, **trusted)


def main():
    facts, trusted = build(load_inbox())
    DIST.mkdir(exist_ok=True)
    for name, data in (("facts.json", facts), ("trusted.json", trusted)):
        (DIST / name).write_text(json.dumps(data, indent=1, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
    m = trusted["meta"]
    print("%d submissions from %d contributors; trusted: %s" % (
        m["submissions"], m["contributors"],
        ", ".join("%d %s" % (len(trusted.get(s, {})), s) for s in ("recipes", "items", "npcs", "trainers"))))


if __name__ == "__main__":
    main()
