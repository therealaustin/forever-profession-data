"""Audit submissions for signs of bad or fake data. Run on demand from the
Actions tab ("Audit submissions"), never automatically.

For each submission it reports:
  * how new the submitter's GitHub account is (fake "second opinions" usually
    come from fresh accounts);
  * how many of its facts agree with, add to, or contradict what other
    players already reported (positions count as the same within 5% of the map);
  * whether another account sent exactly the same data (a copy made to
    confirm itself);
  * unusually large submissions.
and gives a verdict: OK, Review or Suspicious. Nothing is changed or deleted:
it only reports. To drop a bad submission, close its PR, or delete its
data/inbox file if it was already merged.

Usage:
  python -I tools/audit.py --candidates DIR [--meta meta.json] [--scope open|all]
         [--report report.md] [--comments DIR] [--now 2026-11-29T00:00:00Z]

--scope open: audit DIR/*.json (open PRs) against everything in data/inbox.
--scope all:  audit every data/inbox file against all the others.
meta.json maps issue number -> {"login": ..., "created_at": ISO time}.
"""

import argparse
import datetime
import hashlib
import json
import pathlib
import statistics
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import build  # noqa: E402

NEW_ACCOUNT_DAYS = 30
NEAR = 0.05                 # positions within 5% of the map agree
SUSPICIOUS_CONFLICT_SHARE = 0.2
REVIEW_CONFLICT_SHARE = 0.05
BIG_FACTOR = 3              # this many times the median size is "large"
MAX_EXAMPLES = 8


def parse_time(s):
    try:
        return datetime.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None


def fingerprint(rec):
    return hashlib.sha256(json.dumps(rec.get("facts"), sort_keys=True).encode()).hexdigest()


def fact_list(rec):
    out = []
    facts = rec.get("facts") if isinstance(rec.get("facts"), dict) else {}
    for section in ("recipes", "items", "npcs", "trainers"):
        entries = facts.get(section)
        if not isinstance(entries, dict):
            continue
        for eid, entry in entries.items():
            if not isinstance(entry, dict):
                continue
            try:
                for path, value in build.facts_of(section, entry):
                    out.append((section, eid, path, value))
            except (TypeError, KeyError, AttributeError):
                continue
    return out


def near(a, b):
    """Two [mapID, x, y] positions (or sources holding one) in the same spot."""
    pa = a.get("position") if isinstance(a, dict) else a
    pb = b.get("position") if isinstance(b, dict) else b
    if not (isinstance(pa, list) and isinstance(pb, list) and len(pa) == 3 and len(pb) == 3):
        return False
    if pa[0] != pb[0]:
        return False
    if isinstance(a, dict) and isinstance(b, dict):
        rest_a = {k: v for k, v in a.items() if k != "position"}
        rest_b = {k: v for k, v in b.items() if k != "position"}
        if rest_a != rest_b:
            return False
    return abs(pa[1] - pb[1]) <= NEAR and abs(pa[2] - pb[2]) <= NEAR


def describe(section, eid, path):
    return "%s %s %s" % (section[:-1], eid, "/".join(path))


def audit_one(rec, votes, others_by_print, sizes, meta, now):
    who = rec.get("submitter")
    agree = add = 0
    conflicts = []
    for section, eid, path, value in fact_list(rec):
        known = votes.get(section, {}).get(eid, {}).get(path)
        if not known:
            add += 1
            continue
        # What other players said (this submitter's own reports don't count).
        tally = sorted(((len(w - {who}), v) for v, w in known.items() if w - {who}), key=lambda c: (-c[0], c[1]))
        if not tally:
            add += 1
            continue
        mine = json.dumps(value, sort_keys=True, ensure_ascii=False)
        best_n, best = tally[0]
        if mine == best or near(value, json.loads(best)):
            agree += 1
        else:
            conflicts.append((describe(section, eid, path), value, json.loads(best), best_n))
    total = agree + add + len(conflicts)
    checked = agree + len(conflicts)
    share = (len(conflicts) / checked) if checked else 0.0

    notes, level = [], 0          # 0 OK, 1 Review, 2 Suspicious
    issue = str(rec.get("issue"))
    m = meta.get(issue) or {}
    created = parse_time(m.get("created_at")) if m.get("created_at") else None
    if created:
        age = (now - created).days
        if age < NEW_ACCOUNT_DAYS:
            notes.append("GitHub account is only %d days old." % age)
            level = max(level, 1)
    else:
        notes.append("Couldn't look up the GitHub account's age.")
    copies = [i for i, (p, sub) in others_by_print.items() if p == fingerprint(rec) and sub != who]
    if copies:
        notes.append("Exactly the same data as #%s from another account: likely one person confirming themselves."
                     % ", #".join(sorted(copies, key=int)))
        level = 2
    if checked >= 10 and share >= SUSPICIOUS_CONFLICT_SHARE:
        notes.append("%d%% of the facts others already reported are contradicted." % round(share * 100))
        level = 2
    elif conflicts and share >= REVIEW_CONFLICT_SHARE:
        notes.append("%d%% of the facts others already reported are contradicted." % round(share * 100))
        level = max(level, 1)
    if sizes and len(sizes) >= 3:
        med = statistics.median(sizes)
        if med and total > BIG_FACTOR * med:
            notes.append("Much larger than usual (%d facts, typical %d)." % (total, med))
            level = max(level, 1)
    return {
        "issue": issue, "login": m.get("login"), "verdict": ("OK", "Review", "Suspicious")[level],
        "facts": total, "agree": agree, "new": add, "conflicts": conflicts, "notes": notes,
    }


