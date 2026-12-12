"""Validate the reviewed Ketchikan Gateway Borough planning report intake."""

from datetime import date
import re
from urllib.parse import urlsplit


ISSUER = "Ketchikan Gateway Borough"
INDEX = "https://www.kgbak.us/1215/Planning-Activity-Reports"
FIELDS = ("key", "case_key", "record_kind", "issuer", "case_id", "report_month",
          "activity_date", "date_kind", "description", "location", "source_status", "source_url")


def validate_source(value):
    url = urlsplit(value)
    official = url.netloc == "www.kgbak.us" and re.fullmatch(r"/DocumentCenter/View/\d+", url.path)
    assembly = url.netloc == "public.destinyhosted.com" and url.path.startswith("/ketchdocs/")
    if url.scheme != "https" or not (official or assembly) or url.fragment:
        raise ValueError("A Borough-linked planning report URL is required")


def load_observations(reports):
    observations = {}
    months = set()
    for report in reports:
        period = report["report_month"]
        if not re.fullmatch(r"\d{4}-(?:0[1-9]|1[0-2])", period):
            raise ValueError(f"Invalid planning report month: {period}")
        validate_source(report["source_url"])
        if not re.fullmatch(r"[0-9a-f]{64}", report["sha256"]):
            raise ValueError(f"Missing PDF SHA-256 for {period}")
        if len(report["cases"]) != report["case_count"]:
            raise ValueError(f"Planning cases do not reconcile for {period}")
        months.add(period)
        batch = set()
        for case in report["cases"]:
            case_id, activity, date_kind, description, location, status, page = case
            if (not re.fullmatch(r"\d{2}-\d{3}", case_id)
                    or date.fromisoformat(activity).isoformat() != activity or not activity.startswith(period + "-")
                    or date_kind not in {"commission_meeting", "administrative_decision"}
                    or not all(isinstance(value, str) and value.strip() for value in (description, location, status))
                    or type(page) is not int or page < 1 or page > report["pages"]):
                raise ValueError(f"Invalid Borough planning case: {case_id}")
            if case_id in batch:
                raise ValueError(f"Duplicate Borough case in {period}: {case_id}")
            batch.add(case_id)
            case_key = f"AK:KETCHIKAN GATEWAY BOROUGH:PLANNING:{case_id}"
            key = f"{case_key}:{period}"
            row = dict(zip(FIELDS, (key, case_key, "planning", ISSUER, case_id, period, activity, date_kind,
                                    description, location, status, f'{report["source_url"]}#page={page}')))
            if key in observations and observations[key] != row:
                raise ValueError(f"Conflicting planning observations: {key}")
            observations[key] = row
    return months, sorted(observations.values(), key=lambda row: (row["activity_date"], row["key"]), reverse=True)


def source_health(intake, months, rows):
    return {
        "state": "AK",
        "issuer": ISSUER,
        "record_kind": "planning",
        "source_name": "Ketchikan Gateway Borough monthly planning case reports",
        "source_url": INDEX,
        "status": "manual",
        "freshness": "reviewed editions",
        "last_attempt_at": intake["reviewed_at"],
        "last_successful_refresh": intake["reviewed_at"],
        "latest_official_record_date": max(row["activity_date"] for row in rows),
        "latest_collected_record_date": max(row["activity_date"] for row in rows),
        "coverage_start": min(months) + "-01",
        "coverage_end": None,
        "collected_count": len(rows),
        "retained_count": len(rows),
        "limitation": (
            "Partial, manually reviewed planning coverage for "
            + ", ".join(sorted(months))
            + ". Includes Borough planning actions for jobsites in incorporated and unincorporated areas. "
              "Zoning and floodplain permits in the same reports are outside this planning export. "
              "The monthly archive does not establish structural building issuance. "
              "Scheduled publication republishes the accepted intake without downloading new reports."
        ),
    }
