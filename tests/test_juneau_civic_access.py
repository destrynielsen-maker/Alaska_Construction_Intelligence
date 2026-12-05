from datetime import date
from pathlib import Path
import unittest
from unittest.mock import patch

import collect
from juneau_civic_access import SOURCE, permit_rows, utc_civil_midnight


START, END = date(2026, 11, 9), date(2026, 11, 14)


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


if __name__ == "__main__":
    unittest.main()