def audit(candidates, baseline, meta, now):
    """candidates/baseline: lists of inbox records. Candidates already in the
    baseline are compared against the others only."""
    prints = {str(r.get("issue")): (fingerprint(r), r.get("submitter")) for r in baseline + candidates}
    sizes = [len(fact_list(r)) for r in baseline]
    results = []
    for rec in candidates:
        others = [r for r in baseline if r.get("issue") != rec.get("issue")]
        votes = build.tally(others)
        rest = {i: v for i, v in prints.items() if i != str(rec.get("issue"))}
        results.append(audit_one(rec, votes, rest, sizes, meta, now))
    return results


def show(v):
    s = json.dumps(v, ensure_ascii=False)
    return s if len(s) <= 80 else s[:77] + "..."


def comment_for(r):
    icon = {"OK": "✅", "Review": "⚠️", "Suspicious": "🚩"}[r["verdict"]]
    lines = ["**Audit: %s %s**" % (icon, r["verdict"]), "",
             "%d facts: %d agree with other players, %d are new, %d contradict them." % (
                 r["facts"], r["agree"], r["new"], len(r["conflicts"]))]
    lines += ["- " + n for n in r["notes"]]
    if r["conflicts"]:
        lines += ["", "| Fact | This submission | Others say (players) |", "|---|---|---|"]
        for d, mine, best, n in r["conflicts"][:MAX_EXAMPLES]:
            lines.append("| %s | `%s` | `%s` (%d) |" % (d, show(mine).replace("|", "/"), show(best).replace("|", "/"), n))
        if len(r["conflicts"]) > MAX_EXAMPLES:
            lines.append("…and %d more." % (len(r["conflicts"]) - MAX_EXAMPLES))
    lines += ["", "_Run from Actions → Audit submissions. It only reports: close the PR to reject this submission._"]
    return "\n".join(lines) + "\n"


def report(results, scope):
    lines = ["# Submission audit (%s)" % ("open PRs" if scope == "open" else "all merged submissions"), ""]
    if not results:
        return "\n".join(lines + ["Nothing to audit."]) + "\n"
    lines += ["| Issue | Account | Verdict | Facts | Agree | New | Contradict | Notes |", "|---|---|---|---|---|---|---|---|"]
    for r in sorted(results, key=lambda r: ({"Suspicious": 0, "Review": 1, "OK": 2}[r["verdict"]], int(r["issue"]))):
        lines.append("| #%s | %s | %s | %d | %d | %d | %d | %s |" % (
            r["issue"], r["login"] or "?", r["verdict"], r["facts"], r["agree"], r["new"], len(r["conflicts"]),
            " ".join(r["notes"]).replace("|", "/") or "-"))
    return "\n".join(lines) + "\n"


def load_dir(d):
    out = []
    for f in sorted(pathlib.Path(d).glob("*.json")):
        try:
            rec = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(rec, dict) and rec.get("format") == 1 and rec.get("submitter") and isinstance(rec.get("issue"), int):
            out.append(rec)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--candidates", default=None)
    ap.add_argument("--meta", default=None)
    ap.add_argument("--scope", choices=("open", "all"), default="open")
    ap.add_argument("--report", default="audit.md")
    ap.add_argument("--comments", default=None)
    ap.add_argument("--now", default=None)
    a = ap.parse_args()

    now = parse_time(a.now) if a.now else datetime.datetime.now(datetime.timezone.utc)
    meta = {}
    if a.meta:
        try:
            meta = json.loads(pathlib.Path(a.meta).read_text())
        except (OSError, ValueError):
            meta = {}
    baseline = load_dir(build.INBOX)
    candidates = baseline if a.scope == "all" else (load_dir(a.candidates) if a.candidates else [])
    results = audit(candidates, baseline, meta, now)
    pathlib.Path(a.report).write_text(report(results, a.scope), encoding="utf-8")
    if a.comments:
        d = pathlib.Path(a.comments)
        d.mkdir(parents=True, exist_ok=True)
        for r in results:
            (d / ("%s.md" % r["issue"])).write_text(comment_for(r), encoding="utf-8")
    print(report(results, a.scope))


if __name__ == "__main__":
    main()
