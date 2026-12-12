from copy import deepcopy
import csv
from datetime import date, datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET

import collect
import planning_reports
import wasilla_reports


ROOT = Path(__file__).resolve().parents[1]
INTAKE = ROOT / "data" / "wasilla-planning-intake.json"


class WasillaPlanningTests(unittest.TestCase):
    def setUp(self):
        self.intake = json.loads(INTAKE.read_text(encoding="utf-8"))
        self.reports = self.intake["reports"]

    def test_reconciled_windows_and_official_controls(self):
        rows = wasilla_reports.load_observations(self.reports)
        self.assertEqual(wasilla_reports.load_observations(self.reports * 2), rows)
        self.assertEqual([report["total"] for report in self.reports], [9, 3, 4, 3])
        self.assertEqual(len(rows), 13)
        self.assertEqual(len({row["case_key"] for row in rows}), 13)
        self.assertTrue(all(row["record_kind"] == "planning" for row in rows))
        self.assertTrue(all(row["date_kind"] == "administrative_decision" for row in rows))
        controls = {
            "AP26-000118": ("2026-09-28", "Duplex", "2080 S Endeavor St", "148421#page=21"),
            "AP26-000109": ("2026-09-24", "Subdivision", "490 E Railroad Ave", "148421#page=21"),
            "AP26-000127": ("2026-10-28", "Commercial Tenant", "2301 E Sun Mountain Ave", "148619#page=23"),
            "AP26-000131": ("2026-11-13", "Commercial Tenant", "1351 W Nugget Cir", "149017#page=11"),
            "AP26-000136": ("2026-12-01", "Single Family Dwelling (SFD)", "", "149237#page=25"),
        }
        index = {row["case_id"]: row for row in rows}
        for case_id, (date_value, scope, location, document) in controls.items():
            with self.subTest(case_id=case_id):
                row = index[case_id]
                self.assertEqual((row["activity_date"], row["description"], row["location"]),
                                 (date_value, scope, location))
                self.assertEqual(row["source_url"], f"https://cityofwasilla.civicweb.net/document/{document}")
        self.assertNotIn("AP26-000133", index)
        self.assertIn("AP26-000134", index)
        health = wasilla_reports.source_health(self.intake, rows)
        self.assertEqual((health["coverage_start"], health["coverage_end"]), ("2026-09-16", "2026-12-01"))
        self.assertEqual(health["status"], "manual")
        self.assertIn("2026-10-21 to 2026-11-03", health["limitation"])

    def test_incomplete_or_revised_reports_require_review(self):
        incomplete = deepcopy(self.reports)
        incomplete[1]["approvals"].pop()
        with self.assertRaisesRegex(ValueError, "does not reconcile"):
            wasilla_reports.load_observations(incomplete)
        counted = deepcopy(self.reports)
        counted[0]["subtotals"]["Temporary Use"] -= 1
        counted[0]["subtotals"]["Duplex"] += 1
        with self.assertRaisesRegex(ValueError, "does not reconcile"):
            wasilla_reports.load_observations(counted)
        conflicting = deepcopy(self.reports[1])
        conflicting["approvals"][0][3] = "Revised address"
        with self.assertRaisesRegex(ValueError, "Conflicting reviewed versions"):
            wasilla_reports.load_observations(self.reports + [conflicting])

    def test_published_planning_parity_and_failure_retention(self):
        config = collect.load_json(ROOT / "source.json", {})
        borough_intake = collect.load_json(ROOT / "data" / "ketchikan-planning-intake.json", {})
        _, borough_baseline = planning_reports.load_observations(borough_intake["reports"])
        retained = collect.load_json(ROOT / "data" / "permits.json", {})["permits"]
        with TemporaryDirectory() as temporary, patch.object(collect, "pull", side_effect=OSError("source unavailable")):
            base = Path(temporary)
            data, public = base / "data", base / "public"
            for name in ("permits.json", "source-health.json"):
                collect.write_text(data / name, (ROOT / "data" / name).read_text(encoding="utf-8"))
            health = collect.run(config, data, public, date(2026, 12, 11),
                                 timestamp=datetime(2026, 12, 12, 1, 30, tzinfo=timezone.utc))
            self.assertEqual(health["status"], "failed")
            self.assertEqual(collect.load_json(public / "data" / "permits.json", {})["permits"], retained)
            observations = collect.load_json(public / "data" / "planning.json", {})["observations"]
            with (public / "data" / "planning.csv").open(newline="", encoding="utf-8") as handle:
                self.assertEqual(list(csv.DictReader(handle)), observations)
            self.assertEqual([row for row in observations if row["issuer"] == wasilla_reports.ISSUER],
                             wasilla_reports.load_observations(self.reports))
            self.assertEqual([row for row in observations if row["issuer"] == planning_reports.ISSUER], borough_baseline)
            reader = (public / "data" / "planning.csv.html").read_text(encoding="utf-8")
            home = (public / "index.html").read_text(encoding="utf-8")
            self.assertIn('href="data/planning.csv.html">Planning cases and land-use approvals', home)
            self.assertIn('href="https://cityofwasilla.civicweb.net/document/148421#page=21"', reader)
            for name in collect.FEEDS:
                feed = ET.parse(public / "feeds" / f"{name}.xml")
                for guid in feed.findall("./channel/item/guid"):
                    self.assertIn(guid.text, {row["key"] for row in retained})

    @unittest.skipUnless(os.environ.get("WASILLA_OFFICIAL_REPLAY") == "1", "Optional public packet replay")
    def test_replay_official_packet_bytes(self):
        for report in self.reports:
            with self.subTest(meeting=report["meeting_date"]), collect.request(report["source_url"]) as response:
                content = response.read()
                self.assertTrue(content.startswith(b"%PDF-"))
                self.assertEqual(sha256(content).hexdigest(), report["sha256"])
