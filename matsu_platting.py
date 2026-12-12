"""Validate the manually reviewed Mat-Su Borough abbreviated plat minutes."""

from datetime import date
import re

from planning_reports import FIELDS


ISSUER = "Matanuska-Susitna Borough"
INDEX = "https://matsugov.us/agendas/all"
SUBDIVISION = "subdivision"
LOT_LINE_ELIMINATION = "lot_line_elimination"


def validate_source(value):
    if not re.fullmatch(r"https://matsugov\.us/docs/meetings/\d+/[A-Za-z0-9-]+\.(?:pdf|PDF)", value):
        raise ValueError("An official Mat-Su Borough meeting minutes URL is required")


def load_observations(reports):
    batches = {}
    cases = {}
    for report in reports:
        source = report["source_url"]
        validate_source(source)
        if source in batches:
            if batches[source] != report:
                raise ValueError(f"Conflicting reviewed Mat-Su minutes: {source}")
            continue
        batches[source] = report
        activity = report["meeting_date"]
        records = report["cases"]
        pages = report["pages"]
        if not (
            date.fromisoformat(activity).isoformat() == activity
            and re.fullmatch(r"[0-9a-f]{64}", report["sha256"])
            and type(pages) is int and pages > 0
            and report["case_count"] == len(records)
        ):
            raise ValueError(f"Mat-Su case count or minutes evidence does not reconcile: {source}")
        for case_id, title, location, kind, lots, conditions, case_page, motion_page in records:
            if not (
                re.fullmatch(r"\d{4}-\d{3}", case_id)
                and title.strip() and location.strip()
                and kind in {SUBDIVISION, LOT_LINE_ELIMINATION}
                and type(lots) is int and (lots >= 2 if kind == SUBDIVISION else lots == 1)
                and type(conditions) is int and conditions > 0
                and type(case_page) is int and type(motion_page) is int
                and 1 <= case_page <= motion_page <= pages
            ):
                raise ValueError(f"Invalid Mat-Su platting case: {case_id}")
            case_key = f"AK:MATANUSKA-SUSITNA BOROUGH:PLANNING:{case_id}"
            key = f"{case_key}:platting_hearing:{activity}"
            if key in cases:
                raise ValueError(f"Duplicate Mat-Su platting observation: {key}")
            row = dict(zip(FIELDS, (
                key, case_key, "planning", ISSUER, case_id, activity[:7], activity,
                "platting_hearing", f"{title}. Proposal for {lots} lots.", location,
                f"Platting officer moved to approve with {conditions} conditions (minutes p. {motion_page})",
                f"{source}#page={case_page}",
            )))
            cases[key] = (kind, row)
    observations = (row for kind, row in cases.values() if kind == SUBDIVISION)
    return sorted(observations, key=lambda row: (row["activity_date"], row["key"]), reverse=True)


def source_health(intake, rows):
    dates = sorted(report["meeting_date"] for report in intake["reports"])
    latest = max(row["activity_date"] for row in rows)
    return {
        "state": "AK",
        "issuer": ISSUER,
        "record_kind": "planning",
        "source_name": "Mat-Su Borough Abbreviated Plat Hearing minutes",
        "source_url": INDEX,
        "status": "manual",
        "freshness": "reviewed minutes",
        "last_attempt_at": intake["reviewed_at"],
        "last_successful_refresh": intake["reviewed_at"],
        "latest_official_record_date": latest,
        "latest_collected_record_date": latest,
        "coverage_start": dates[0],
        "coverage_end": dates[-1],
        "collected_count": len(rows),
        "retained_count": len(rows),
        "limitation": (
            f"Partial manual review of abbreviated plat hearings on {', '.join(dates)}. "
            "The minutes report conditional motions on subdivision proposals. Final plat recording, "
            "building issuance, and actual dwelling counts are outside this source. Lot line removals "
            "are excluded. Borough authority is separate from Wasilla City approvals, including on sites "
            "in Wasilla. Scheduled publication republishes the reviewed intake."
        ),
    }
