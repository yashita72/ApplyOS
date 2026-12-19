import re
from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import cast, func, or_, String
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import JobLead
from app.routers.profile import get_or_create_profile
from app.schemas import (
    JobChatRequest,
    JobChatResponse,
    JobIngestRequest,
    JobIngestResponse,
    JobLeadCreate,
    JobLeadResponse,
    JobMatchResponse,
)
from app.services.gemini_service import extract_job_search_filters
from app.services.job_service import fetch_arbeitnow_jobs, import_job_leads

router = APIRouter(tags=["Job Discovery"])

KNOWN_LOCATIONS = (
    "delhi ncr",
    "gurugram",
    "bangalore",
    "bengaluru",
    "hyderabad",
    "noida",
    "delhi",
    "mumbai",
    "pune",
    "chennai",
    "kolkata",
    "remote",
)
TECH_KEYWORDS = (
    "ai/ml",
    "machine learning",
    "artificial intelligence",
    "python",
    "java",
    "javascript",
    "typescript",
    "react",
    "node.js",
    "fastapi",
    "django",
    "sql",
    "data science",
    "data analyst",
    "backend",
    "frontend",
    "full stack",
    "sde",
)
STOP_WORDS = {
    "show", "find", "jobs", "job", "roles", "role", "in", "at", "near",
    "for", "me", "the", "and", "or", "ya", "mein", "dikhao", "please",
    "intern", "internship", "interns", "fresher", "freshers", "remote",
    "hybrid", "onsite", "on-site", "full-time", "fulltime",
}


def _fallback_filters(message: str) -> dict[str, Any]:
    text = message.lower()
    location = next((place for place in KNOWN_LOCATIONS if place in text), "")
    work_mode = next(
        (mode for mode in ("remote", "hybrid", "onsite") if mode in text or (mode == "onsite" and "on-site" in text)),
        "",
    )
    role_type = ""
    if "intern" in text:
        role_type = "internship"
    elif "fresher" in text or "entry-level" in text or "entry level" in text:
        role_type = "fresher"
    elif "full-time" in text or "fulltime" in text:
        role_type = "full-time"

    keywords = [item for item in TECH_KEYWORDS if item in text]
    normalized = re.sub(r"[^a-z0-9+#./-]+", " ", text)
    for token in normalized.split():
        if (
            token not in STOP_WORDS
            and token not in keywords
            and token not in KNOWN_LOCATIONS
            and len(token) > 2
        ):
            keywords.append(token)
    return {
        "keywords": keywords[:8],
        "location": location if location != "remote" else "",
        "work_mode": work_mode,
        "role_type": role_type,
    }


def _normalized_filters(message: str, history: list[dict[str, str]]) -> dict[str, Any]:
    raw = extract_job_search_filters(message, history)
    if not raw:
        return _fallback_filters(message)

    fallback = _fallback_filters(message)
    mode = str(raw.get("work_mode") or fallback["work_mode"]).strip().lower()
    role_type = str(raw.get("role_type") or fallback["role_type"]).strip().lower()
    mode = mode if mode in {"remote", "hybrid", "onsite"} else fallback["work_mode"]
    role_aliases = {
        "intern": "internship",
        "internship": "internship",
        "fulltime": "full-time",
        "full time": "full-time",
        "full-time": "full-time",
        "fresher": "fresher",
    }
    role_type = role_aliases.get(role_type, fallback["role_type"])
    keywords = raw.get("keywords")
    if not isinstance(keywords, list):
        keywords = fallback["keywords"]
    return {
        "keywords": [str(value).strip().lower() for value in keywords if str(value).strip()][:8],
        "location": str(raw.get("location") or fallback["location"]).strip().lower(),
        "work_mode": mode,
        "role_type": role_type,
    }


def _job_match(
    job: JobLead, filters: dict[str, Any], profile_skills: list[str]
) -> tuple[int, str]:
    title = job.title.lower()
    location = job.location.lower()
    tags = [tag.lower() for tag in job.skills_tags or []]
    searchable = " ".join(
        [title, job.company.lower(), location, job.description.lower(), *tags]
    )
    matched_keywords = [
        keyword for keyword in filters["keywords"] if keyword in searchable
    ]
    display_keywords = [
        next(
            (
                value
                for value in [*(job.skills_tags or []), *profile_skills]
                if value.lower() == keyword
            ),
            keyword,
        )
        for keyword in matched_keywords
    ]
    matched_skills = [
        skill for skill in profile_skills
        if skill and (skill.lower() in tags or skill.lower() in searchable)
    ]

    score = 0
    reasons = []
    if matched_keywords:
        score += min(40, 12 * len(matched_keywords))
        reasons.append(f"matches {', '.join(display_keywords[:3])}")
    if matched_skills:
        score += min(25, 8 * len(matched_skills))
        if not matched_keywords:
            reasons.append(f"aligns with your {', '.join(matched_skills[:3])} skills")

    requested_location = filters["location"]
    location_match = bool(requested_location and requested_location in location)
    remote_alternative = (
        requested_location
        and filters["work_mode"] == "remote"
        and job.work_mode.lower() == "remote"
    )
    if location_match or remote_alternative:
        score += 25
        reasons.append(
            "matches your location preference"
            if location_match
            else "offers remote work"
        )

    if filters["work_mode"] and job.work_mode.lower() == filters["work_mode"]:
        score += 15
        if not (location_match or remote_alternative):
            reasons.append(f"is {job.work_mode}")
    if filters["role_type"] and job.role_type.lower() == filters["role_type"]:
        score += 15
        reasons.append(f"is a {job.role_type} role")

    return min(score, 100), "; ".join(reasons) or "Relevant job from your search"


