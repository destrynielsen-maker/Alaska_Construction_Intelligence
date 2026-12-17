"""City and Borough of Juneau public issued new-building permits."""

from datetime import datetime, time, timezone
import json
from pathlib import Path
import re
import subprocess
from uuid import UUID
from zoneinfo import ZoneInfo


SOURCE = "https://cityandboroughofjuneauak-energovweb.tylerhost.net/apps/selfservice"
ZONE = ZoneInfo("America/Juneau")
PERMIT_NUMBER = re.compile(r"[A-Z0-9][A-Z0-9.-]{3,47}", re.ASCII)
ISSUE_DATE = re.compile(r"\d{4}-\d{2}-\d{2}(?:T\d{2}:\d{2}:\d{2}(?:\.0+)?)?", re.ASCII)
NEW_BUILDING_SCOPES = {
    ("Residential - NEW", "BLD - Residential - New"),
    ("Commercial - NEW", "BLD - Commercial - New"),
}
ISSUANCE_STATUSES = {"Issued", "Complete"}


def utc_civil_midnight(value):
    local = datetime.combine(value, time.min, tzinfo=ZONE)
    return local.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def browser_snapshot(start, end):
    script = Path(__file__).with_suffix(".cjs")
    try:
        session = subprocess.run(
            ["node", str(script), utc_civil_midnight(start), utc_civil_midnight(end)],
            check=False, capture_output=True, encoding="utf-8", timeout=150,
        )
    except subprocess.TimeoutExpired as error:
        raise RuntimeError("Juneau guest permit search exceeded 150 seconds") from error
    if session.returncode:
        reason = session.stderr.strip().splitlines()
        raise RuntimeError(reason[-1][:240] if reason else "Juneau guest permit search failed")
    return json.loads(session.stdout)


def permit_rows(snapshot, start, end):
    records = snapshot.get("records")
    count = snapshot.get("count")
    if type(count) is not int or count < 0 or not isinstance(records, list) or count != len(records):
        raise RuntimeError("Juneau permit count did not reconcile")

    numbers, case_ids = set(), set()
    collected = []
    for row in records:
        if not isinstance(row, dict) or type(row.get("ModuleName")) is not int or row["ModuleName"] != 2:
            raise RuntimeError("Juneau permit search returned a non-permit row")
        number = row.get("CaseNumber")
        if not isinstance(number, str) or not PERMIT_NUMBER.fullmatch(number):
            raise RuntimeError("Juneau permit identity is invalid")
        issued = row.get("IssueDate")
        if not isinstance(issued, str) or not ISSUE_DATE.fullmatch(issued):
            raise RuntimeError("Official Juneau issue date is missing or malformed")
        civil_day = datetime.fromisoformat(issued).date()
        if not start <= civil_day <= end:
            raise RuntimeError("Juneau permit issue date fell outside the requested interval")
        case_id = str(UUID(row.get("CaseId") or ""))
        if number in numbers or case_id in case_ids:
            raise RuntimeError("Juneau permit search returned duplicate identities")
        numbers.add(number)
        case_ids.add(case_id)
        scope = row.get("CaseType"), row.get("CaseWorkclass")
        if scope not in NEW_BUILDING_SCOPES or row.get("CaseStatus") not in ISSUANCE_STATUSES:
            continue
        location = row if row.get("AddressRole") == "Location" else {}
        official_row = dict(row, IssueDate=civil_day.isoformat(),
                            SourceSiteAddress=location.get("WorksiteAddress"),
                            SourceSiteCity=location.get("WorksiteCity"),
                            SourceProjectName=row.get("ProjectName") or row.get("CaseName"))
        collected.append((official_row, f"{SOURCE}#/permit/{case_id}"))
    return collected


def read_juneau_civic_access(config, start, end, *, summary=None):
    if config["source_url"] != SOURCE + "#/search":
        raise ValueError("Unexpected Juneau permit source URL")
    snapshot = browser_snapshot(start, end)
    rows = permit_rows(snapshot, start, end)
    if summary is not None:
        summary.update(
            source_record_count=snapshot["count"],
            source_page_count=snapshot["pages"],
            latest_source_issue_date=max((r["IssueDate"][:10] for r in snapshot["records"]), default=None),
        )
    return rows
