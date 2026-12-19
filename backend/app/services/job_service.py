import json
import logging
from datetime import datetime, timezone
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from sqlalchemy import and_, func, or_
from sqlalchemy.orm import Session

from app.models import JobLead

logger = logging.getLogger(__name__)
ARBEITNOW_API_URL = "https://www.arbeitnow.com/api/job-board-api"


def _role_type(job_types: list[str], title: str) -> str:
    value = " ".join(job_types + [title]).lower()
    if "intern" in value:
        return "internship"
    if "fresher" in value or "entry level" in value or "entry-level" in value:
        return "fresher"
    return "full-time"


def fetch_arbeitnow_jobs() -> tuple[list[dict[str, Any]], str | None]:
    request = Request(
        ARBEITNOW_API_URL,
        headers={"Accept": "application/json", "User-Agent": "ApplyOS job discovery"},
    )
    try:
        with urlopen(request, timeout=10) as response:
            data = json.loads(response.read().decode("utf-8"))
    except (HTTPError, URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        logger.warning("Arbeitnow job feed unavailable: %s", exc)
        return [], f"Arbeitnow feed unavailable: {exc}"

    if not isinstance(data, dict) or not isinstance(data.get("data"), list):
        logger.warning("Arbeitnow job feed returned an unexpected response shape")
        return [], "Arbeitnow feed returned an unexpected response"

    jobs = []
    for item in data["data"]:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or "").strip()
        company = str(item.get("company_name") or "").strip()
        apply_url = str(item.get("url") or "").strip()
        if not title or not company or not apply_url:
            continue

        tags = item.get("tags") or []
        job_types = item.get("job_types") or []
        if isinstance(tags, str):
            tags = [tags]
        if isinstance(job_types, str):
            job_types = [job_types]
        location = str(item.get("location") or "")
        remote = bool(item.get("remote")) or "remote" in location.lower()
        posted_at = item.get("created_at")
        jobs.append(
            {
                "title": title,
                "company": company,
                "location": location or ("Remote" if remote else ""),
                "work_mode": "remote" if remote else "onsite",
                "role_type": _role_type(
                    [str(value) for value in job_types], title
                ),
                "skills_tags": [str(value) for value in tags if value],
                "source": "arbeitnow",
                "apply_url": apply_url,
                "description": str(item.get("description") or ""),
                "recruiter_email": "",
                "posted_at": posted_at,
                "is_active": True,
            }
        )
    return jobs, None


def _parse_posted_at(value: Any) -> datetime:
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str) and value.strip():
        try:
            parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        except ValueError:
            return datetime.now(timezone.utc)
    else:
        return datetime.now(timezone.utc)
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _find_duplicate(db: Session, title: str, company: str, apply_url: str | None) -> JobLead | None:
    conditions = [
        and_(
            func.lower(JobLead.title) == title.lower(),
            func.lower(JobLead.company) == company.lower(),
        )
    ]
    if apply_url:
        conditions.insert(0, JobLead.apply_url == apply_url)
    return db.query(JobLead).filter(or_(*conditions)).first()


def import_job_leads(db: Session, leads: list[dict[str, Any]]) -> tuple[int, int]:
    added = 0
    skipped = 0
    for incoming in leads:
        title = str(incoming["title"]).strip()
        company = str(incoming["company"]).strip()
        apply_url = str(incoming.get("apply_url") or "").strip().rstrip("/") or None
        if _find_duplicate(db, title, company, apply_url):
            skipped += 1
            continue

        lead = JobLead(
            title=title,
            company=company,
            location=str(incoming.get("location") or "").strip(),
            work_mode=str(incoming.get("work_mode") or "onsite").lower(),
            role_type=str(incoming.get("role_type") or "full-time").lower(),
            skills_tags=[str(tag).strip() for tag in incoming.get("skills_tags", []) if str(tag).strip()],
            source=str(incoming.get("source") or "manual").strip(),
            apply_url=apply_url,
            description=str(incoming.get("description") or ""),
            recruiter_email=str(incoming.get("recruiter_email") or "").strip(),
            posted_at=_parse_posted_at(incoming.get("posted_at")),
            is_active=bool(incoming.get("is_active", True)),
        )
        db.add(lead)
        db.flush()
        added += 1
    db.commit()
    return added, skipped
