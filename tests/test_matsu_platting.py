import csv
from hashlib import sha256
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import collect
import matsu_platting


ROOT = Path(__file__).resolve().parents[1]


class MatSuPlattingTest(unittest.TestCase):
    def setUp(self):
        self.intake = collect.load_json(ROOT / "data" / "matsu-platting-intake.json", {})
        self.reports = self.intake["reports"]

    def test_reconcile_scope_and_evidence(self):
        rows = matsu_platting.load_observations(self.reports)
        cases = {row["case_id"]: row for row in rows}
        self.assertEqual(len(cases), len(rows))
        self.assertEqual([report["case_count"] for report in self.reports], [3, 9, 2])
        self.assertEqual(len(cases), 11)
        self.assertTrue({"2026-116", "2026-126", "2026-127"}.isdisjoint(cases))
        self.assertTrue(cases["2026-097"]["location"].startswith("City of Wasilla"))
        self.assertEqual(cases["2026-097"]["issuer"], matsu_platting.ISSUER)
        self.assertEqual(cases["2026-130"]["activity_date"], "2026-12-09")
        self.assertIn("7 conditions (minutes p. 2)", cases["2026-130"]["source_status"])
        self.assertEqual(cases["2026-130"]["source_url"],
                         "https://matsugov.us/docs/meetings/25254/Minutes-120926.pdf#page=1")
        self.assertEqual(rows, matsu_platting.load_observations(self.reports + self.reports))
        self.assertEqual(matsu_platting.source_health(self.intake, rows)["status"], "manual")
        with self.assertRaisesRegex(ValueError, "does not reconcile"):
            matsu_platting.load_observations([{**self.reports[0], "cases": self.reports[0]["cases"][:1]}])

    def test_planning_exports_keep_issued_scope(self):
        config = collect.load_json(ROOT / "source.json", {})
        retained = collect.load_json(ROOT / "data" / "permits.json", {})["permits"]
        health = collect.load_json(ROOT / "data" / "source-health.json", {})
        with TemporaryDirectory() as temporary:
            output = Path(temporary)
            collect.publish(output / "public", output / "data", config, retained, health)
            public = output / "public" / "data"
            self.assertEqual(collect.load_json(public / "permits.json", {})["permits"], retained)
            rows = collect.load_json(public / "planning.json", {})["observations"]
            self.assertEqual(len(rows), 36)
            with (public / "planning.csv").open(newline="", encoding="utf-8") as handle:
                self.assertEqual(list(csv.DictReader(handle)), rows)
            self.assertIn('href="https://matsugov.us/docs/meetings/25248/AB-Minutes-112526.pdf#page=1"',
                          (public / "planning.csv.html").read_text(encoding="utf-8"))
            for name in collect.FEEDS:
                self.assertNotIn("MATANUSKA", (output / "public" / "feeds" / f"{name}.xml").read_text())

    @unittest.skipUnless(os.environ.get("MATSU_OFFICIAL_REPLAY") == "1", "Optional official minutes replay")
    def test_replay_official_minutes_bytes(self):
        for report in self.reports:
            with self.subTest(meeting=report["meeting_date"]), collect.request(report["source_url"]) as response:
                body = response.read()
                self.assertTrue(body.startswith(b"%PDF-"))
                self.assertEqual(sha256(body).hexdigest(), report["sha256"])