@router.get("/jobs", response_model=list[JobLeadResponse])
def list_jobs(
    query: str | None = Query(default=None, max_length=200),
    location: str | None = Query(default=None, max_length=255),
    role_type: str | None = Query(default=None),
    work_mode: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> list[JobLead]:
    jobs_query = db.query(JobLead).filter(JobLead.is_active.is_(True))
    if query and query.strip():
        like = f"%{query.strip()}%"
        jobs_query = jobs_query.filter(
            or_(
                JobLead.title.ilike(like),
                JobLead.company.ilike(like),
                JobLead.location.ilike(like),
                JobLead.description.ilike(like),
                cast(JobLead.skills_tags, String).ilike(like),
            )
        )
    if location and location.strip():
        jobs_query = jobs_query.filter(JobLead.location.ilike(f"%{location.strip()}%"))
    if role_type:
        jobs_query = jobs_query.filter(func.lower(JobLead.role_type) == role_type.lower())
    if work_mode:
        jobs_query = jobs_query.filter(func.lower(JobLead.work_mode) == work_mode.lower())
    return jobs_query.order_by(JobLead.posted_at.desc(), JobLead.id.desc()).all()


@router.post("/jobs/manual", response_model=JobLeadResponse, status_code=201)
def add_manual_job(payload: JobLeadCreate, db: Session = Depends(get_db)) -> JobLead:
    job_data = payload.model_dump()
    job_data["source"] = "manual"
    added, _ = import_job_leads(db, [job_data])
    apply_url = str(job_data.get("apply_url") or "").strip().rstrip("/") or None
    duplicate = db.query(JobLead).filter(
        or_(
            JobLead.apply_url == apply_url if apply_url else False,
            (func.lower(JobLead.title) == job_data["title"].strip().lower())
            & (func.lower(JobLead.company) == job_data["company"].strip().lower()),
        )
    ).first()
    if duplicate is None:
        raise RuntimeError("Manual job could not be retrieved after import")
    return duplicate


@router.post("/jobs/ingest", response_model=JobIngestResponse)
def ingest_jobs(
    payload: JobIngestRequest,
    db: Session = Depends(get_db),
) -> JobIngestResponse:
    incoming = [lead.model_dump() for lead in payload.leads]
    source_errors = []
    source_counts: dict[str, int] = {}
    if payload.refresh_source:
        public_jobs, error = fetch_arbeitnow_jobs()
        incoming.extend(public_jobs)
        if error:
            source_errors.append(error)

    added, skipped = import_job_leads(db, incoming)
    for lead in incoming:
        source = str(lead.get("source") or "manual")
        source_counts[source] = source_counts.get(source, 0) + 1
    return JobIngestResponse(
        added=added,
        skipped=skipped,
        total=db.query(JobLead).filter(JobLead.is_active.is_(True)).count(),
        source_errors=source_errors,
        sources=source_counts,
    )


@router.post("/chat/jobs", response_model=JobChatResponse)
def chat_for_jobs(
    payload: JobChatRequest,
    db: Session = Depends(get_db),
) -> JobChatResponse:
    history = [
        {"role": item.role, "content": item.content[:500]}
        for item in payload.history[-8:]
    ]
    filters = _normalized_filters(payload.message, history)
    profile = get_or_create_profile(db)

    candidates = db.query(JobLead).filter(JobLead.is_active.is_(True)).all()
    ranked = []
    for job in candidates:
        if filters["role_type"] and job.role_type.lower() != filters["role_type"]:
            continue
        if filters["work_mode"] and job.work_mode.lower() != filters["work_mode"]:
            location_match = filters["location"] in job.location.lower()
            remote_match = (
                filters["work_mode"] == "remote"
                and job.work_mode.lower() == "remote"
            )
            if not (location_match or remote_match):
                continue
        score, reason = _job_match(job, filters, profile.skills or [])
        if score:
            ranked.append((score, job, reason))

    ranked.sort(key=lambda result: (result[0], result[1].posted_at), reverse=True)
    matches = []
    for score, job, reason in ranked[:10]:
        lead = JobLeadResponse.model_validate(job).model_dump()
        matches.append(
            JobMatchResponse(**lead, match_score=score, match_reason=reason)
        )
    if matches:
        reply = f"I found {len(matches)} matching job lead{'s' if len(matches) != 1 else ''}. Here are the strongest matches."
    else:
        reply = "I couldn't find matching leads yet. Try another location or refresh the job feed."
    return JobChatResponse(reply=reply, jobs=matches)
