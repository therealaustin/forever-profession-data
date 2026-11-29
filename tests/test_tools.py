"""Unit tests for the submission tools. Run: python -I -m unittest discover -s tests"""

import base64
import json
import pathlib
import sys
import unittest
import zlib

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "tools"))

import audit  # noqa: E402
import build  # noqa: E402
import ingest  # noqa: E402
import skilline  # noqa: E402

SAMPLE = (HERE / "fixtures" / "sample.txt").read_text().strip()
CC0_TICK = "### Data license\n\n- [X] I release this data under CC0 1.0 (public domain)\n"


def body(line):
    return "### Share line\n\n```text\n%s\n```\n\n%s" % (line, CC0_TICK)


def compressed(line, wbits):
    raw = base64.b64decode(line[4:])
    c = zlib.compressobj(9, zlib.DEFLATED, wbits)
    return "SK3Z:" + base64.b64encode(c.compress(raw) + c.flush()).decode()


class Decode(unittest.TestCase):
    def test_sample_round_trip(self):
        p, err = skilline.decode(SAMPLE)
        self.assertIsNone(err)
        self.assertEqual(p["recipes"][3275]["reagents"], [[2589, 1]])
        self.assertEqual(p["npcs"][5154]["name"], "Poranna Snowbraid")
        self.assertEqual(p["npcs"][5150]["x"], 0.541)
        src = p["items"][2320]["sources"][0]
        self.assertEqual(src["npc"], 5154)
        self.assertNotIn("note", src)                 # free text never kept
        self.assertNotIn("updated", p["trainers"][5150])
        self.assertEqual([s.get("recipe") for s in p["trainers"][5150]["services"]], [3275, 3276])

    def test_compressed_any_wrapper(self):
        for wbits in (-15, 15, 31):
            p, err = skilline.decode(compressed(SAMPLE, wbits))
            self.assertIsNone(err, wbits)
            self.assertIn(3275, p["recipes"])

    def test_rejects(self):
        cases = {
            "": "no Skillionaire",
            "hello": "not a Skillionaire",
            "SK3:" + "A" * (skilline.MAX_TEXT + 10): "too large",
            "SK3Z:!!!!": "damaged",
            "SK3:" + base64.b64encode(b"[3,[[1,_x").decode(): "",
            "SK3:" + base64.b64encode(b"[4,]").decode(): "version",
        }
        for line, reason in cases.items():
            p, err = skilline.decode(line)
            self.assertIsNone(p, line[:20])
            self.assertIn(reason, err)

    def test_decompression_bomb(self):
        bomb = zlib.compress(b"[" * 10 + b"0," * (3 * 1024 * 1024))
        p, err = skilline.decode("SK3Z:" + base64.b64encode(bomb).decode())
        self.assertIsNone(p)
        self.assertEqual(err, "too large")

    def test_too_deep(self):
        p, err = skilline.decode("SK3:" + base64.b64encode(b"[" * 50 + b"]" * 50).decode())
        self.assertIsNone(p)
        self.assertEqual(err, "too deep")

    def test_bad_fields_dropped(self):
        # Recipe with an unknown profession index, NPC with escape codes and an out-of-range coord.
        raw = b"[3,[[1,99,]][][[1,Sj:|cff00ff00Evil|r<b>1,_1,5000,]][][]]"
        p, err = skilline.decode("SK3:" + base64.b64encode(raw).decode())
        self.assertIsNone(err)
        self.assertEqual(p["recipes"], {})
        self.assertEqual(p["npcs"][1], {"name": "Evilb", "role": "vendor", "mapID": 1})

    def test_find_line(self):
        self.assertEqual(skilline.find_line("x\n```\nSK3:AB\nCD\n```"), "SK3:ABCD")
        self.assertIsNone(skilline.find_line("nothing here"))


