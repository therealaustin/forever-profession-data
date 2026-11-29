"""Turn one submission issue into data/inbox/<issue>.json.

Run by .github/workflows/submission.yml. The issue body is read from a file
(never passed through a shell), decoded by tools/skilline.py and saved as
plain JSON together with a short hash of the submitter's GitHub user ID.

Usage:
  python -I tools/ingest.py --body-file body.txt --user-id 123 --issue 7 \
      --recent 1 [--date 2026-11-29] [--summary summary.md]

Exit status 0 with "accepted=true|false" in $GITHUB_OUTPUT. A rejected
submission is not an error: the summary explains why.
"""

import argparse
import datetime
import hashlib
import json
import os
import pathlib
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import skilline  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
INBOX = ROOT / "data" / "inbox"
KNOWN = pathlib.Path(__file__).with_name("known_ids.json")
MAX_BODY = skilline.MAX_TEXT * 2 + 16 * 1024
MAX_PER_DAY = 5
CC0 = re.compile(r"-\s*\[[xX]\]\s*I release")
FORMAT = 1


ATTACHMENT = re.compile(r"https://github\.com/user-attachments/files/\d+/[A-Za-z0-9._\-]+\.txt")
ATTACHMENT_HOSTS = ("github.com", "objects.githubusercontent.com", "github-production-user-asset-6210df.s3.amazonaws.com")


def fetch_attachment(body):
    """The share line from a .txt file attached to the issue, or None."""
    m = ATTACHMENT.search(body or "")
    if not m:
        return None

    class Guard(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            host = urllib.parse.urlparse(newurl).hostname or ""
            if not newurl.startswith("https://") or not (host in ATTACHMENT_HOSTS or host.endswith(".githubusercontent.com")):
                raise urllib.error.URLError("unexpected redirect")
            return super().redirect_request(req, fp, code, msg, headers, newurl)

    opener = urllib.request.build_opener(Guard)
    try:
        with opener.open(urllib.request.Request(m.group(0), headers={"User-Agent": "forever-profession-data"}),
                         timeout=20) as r:
            data = r.read(skilline.MAX_TEXT + 1)
    except (urllib.error.URLError, OSError, ValueError):
        return None
    if len(data) > skilline.MAX_TEXT:
        return None
    return data.decode("utf-8", errors="replace")


def submitter_hash(user_id):
    """Keeps GitHub logins out of the data files. Not a secret: user IDs are public."""
    return hashlib.sha256(("forever-profession-data:%d" % user_id).encode()).hexdigest()[:12]


def known_recipes():
    try:
        return set(json.loads(KNOWN.read_text())["recipes"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def drop_unknown(payload, known):
    """Hold back recipe IDs the client data doesn't have. Returns how many."""
    if not known:
        return 0
    dropped = [rid for rid in payload["recipes"] if rid not in known]
    for rid in dropped:
        del payload["recipes"][rid]
    for t in payload["trainers"].values():
        before = len(t["services"])
        t["services"] = [s for s in t["services"] if "recipe" not in s or s["recipe"] in known]
        dropped += [None] * (before - len(t["services"]))
    for tid in [k for k, t in payload["trainers"].items() if not t["services"]]:
        del payload["trainers"][tid]
    return len(dropped)


def counts(payload):
    return {k: len(v) for k, v in payload.items()}


def ingest(body, user_id, issue, recent, date, attachment=None):
    """Returns (record or None, list of summary lines)."""
    if not isinstance(body, str) or len(body) > MAX_BODY:
        return None, ["The submission is too large. Share only what's new since your last submission."]
    if recent > MAX_PER_DAY:
        return None, ["You've sent more than %d submissions in the last day. Please try again tomorrow." % MAX_PER_DAY]
    if not CC0.search(body):
        return None, ["Please tick **I release this data under CC0** so the data can be shared, then edit the issue."]
    line = skilline.find_line(body) or skilline.find_line(attachment)
    payload, err = skilline.decode(line)
    if not payload:
        return None, ["This couldn't be read: %s." % (err or "unknown problem"),
                      "Copy the whole line from Skillionaire's *Share with everyone* window and edit the issue."]
    dropped = drop_unknown(payload, known_recipes())
    n = counts(payload)
    if not any(n.values()):
        return None, ["The line was read, but it holds nothing that can be published."]
    record = {
        "format": FORMAT, "issue": issue, "submitter": submitter_hash(user_id), "received": date,
        "facts": {section: {str(k): v for k, v in sorted(entries.items())} for section, entries in payload.items()},
    }
    lines = ["Thanks! Read **%d recipes, %d items, %d NPCs and %d trainers**." % (
        n["recipes"], n["items"], n["npcs"], n["trainers"])]
    if dropped:
        lines.append("%d recipe IDs the game's client data doesn't know were held back." % dropped)
    lines.append("A pull request adds them to the library. A fact is published once two different players report it.")
    return record, lines


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--body-file", required=True)
    ap.add_argument("--user-id", type=int, required=True)
    ap.add_argument("--issue", type=int, required=True)
    ap.add_argument("--recent", type=int, default=1)
    ap.add_argument("--date", default=datetime.date.today().isoformat())
    ap.add_argument("--summary", default="summary.md")
    a = ap.parse_args()

    with open(a.body_file, "rb") as f:
        body = f.read(MAX_BODY + 1).decode("utf-8", errors="replace")
    attachment = None if skilline.find_line(body) else fetch_attachment(body)
    record, lines = ingest(body, a.user_id, a.issue, a.recent, a.date, attachment)
    if record:
        INBOX.mkdir(parents=True, exist_ok=True)
        out = INBOX / ("%d.json" % a.issue)
        out.write_text(json.dumps(record, indent=1, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
    pathlib.Path(a.summary).write_text("\n\n".join(lines) + "\n", encoding="utf-8")
    gh_out = os.environ.get("GITHUB_OUTPUT")
    if gh_out:
        with open(gh_out, "a") as f:
            f.write("accepted=%s\n" % ("true" if record else "false"))
    print("\n".join(lines))


if __name__ == "__main__":
    main()
