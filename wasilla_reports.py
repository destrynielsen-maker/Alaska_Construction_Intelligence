"""Validate reviewed City of Wasilla land-use approval ledgers."""

from collections import Counter
from datetime import date
import re

from planning_reports import FIELDS


ISSUER = "City of Wasilla"
INDEX = "https://cityofwasilla.civicweb.net/Portal/MeetingInformation.aspx?Id=5002"
EXCLUDED_SUBTYPES = {"Signs, Temporary", "Temporary Use"}


def validate_source(value):
    if not re.fullmatch(r"https://cityofwasilla\.civicweb\.net/document/[1-9]\d*", value):
        raise ValueError("A City of Wasilla meeting packet URL is required")


def iso_date(value):
    parsed = date.fromisoformat(value)
    if parsed.isoformat() != value:
        raise ValueError(f"Expected a YYYY-MM-DD date: {value}")
    return parsed


def load_observations(reports):
    batches = {}
    cases = {}
    for report in reports:
        source = report["source_url"]
        validate_source(source)
        if source in batches:
            if batches[source] != report:
                raise ValueError(f"Conflicting reviewed versions of Wasilla packet: {source}")
            continue
        meeting = iso_date(report["meeting_date"])
        start, end = (iso_date(report[field]) for field in ("window_start", "window_end"))
        page = report["log_page"]
        approvals = report["approvals"]
        if not (
            start <= end <= meeting
            and type(page) is int and type(report["pages"]) is int and 1 <= page <= report["pages"]
            and re.fullmatch(r"[0-9a-f]{64}", report["sha256"])
            and type(report["total"]) is int and report["total"] == len(approvals)
            and report["subtotals"] == dict(Counter(approval[2] for approval in approvals))
        ):
            raise ValueError(f"Wasilla planning ledger does not reconcile: {source}")
        batches[source] = report
        for case_id, activity, subtype, location in approvals:
            if not (
                re.fullmatch(r"AP\d{2}-\d{6}", case_id)
                and start <= iso_date(activity) <= end
                and isinstance(subtype, str) and subtype.strip()
                and isinstance(location, str)
            ):
                raise ValueError(f"Invalid Wasilla administrative approval: {case_id}")
            case_key = f"AK:CITY OF WASILLA:PLANNING:{case_id}"
            key = f"{case_key}:administrative_decision:{activity}"
            if key in cases:
                raise ValueError(f"Duplicate Wasilla administrative approval: {case_id}")
            cases[key] = dict(zip(FIELDS, (
                key, case_key, "planning", ISSUER, case_id, meeting.isoformat()[:7], activity,
                "administrative_decision", subtype, location, "Administrative Approval Permit",
                f"{source}#page={page}",
            )))
    rows = (row for row in cases.values() if row["description"] not in EXCLUDED_SUBTYPES)
    return sorted(rows, key=lambda row: (row["activity_date"], row["key"]), reverse=True)


def source_health(intake, rows):
    windows = sorted({(report["window_start"], report["window_end"]) for report in intake["reports"]})
    latest = max(row["activity_date"] for row in rows)
    ranges = ", ".join(f"{start} to {end}" for start, end in windows)
    return {
        "state": "AK",
        "issuer": ISSUER,
        "record_kind": "planning",
        "source_name": "Wasilla Planning Commission administrative approval ledgers",
        "source_url": INDEX,
        "status": "manual",
        "freshness": "reviewed editions",
        "last_attempt_at": intake["reviewed_at"],
        "last_successful_refresh": intake["reviewed_at"],
        "latest_official_record_date": latest,
        "latest_collected_record_date": latest,
        "coverage_start": windows[0][0],
        "coverage_end": max(end for _, end in windows),
        "collected_count": len(rows),
        "retained_count": len(rows),
        "limitation": (
            f"Partial City of Wasilla Title 16 land-use coverage from {len(windows)} reviewed report windows. "
            f"Reviewed date windows: {ranges}. Includes residential, subdivision and commercial approvals. "
            "Excludes temporary uses, temporary signs, driveways and zoning verification. "
            "Commercial tenant approvals may be for existing buildings. Missing jobsite addresses stay blank. "
            "The ledger dates are administrative approvals. Structural building issuance and "
            "Matanuska-Susitna Borough decisions are outside this source. "
            "Scheduled publication republishes the accepted intake without downloading new reports."
        ),
    }