class Ingest(unittest.TestCase):
    def test_accepts(self):
        rec, lines = ingest.ingest(body(SAMPLE), 42, 7, 1, "2026-11-29")
        self.assertIsNotNone(rec, lines)
        self.assertEqual(rec["issue"], 7)
        self.assertEqual(rec["submitter"], ingest.submitter_hash(42))
        self.assertIn("3275", rec["facts"]["recipes"])
        self.assertIn("2 recipes", lines[0])

    def test_needs_cc0(self):
        rec, lines = ingest.ingest(body(SAMPLE).replace("[X]", "[ ]"), 42, 7, 1, "2026-11-29")
        self.assertIsNone(rec)
        self.assertIn("CC0", lines[0])

    def test_daily_limit(self):
        rec, lines = ingest.ingest(body(SAMPLE), 42, 7, ingest.MAX_PER_DAY + 1, "2026-11-29")
        self.assertIsNone(rec)

    def test_unknown_recipes_held_back(self):
        p, _ = skilline.decode(SAMPLE)
        n = ingest.drop_unknown(p, {3275})
        self.assertNotIn(2963, p["recipes"])
        self.assertEqual(n, 2)   # recipe 2963 and the trainer's 3276 service
        self.assertEqual(len(p["trainers"][5150]["services"]), 1)

    def test_attachment_line(self):
        rec, _ = ingest.ingest("see file\n\n" + CC0_TICK, 42, 7, 1, "2026-11-29", attachment=SAMPLE + "\n")
        self.assertIsNotNone(rec)

    def test_attachment_url_pattern(self):
        ok = "https://github.com/user-attachments/files/123/skil.txt"
        self.assertEqual(ingest.ATTACHMENT.search("x " + ok + ")").group(0), ok)
        self.assertIsNone(ingest.ATTACHMENT.search("https://evil.example/user-attachments/files/1/a.txt"))

    def test_bad_line_explained(self):
        rec, lines = ingest.ingest(body("SK3:garbage"), 42, 7, 1, "2026-11-29")
        self.assertIsNone(rec)
        self.assertIn("couldn't be read", lines[0])


class Build(unittest.TestCase):
    def rec(self, user, issue, line=SAMPLE):
        r, _ = ingest.ingest(body(line), user, issue, 1, "2026-11-%02d" % issue)
        return json.loads(json.dumps(r))      # as read back from disk

    def test_one_player_is_not_trusted(self):
        facts, trusted = build.build([self.rec(1, 1), self.rec(1, 2)])
        self.assertNotIn("npcs", trusted)
        self.assertEqual(facts["npcs"]["5154"]["name"][0]["confirmations"], 1)
        self.assertEqual(trusted["meta"]["contributors"], 1)

    def test_two_players_are_trusted(self):
        facts, trusted = build.build([self.rec(1, 1), self.rec(2, 2)])
        npc = trusted["npcs"]["5154"]
        self.assertEqual(npc["name"], "Poranna Snowbraid")
        self.assertEqual(npc["position"], [1455, 0.6, 0.36])
        self.assertEqual(trusted["items"]["2320"]["sources"][0]["npc"], 5154)
        self.assertEqual(len(trusted["trainers"]["5150"]["services"]), 2)
        self.assertEqual(trusted["meta"]["lastSubmission"], "2026-11-02")

    def test_conflict_needs_a_majority(self):
        a, b, c = self.rec(1, 1), self.rec(2, 2), self.rec(3, 3)
        b["facts"]["npcs"]["5154"]["name"] = "Fake Name"
        c["facts"]["npcs"]["5154"]["name"] = "Fake Name"
        _, trusted = build.build([a, b])
        self.assertNotIn("name", trusted.get("npcs", {}).get("5154", {}))   # 1 vs 1: nothing published
        _, trusted = build.build([a, b, c, self.rec(4, 4)])
        self.assertNotIn("name", trusted["npcs"]["5154"])                    # 2 vs 2: still nothing
        _, trusted = build.build([a, b, c])
        self.assertEqual(trusted["npcs"]["5154"]["name"], "Fake Name")       # 2 vs 1: majority wins

    def test_bad_entry_does_not_stop_build(self):
        a, b = self.rec(1, 1), self.rec(2, 2)
        a["facts"]["items"]["2320"]["sources"] = "junk"
        a["facts"]["npcs"]["9"] = "junk"
        _, trusted = build.build([a, b])
        self.assertIn("5154", trusted["npcs"])


