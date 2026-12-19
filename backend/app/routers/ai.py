from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import JobApplication, OutreachEmail, ResumeContext
from app.routers.profile import get_or_create_profile
from app.schemas import (
    AnswerQuestionRequest,
    AnswerQuestionResponse,
    ColdEmailRequest,
    ColdEmailResponse,
    CoverLetterRequest,
    CoverLetterResponse,
    ParseJobRequest,
    ParseJobResponse,
    TailorResumeRequest,
    TailorResumeResponse,
)
from app.services.gemini_service import (
    answer_application_question,
    generate_cold_email,
    generate_cover_letter,
    parse_job_description,
    tailor_resume_with_context,
)

router = APIRouter(prefix="/api/ai", tags=["AI Studio"])


@router.post("/tailor-resume", response_model=TailorResumeResponse)
def api_tailor_resume(payload: TailorResumeRequest, db: Session = Depends(get_db)) -> dict:
    profile = get_or_create_profile(db)
    app: JobApplication | None = None
    company = payload.company
    role_title = payload.role_title
    job_description = payload.job_description

    if payload.application_id is not None:
        app = db.get(JobApplication, payload.application_id)
        if not app:
            raise HTTPException(status_code=404, detail="Job application not found")
        company = company or app.company
        role_title = role_title or app.role_title
        job_description = job_description or app.job_description

    if not job_description.strip():
        raise HTTPException(status_code=400, detail="Job description is required to tailor resume")

    resume_context = db.get(ResumeContext, 1)
    result = tailor_resume_with_context(
        profile,
        company,
        role_title,
        job_description,
        resume_context=resume_context.extracted_text if resume_context else "",
    )

    if app is not None:
        app.match_score = result["match_score"]
        app.missing_keywords = result["missing_keywords"]
        app.tailored_resume = result
        db.commit()

    return result


@router.post("/cover-letter", response_model=CoverLetterResponse)
def api_cover_letter(payload: CoverLetterRequest, db: Session = Depends(get_db)) -> dict:
    profile = get_or_create_profile(db)
    app: JobApplication | None = None
    company = payload.company
    role_title = payload.role_title
    job_description = payload.job_description

    if payload.application_id is not None:
        app = db.get(JobApplication, payload.application_id)
        if not app:
            raise HTTPException(status_code=404, detail="Job application not found")
        company = company or app.company
        role_title = role_title or app.role_title
        job_description = job_description or app.job_description

    result = generate_cover_letter(profile, company, role_title, job_description, payload.tone)

    if app is not None:
        app.cover_letter_text = result["cover_letter_text"]
        db.commit()

    return result


@router.post("/answer-question", response_model=AnswerQuestionResponse)
def api_answer_question(payload: AnswerQuestionRequest, db: Session = Depends(get_db)) -> dict:
    profile = get_or_create_profile(db)
    return answer_application_question(
        profile=profile,
        question=payload.question,
        company=payload.company,
        role_title=payload.role_title,
        job_description=payload.job_description,
        max_words=payload.max_words,
    )


@router.post("/parse-job", response_model=ParseJobResponse)
def api_parse_job(payload: ParseJobRequest) -> dict:
    return parse_job_description(payload.raw_text, payload.job_url)


@router.post("/generate-cold-email", response_model=ColdEmailResponse)
def api_generate_cold_email(payload: ColdEmailRequest, db: Session = Depends(get_db)) -> dict:
    profile = get_or_create_profile(db)
    company = payload.company
    role_title = payload.role_title
    job_description = payload.job_description

    if payload.application_id is not None:
        app = db.get(JobApplication, payload.application_id)
        if not app:
            raise HTTPException(status_code=404, detail="Job application not found")
        company = company or app.company
        role_title = role_title or app.role_title
        job_description = job_description or app.job_description

    result = generate_cold_email(
        profile=profile,
        company=company,
        role_title=role_title,
        job_description=job_description,
        recipient_name=payload.recipient_name,
        tone=payload.tone,
    )

    draft_id: int | None = None
    if payload.save_draft:
        draft = OutreachEmail(
            application_id=payload.application_id,
            company=company,
            role_title=role_title,
            recipient_name=payload.recipient_name,
            recipient_email=payload.recipient_email,
            subject=result["subject"],
            body=result["body"],
            tone=payload.tone,
            status="draft",
        )
        db.add(draft)
        db.commit()
        db.refresh(draft)
        draft_id = draft.id

    return {**result, "draft_id": draft_id}
