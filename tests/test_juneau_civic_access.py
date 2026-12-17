import csv
from datetime import date, datetime, timezone
import json
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from xml.etree import ElementTree

import collect
from juneau_civic_access import SOURCE, browser_snapshot, permit_rows, utc_civil_midnight


START, END = date(2026, 11, 9), date(2026, 11, 14)
ROOT = Path(__file__).resolve().parents[1]


def row(number, index, *, issued="2026-11-12T00:00:00", status="Issued", module=2,
        kind="Residential - NEW", work_scope="BLD - Residential - New"):
    return {
        "CaseNumber": number,
        "CaseId": f"06a831d4-939a-4bb1-b45e-{index:012d}",
        "CaseType": kind,
        "CaseWorkclass": work_scope,
        "CaseStatus": status,
        "IssueDate": issued,
        "ModuleName": module,
    }


class JuneauSourceTests(unittest.TestCase):
    def test_date_bounds_use_juneau_midnight_through_dst_transition(self):
        self.assertEqual(utc_civil_midnight(date(2026, 6, 1)), "2026-06-01T08:00:00.000Z")
        self.assertEqual(utc_civil_midnight(date(2026, 11, 1)), "2026-11-01T08:00:00.000Z")
        self.assertEqual(utc_civil_midnight(date(2026, 11, 2)), "2026-11-02T09:00:00.000Z")

    def test_positive_scope_uses_civil_date_and_issuer_detail(self):
        control = row("BLD20260848", 1, issued="2026-11-12T12:44:00")
        installed = row("BLD20260830", 2, kind="Residential – DIRECT EQUIPMENT REPLACEMENT & INSTALLS",
                        work_scope="BLD - Residential - Simple OTC/ Direct Replacement")
        utility = row("UTL20260156", 3, kind="Utility Water Permit", work_scope="UTL - Utility Water Permit")
        pending = row("BLD20260900", 4, status="Ready to Issue")
        snapshot = {"count": 4, "records": [control, installed, utility, pending]}
        ((official, link),) = permit_rows(snapshot, START, END)
        self.assertEqual(official["CaseNumber"], "BLD20260848")
        self.assertEqual(official["IssueDate"], "2026-11-12")
        self.assertEqual(link, f"{SOURCE}#/permit/{control['CaseId']}")

    def test_preserves_only_the_official_location_address_role(self):
        control = dict(row("BLD20260848", 1), WorksiteAddress="1 Example Way", WorksiteCity="Juneau")
        for role, expected in (("Location", "1 Example Way"), ("Mailing", None), (None, None)):
            with self.subTest(role=role):
                snapshot = {"count": 1, "records": [dict(control, AddressRole=role)]}
                ((accepted, _),) = permit_rows(snapshot, START, END)
                self.assertEqual(accepted["SourceSiteAddress"], expected)
    def test_rejects_incomplete_duplicate_nonpermit_and_invalid_date(self):
        sample = row("BLD20260848", 1)
        for records, count, error in (
            ([sample], 2, "count"),
            ([sample, sample], 2, "duplicate"),
            ([dict(sample, ModuleName=1)], 1, "non-permit"),
            ([dict(sample, IssueDate="2026-11-15T00:00:00")], 1, "outside"),
            ([dict(sample, IssueDate=None)], 1, "missing"),
        ):
            with self.subTest(error=error), self.assertRaisesRegex(RuntimeError, error):
                permit_rows({"count": count, "records": records}, START, END)

    @patch("juneau_civic_access.browser_snapshot")
    def test_scaffold_preserves_exact_issuer_and_official_id(self, snapshot):
        config = collect.load_json(Path(__file__).resolve().parents[1] / "source.json", {})
        snapshot.return_value = {"count": 1, "records": [row("BLD20260848", 1)]}
        permits = collect.pull(config, START, END, collect.source_timezone(config))
        collect.check_controls(config, permits, START, END)
        permit = next(iter(permits.values()))
        self.assertEqual(permit["key"], "AK:CITY AND BOROUGH OF JUNEAU:BLD20260848")
        self.assertEqual(permit["classification"], "RESIDENTIAL")
        self.assertTrue(permit["issued_flag"])

    @patch("juneau_civic_access.browser_snapshot")
    def test_rolling_window_scope_receipt_and_failed_refresh(self, snapshot):
        config = collect.load_json(ROOT / "source.json", {})
        observed = datetime(2026, 12, 17, 8, 0, tzinfo=timezone.utc)
        records = [
            row("BLD20260848", 1, issued="2026-11-12T00:00:00"),
            dict(row("BLD20260543", 2, issued="2026-10-07"), AddressRole="Mailing",
                 WorksiteAddress="Do not use", WorksiteCity="Do not use"),
            row("UTL20260156", 3, issued="2026-12-16", kind="Utility Water Permit"),
        ]
        snapshot.return_value = {"records": records, "pages": 1, "count": 3}
        with TemporaryDirectory() as folder:
            data, public = Path(folder) / "data", Path(folder) / "public"
            success = collect.run(config, data, public, timestamp=observed)
            snapshot.assert_called_once_with(date(2026, 9, 18), date(2026, 12, 16))
            self.assertEqual(success["last_successful_search"], {
                "source_record_count": 3, "source_page_count": 1, "latest_source_issue_date": "2026-12-16",
            })
            self.assertEqual(success["latest_collected_record_date"], "2026-11-12")
            self.assertEqual(success["collected_count"], 2)
            self.assertIn("without a verified jobsite: 2", success["limitation"])
            initial = collect.load_json(data / "permits.json", {})["permits"]
            self.assertTrue(all(not p["address"] and not p["city"] and not p["contractor"] for p in initial))
            self.assertTrue(all(p["first_observed_at"] == success["last_attempt_at"] for p in initial))
            snapshot.return_value = {"records": [row("BLD20260848", 1, issued="2026-12-17")], "pages": 1, "count": 1}
            failure = collect.run(config, data, public, timestamp=observed.replace(hour=10))
            self.assertEqual(failure["status"], "failed")
            self.assertIsNone(failure["collected_count"])
            for field in ("last_successful_refresh", "last_successful_search", "coverage_start", "coverage_end"):
                self.assertEqual(failure[field], success[field])
            self.assertEqual(collect.load_json(data / "permits.json", {})["permits"], initial)

    @unittest.skipUnless(os.getenv("GITHUB_HEAD_REF") == "collector/juneau-90-day-issued", "Hosted public search")
    def test_90_day_public_controls_and_retention(self):
        config = collect.load_json(ROOT / "source.json", {})
        start, end = date(2026, 9, 18), date(2026, 12, 16)
        result = browser_snapshot(start, end)
        self.assertEqual((result["count"], result["pages"]), (280, 12))
        prior = {r["permit_number"]: r for r in collect.load_json(ROOT / "data/permits.json", {})["permits"]}
        backfill = {
            "BLD20260409": "2026-09-22",
            "BLD20260509": "2026-10-12",
            "BLD20260543": "2026-10-07",
            "BLD20260554": "2026-09-22",
            "BLD20260571": "2026-09-21",
            "BLD20260592": "2026-10-28",
            "BLD20260597": "2026-09-21",
            "BLD20260712": "2026-10-22",
            "BLD20260717": "2026-10-16",
            "BLD20260738": "2026-10-28",
            "BLD20260750": "2026-10-26",
            "BLD20260766": "2026-10-15",
            "BLD20260767": "2026-10-13",
            "BLD20260768": "2026-10-08",
            "BLD20260782": "2026-10-13",
            "BLD20260792": "2026-11-03",
            "BLD20260819": "2026-11-03",
        }
        with TemporaryDirectory() as folder:
            data, public = Path(folder) / "data", Path(folder) / "public"
            shutil.copytree(ROOT / "data", data)
            with patch("juneau_civic_access.browser_snapshot", return_value=result):
                for _ in range(2):
                    success = collect.run(config, data, public, as_of=end, acceptance=True)
            self.assertEqual(success["collected_count"], 26)
            rows = collect.load_json(public / "data/permits.json", {})["permits"]
            indexed = {r["permit_number"]: r for r in rows}
            self.assertEqual(len(rows), len(indexed))
            self.assertEqual(set(indexed), set(prior) | set(backfill))
            for number, old in prior.items():
                for field in ("key", "issue_date", "source_url", "first_observed_at", "revisions"):
                    self.assertEqual(indexed[number][field], old[field])
            for number, day in backfill.items():
                p = indexed[number]
                self.assertEqual((p["issued_date"], p["classification"]), (day, "RESIDENTIAL"))
                self.assertTrue(p["issued_flag"] and p["first_observed_at"][:10] > day)
                self.assertFalse(p["contractor"] or p["units"] or p["revisions"])
            self.assertEqual({n for n,r in indexed.items() if not r["address"]}, {"BLD20260543", "BLD20260572"})
            self.assertEqual(indexed["BLD20260571"]["address"], "3117 WILDMEADOW CT JUNEAU AK 99801")
            self.assertEqual(indexed["BLD20260409"]["address"], indexed["BLD20260792"]["address"])
            self.assertEqual({n for n,r in indexed.items() if r["classification"] == "COMMERCIAL"},
                             {"BLD20260823", "BLD20260226"})
            with patch("juneau_civic_access.browser_snapshot", side_effect=RuntimeError("Isolated timeout")):
                failed = collect.run(config, data, public, as_of=end)
            self.assertEqual(failed["status"], "failed")
            self.assertEqual(failed["last_successful_search"], success["last_successful_search"])
            self.assertEqual(collect.load_json(public / "data/permits.json", {})["permits"], rows)
            with (public / "data/permits.csv").open(encoding="utf-8", newline="") as source:
                exported = list(csv.DictReader(source))
            self.assertEqual(len(exported), len(rows))
            self.assertEqual({r["key"]: r["issued_date"] for r in exported}, {r["key"]: r["issued_date"] for r in rows})
            for feed, category in collect.FEEDS.items():
                published = ElementTree.parse(public / "feeds" / f"{feed}.xml").findall("./channel/item/guid")
                self.assertEqual({i.text for i in published}, {r["key"] for r in rows if not category or r["classification"] == category})
            print("Juneau 90-day search proof", json.dumps(success))


if __name__ == "__main__":
    unittest.main()