class Audit(unittest.TestCase):
    NOW = audit.parse_time("2026-12-31T00:00:00Z")
    OLD = {"created_at": "2020-01-01T00:00:00Z", "login": "veteran"}

    def rec(self, user, issue):
        r, _ = ingest.ingest(body(SAMPLE), user, issue, 1, "2026-11-29")
        return json.loads(json.dumps(r))

    def meta(self, *issues, new=()):
        m = {str(i): dict(self.OLD) for i in issues}
        for i in new:
            m[str(i)] = {"created_at": "2026-12-25T00:00:00Z", "login": "fresh"}
        return m

    def test_agreeing_submission_is_ok(self):
        a, b = self.rec(1, 1), self.rec(2, 2)
        b["facts"]["npcs"]["5154"]["x"] = 0.61       # moved a little: still the same spot
        (r,) = audit.audit([b], [a], self.meta(1, 2), self.NOW)
        self.assertEqual(r["verdict"], "OK", r)
        self.assertEqual(r["conflicts"], [])
        self.assertGreater(r["agree"], 10)

    def test_new_account_needs_review(self):
        b = self.rec(2, 2)
        b["facts"]["items"]["2589"]["vendorSell"] = 14     # not an exact copy
        (r,) = audit.audit([b], [self.rec(1, 1)], self.meta(1, new=[2]), self.NOW)
        self.assertEqual(r["verdict"], "Review")
        self.assertIn("6 days old", r["notes"][0])

    def test_copy_from_another_account_is_suspicious(self):
        a = self.rec(1, 1)
        b = self.rec(2, 2)
        (r,) = audit.audit([b], [a], self.meta(1, 2), self.NOW)
        self.assertEqual(r["verdict"], "Suspicious")
        self.assertIn("#1", " ".join(r["notes"]))

    def test_many_contradictions_are_suspicious(self):
        a, b = self.rec(1, 1), self.rec(2, 2)
        b["facts"]["trainers"]["5150"]["name"] = "Fake"
        b["facts"]["trainers"]["5150"]["x"] = 0.99
        for n in b["facts"]["npcs"].values():
            n["name"] = "Fake"
            n["x"] = 0.99
        b["facts"]["items"]["2320"]["vendorBuy"] = 999999
        b["facts"]["recipes"]["3275"]["reagents"] = [[1, 1]]
        b["facts"]["recipes"]["3275"]["yellow"] = 1
        b["facts"]["recipes"]["2963"]["yellow"] = 1
        (r,) = audit.audit([b], [a], self.meta(1, 2), self.NOW)
        self.assertEqual(r["verdict"], "Suspicious", r)
        self.assertIn("npc 5154 name", [c[0] for c in r["conflicts"]])
        text = audit.comment_for(r)
        self.assertIn("Suspicious", text)
        self.assertIn("999999", text)

    def test_own_earlier_reports_dont_count(self):
        a, b = self.rec(1, 1), self.rec(1, 2)
        b["facts"]["npcs"]["5154"]["name"] = "Changed"
        (r,) = audit.audit([b], [a], self.meta(1, 2), self.NOW)
        self.assertEqual(r["conflicts"], [])

    def test_all_scope_compares_with_the_others(self):
        recs = [self.rec(1, 1), self.rec(2, 2)]
        recs[1]["facts"]["npcs"]["5154"]["name"] = "Fake"
        results = audit.audit(recs, recs, self.meta(1, 2), self.NOW)
        self.assertEqual(len(results), 2)
        self.assertTrue(all(len(r["conflicts"]) == 1 for r in results))
        self.assertIn("| #", audit.report(results, "all"))


if __name__ == "__main__":
    unittest.main()
