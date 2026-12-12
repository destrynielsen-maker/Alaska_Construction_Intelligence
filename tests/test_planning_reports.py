import json
from pathlib import Path
import unittest

from tempfile import TemporaryDirectory

import collect
import planning_reports


class PlanningIntakeTests(unittest.TestCase):
    def setUp(self):
        intake = Path(__file__).resolve().parents[1] / "data" / "ketchikan-planning-intake.json"
        self.reports = json.loads(intake.read_text(encoding="utf-8"))["reports"]

    def test_official_controls_and_repeat_reconcile(self):
        months, rows = planning_reports.load_observations(self.reports)
        self.assertEqual(months, {"2026-10", "2026-11"})
        self.assertEqual(len(rows), 12)
        self.assertEqual(len({row["case_key"] for row in rows}), 11)
        revised = sorted((row for row in rows if row["case_id"] == "26-043"), key=lambda row: row["activity_date"])
        self.assertEqual([row["activity_date"] for row in revised], ["2026-10-13", "2026-11-10"])
        self.assertEqual(revised[1]["source_status"], "Conditions pending")
        self.assertTrue(all(row["record_kind"] == "planning" and "#page=" in row["source_url"] for row in rows))
        self.assertEqual(planning_reports.load_observations(self.reports * 2), (months, rows))

    def test_incomplete_and_conflicting_intake_fail_validation(self):
        retained = planning_reports.load_observations(self.reports)
        self.reports[0]["cases"].pop()
        with self.assertRaisesRegex(ValueError, "do not reconcile"):
            planning_reports.load_observations(self.reports)
        self.assertEqual(len(retained[1]), 12)


class PlanningReaderTests(unittest.TestCase):
    def test_scoped_reader_links_only_a_whole_validated_page_url(self):
        office = "https://www.kgbak.us/DocumentCenter/View/17011"
        page_one = f"{office}#page=1"
        page_twelve = f"{office}#page=12"
        unverified = "https://example.test/permit#page=1"
        with TemporaryDirectory() as temporary:
            file = Path(temporary) / "planning.csv"
            rows = [{"case_id": "26-043", "description": "<b>case</b>", "source_url": evidence}
                    for evidence in (page_one, page_twelve, unverified)]
            collect.write_csv(file, planning_reports.FIELDS, rows)
            raw = file.read_bytes()
            collect.write_csv_reader(file, "Planning cases", link_planning_evidence=True)
            page = file.with_suffix(".csv.html").read_text(encoding="utf-8")
            self.assertIn(f'<a href="{page_one}">{page_one}</a>', page)
            self.assertIn(f'<a href="{page_twelve}">{page_twelve}</a>', page)
            self.assertNotIn(f'href="{unverified}"', page)
            self.assertIn("&lt;b&gt;case&lt;/b&gt;", page)
            self.assertEqual(file.read_bytes(), raw)

            collect.write_csv_reader(file, "Separate plain CSV reader")
            plain = file.with_suffix(".csv.html").read_text(encoding="utf-8")
            self.assertIn(page_one, plain)
            self.assertNotIn(f'href="{page_one}"', plain)
