import json
from pathlib import Path
import unittest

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
