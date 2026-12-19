import logging
import re
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse

import httpx
from sqlalchemy import and_, func, or_
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import JobLead

logger = logging.getLogger(__name__)
ARBEITNOW_API_URL = "https://www.arbeitnow.com/api/job-board-api"
SERPER_SEARCH_URL = "https://google.serper.dev/search"
LINKEDIN_EMAIL_PATTERN = re.compile(
    r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b",
    re.IGNORECASE,
)


def _quoted_query_value(value: str) -> str:
    return value.replace('"', "").replace("\n", " ").strip()[:100]


def _linkedin_search_query(
    role_type: str,
    current_location: str,
    preferred_locations: list[str],
    target_roles: list[str],
    resume_skills: list[str],
) -> str:
    roles = " OR ".join(
        f'"{_quoted_query_value(role)}"'
        for role in target_roles[:8]
        if _quoted_query_value(role)
    )
    locations = list(
        dict.fromkeys(
            place
            for place in [*preferred_locations, current_location]
            if place.strip()
        )
    )
    location_query = " OR ".join(
        f'"{_quoted_query_value(location)}"'
        for location in locations[:5]
        if _quoted_query_value(location)
    )
    role_type_term = "internship intern" if role_type == "internship" else '"full-time"'
    skills = " ".join(
        f'"{_quoted_query_value(skill)}"'
        for skill in resume_skills[:3]
        if _quoted_query_value(skill)
    )
    query = f'site:linkedin.com/posts ("hiring" OR "looking for") ({roles})'
    if location_query:
        query += f" ({location_query})"
    query += f" ({role_type_term})"
    if skills:
        query += f" ({skills})"
    return query


def search_linkedin_hiring_posts(
    role_type: str,
    current_location: str,
    preferred_locations: list[str],
    target_roles: list[str],
    resume_skills: list[str],
) -> tuple[list[dict[str, str]], str | None]:
    """Search indexed public LinkedIn posts through Serper without scraping LinkedIn."""
    settings = get_settings()
    if not settings.has_search_api_key:
        return [], "SEARCH_API_KEY is not configured; showing database matches."

    query = _linkedin_search_query(
        role_type,
        current_location,
        preferred_locations,
        target_roles,
        resume_skills,
    )
    try:
        response = httpx.post(
            SERPER_SEARCH_URL,
            headers={
                "X-API-KEY": settings.search_api_key.strip(),
                "Content-Type": "application/json",
            },
            json={"q": query, "num": 10},
            timeout=httpx.Timeout(15.0),
        )
        response.raise_for_status()
        payload = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("LinkedIn post search unavailable: %s", exc)
        return [], f"Live search unavailable; showing database matches ({exc})."

    organic = payload.get("organic", []) if isinstance(payload, dict) else []
    posts: list[dict[str, str]] = []
    for result in organic:
        if not isinstance(result, dict):
            continue
        url = str(result.get("link") or "").strip()
        parsed_url = urlparse(url)
        if (
            parsed_url.hostname not in {"linkedin.com", "www.linkedin.com"}
            or not parsed_url.path.startswith("/posts/")
        ):
            continue

        result_title = str(result.get("title") or "").strip()
        snippet = str(result.get("snippet") or "").strip()
        text = f"{result_title} {snippet}"
        if not result_title and not snippet:
            continue
        title_parts = [
            part.strip()
            for part in re.split(r"\s+(?:\||-)\s+", result_title)
            if part.strip() and part.strip().lower() != "linkedin"
        ]
        author = title_parts[-1] if len(title_parts) > 1 else "LinkedIn member"
        role_title = target_roles[0] if target_roles else result_title or "Hiring opportunity"
        locations = list(
            dict.fromkeys(
                place
                for place in [*preferred_locations, current_location]
                if place.strip()
            )
        )
        matched_location = next(
            (place for place in locations if place.lower() in text.lower()),
            "",
        )
        if not matched_location and re.search(r"\bremote\b", text, re.IGNORECASE):
            matched_location = "Remote"
        location = matched_location or (locations[0] if locations else "")
        email_match = LINKEDIN_EMAIL_PATTERN.search(text)
        posts.append(
            {
                "title": role_title[:255],
                "author_or_company": author[:200],
                "snippet": snippet[:4000],
                "post_url": url[:1000],
                "extracted_email": email_match.group(0) if email_match else "",
                "location": location[:255],
                "role_type": role_type,
                "source": "linkedin_post",
            }
        )
    return posts, None


def _role_type(job_types: list[str], title: str) -> str:
    value = " ".join(job_types + [title]).lower()
    if "intern" in value:
        return "internship"
    if "fresher" in value or "entry level" in value or "entry-level" in value:
        return "fresher"
    return "full-time"


def fetch_arbeitnow_jobs() -> tuple[list[dict[str, Any]], str | None]:
    try:
        with httpx.Client(timeout=httpx.Timeout(10.0)) as client:
            response = client.get(
                ARBEITNOW_API_URL,
                headers={"Accept": "application/json", "User-Agent": "ApplyOS job discovery"},
            )
            response.raise_for_status()
            data = response.json()
    except (httpx.HTTPError, ValueError) as exc:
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
